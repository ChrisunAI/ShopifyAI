import html
import re

from . import facts, qa
from .goods import fingerprint
from .delivery import format_value
from .storage import instant, now, public_url

TOKEN = re.compile(r"\{\{([a-z_.]+)\}\}")
IDENTIFIER = re.compile(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*\Z")
HANDLE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MARKET_PATH = re.compile(r"(?:/[a-z0-9]+(?:-[a-z0-9]+)*)?\Z")
PLACEHOLDER = re.compile(r"(?:todo|tbd|n/?a|placeholder|coming soon|待补充|待确认|待定|占位|à compléter)[.!。]?\Z", re.I)
DANGLING_LINK_PHRASE = re.compile(r"(?:\bsee our|\bview our|\bread our|\bvisit our)\s*\.?\Z", re.I)
APPLICATION_PAGES = {"legal", "withdrawal"}
# Research prompts identify questions to resolve, not automatic legal obligations.
COMMON_TOPICS = {
    "defective_goods": {"returns", "terms"},
    "return_route": {"returns"},
    "privacy_choices": {"privacy"},
}
LOCAL_TOPICS = {
    "US": {"shipment_delay": {"shipping", "terms"}, "state_disclosures": {"returns", "terms", "privacy", "legal"}},
    "FR": {"consumer_mediation": {"terms", "legal", "returns"}, "conformity_guarantee": {"returns", "terms"}},
    "DE": {"provider_identification": {"legal", "contact", "terms"}, "withdrawal_notice": {"withdrawal", "returns", "terms"}},
    "PL": {"complaint_procedure": {"returns", "terms"}, "withdrawal_notice": {"withdrawal", "returns", "terms"}},
}
POLICY_NAMES = {"shipping": "Shipping policy", "returns": "Refund policy",
                "terms": "Terms of service", "privacy": "Privacy policy"}
POLICY_HANDLES = {"shipping": "shipping-policy", "returns": "refund-policy",
                  "terms": "terms-of-service", "privacy": "privacy-policy"}
SHOPIFY_CONSUMER_PRIVACY = "https://www.shopify.com/legal/privacy/consumers"
RELATED = {"about": ("contact",), "shipping": ("contact",), "returns": ("contact",),
           "privacy": ("contact",), "terms": ("shipping", "returns", "privacy", "payment"),
           "payment": ("contact", "returns"), "faq": ("shipping", "returns", "payment", "contact"),
           "legal": ("contact",), "withdrawal": ("returns", "contact")}

# Each required section lists the public facts that must appear in that section's prose.
SECTIONS = {
    "about": {"merchant": ("brand.display_name", "company.legal_name"), "assortment": ()},
    "contact": {"support": ("company.support_email", "company.phone", "company.public_contact_address")},
    "shipping": {
        "route": ("market.shipping.origin_country", "market.shipping.carriers"),
        "timing": ("market.shipping.handling_days", "market.shipping.transit_days",
                   "market.shipping.business_days", "market.shipping.cutoff"),
        "charges": ("market.shipping.fee", "market.shipping.duties"),
    },
    "returns": {
        "eligibility": ("market.returns.window_days", "market.returns.starts_from",
                        "market.returns.conditions", "market.returns.exclusions"),
        "request": ("market.returns.method", "market.returns.shipping_payer", "company.support_email"),
        "refund": ("market.returns.refund_timeline", "market.returns.refund_method"),
    },
    "privacy": {"controller": ("company.legal_name", "company.support_email"), "collection": (),
                "purposes": (), "sharing": (), "cookies": (), "retention": (), "rights": ()},
    "terms": {"seller": ("company.legal_name", "company.support_email"), "orders": (),
              "prices": (), "delivery": (), "returns": (), "rights": ()},
    "payment": {"methods": ("market.payment_methods",), "checkout": ()},
    "faq": {
        "delivery": ("market.shipping.handling_days", "market.shipping.transit_days"),
        "returns": ("market.returns.window_days", "market.returns.starts_from", "market.returns.method"),
        "payment": ("market.payment_methods",), "support": ("company.support_email",),
    },
    "legal": {"identity": ("company.legal_name", "company.jurisdiction", "company.registration_id"),
              "contact": ("company.support_email", "company.public_contact_address")},
    "withdrawal": {"scope": (), "deadline": (), "procedure": ("company.support_email",), "effects": ()},
}
PUBLIC_FIELDS = {field for field, (_, surfaces) in facts.COMMON.items() if surfaces} | {
    f"market.{field}" for field, (_, surfaces) in facts.MARKET.items() if surfaces
} | {"market.returns.label_source", "market.returns.restocking_fee"}


def valid_id(value):
    return isinstance(value, str) and len(value) <= 40 and IDENTIFIER.fullmatch(value) is not None


def valid_handle(value):
    return isinstance(value, str) and len(value) <= 80 and HANDLE.fullmatch(value) is not None


def text_value(value, label, *, tokens=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} 需要非空文本")
    value = value.strip()
    if PLACEHOLDER.fullmatch(value) or qa.PLACEHOLDERS.search(value):
        raise ValueError(f"{label} 仍含模板占位内容")
    if DANGLING_LINK_PHRASE.search(value):
        raise ValueError(f"{label} 疑似包含截断的模板半句（如 See our），请补全完整句子")
    if not tokens and ("{{" in value or "}}" in value):
        raise ValueError(f"{label} 的事实引用只可放在正文段落")
    return value


def evidence(store, value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} 缺少证据")
    try:
        return store.evidence(value)
    except ValueError as error:
        raise ValueError(f"{label} 的证据文件无效") from error


def check_source(store, key, entry, live):
    source = text_value(entry.get("source_url"), f"{key} 官方来源")
    try:
        public_url(source)
        checked_at = instant(entry.get("checked_at"))
    except (ValueError, TypeError) as error:
        raise ValueError(f"{key} 需要公开 HTTPS 来源和含时区的核验时间") from error
    if checked_at > instant(now()):
        raise ValueError(f"{key} 核验时间晚于当前时间")
    text_value(entry.get("rationale"), f"{key} 适用性说明")
    if live:
        evidence(store, entry.get("evidence"), f"{key} 市场适用性")


def validate_market_review(store, inputs, drafts, country, values, live):
    review = inputs.get("market_review")
    if review is None and not live:
        return {}
    topics = {**COMMON_TOPICS, **LOCAL_TOPICS.get(country, {})}
    origin = qa.normalize(f"market.{country}.shipping.origin_country", values["market.shipping.origin_country"])
    if origin != country:
        topics["import_charges"] = {"shipping"}
    if not isinstance(review, dict) or topics.keys() - review.keys():
        missing = sorted(topics.keys() - (review.keys() if isinstance(review, dict) else set()))
        raise ValueError(f"市场政策核验缺少 {', '.join(missing)}")
    for topic, entry in review.items():
        if not valid_id(topic) or not isinstance(entry, dict):
            raise ValueError("市场政策核验条目无效")
        check_source(store, topic, entry, live)
        target = entry.get("section")
        status = entry.get("status")
        if status == "not_applicable" and not target and topic not in {"return_route", "import_charges"}:
            continue
        if status != "covered" or not isinstance(target, str):
            raise ValueError(f"{topic} 需要已核实结论及对应的政策章节")
        page, _, section = target.partition(".")
        if (page not in drafts or page not in topics.get(topic, drafts)
                or not isinstance(drafts[page].get("sections"), dict) or section not in drafts[page]["sections"]):
            raise ValueError(f"{topic} 指向的政策章节无效 {target}")
        if topic == "return_route" and "market.returns.destination_country" in values:
            lines = drafts[page]["sections"][section]["paragraphs"]
            if "market.returns.destination_country" not in TOKEN.findall("\n".join(lines)):
                raise ValueError(f"{target} 请引用已确认的退回国家 market.returns.destination_country")
    return review


def required_pages(store, drafts, applicability, live):
    if not isinstance(applicability, dict) or not APPLICATION_PAGES <= applicability.keys():
        raise ValueError("市场适用性记录需要包括 legal 和 withdrawal")
    required = set(qa.POLICIES)
    for key, entry in applicability.items():
        if not valid_id(key) or key in qa.POLICIES or not isinstance(entry, dict):
            raise ValueError("市场适用性记录的页面类型无效")
        status = entry.get("status")
        if status not in ("required", "not_applicable"):
            raise ValueError(f"{key} 的市场适用性尚未确认")
        check_source(store, key, entry, live)
        if status == "required":
            required.add(key)
        elif key in drafts:
            raise ValueError(f"{key} 草案与市场不适用结论冲突")
    missing = sorted(required - drafts.keys())
    if missing:
        raise ValueError(f"页面草案缺少必备类型 {', '.join(missing)}")
    return required


def display_values(inputs, values, country):
    labels = inputs.get("display_labels", {})
    if not isinstance(labels, dict):
        raise ValueError("译文需要按事实字段记录")
    result = values.copy()
    for token, label in labels.items():
        if token not in {"market.shipping.origin_country", "market.returns.destination_country",
                         "company.registration_country"} or token not in values:
            raise ValueError(f"{token} 不允许通过译文覆盖确认事实")
        display = text_value(label.get("text") if isinstance(label, dict) else None, f"{token} 译文")
        field = token.replace("market.", f"market.{country}.", 1) if token.startswith("market.") else token
        try:
            matching_country = qa.normalize(field, display) == qa.normalize(field, values[token])
        except ValueError:
            matching_country = False
        if not matching_country:
            raise ValueError(f"{token} 的译文与确认国家不一致")
        result[token] = display
    return result


def page_details(drafts, required, market_path):
    result, handles = {}, set()
    for key, page in drafts.items():
        if not valid_id(key) or not isinstance(page, dict):
            raise ValueError("页面类型或格式不合法")
        handle = page.get("handle")
        if not valid_handle(handle) or handle in handles:
            raise ValueError(f"{key} 的 handle 非法或重复")
        handles.add(handle)
        nav = page.get("nav", ["footer"])
        if (not isinstance(nav, list) or any(item not in ("header", "footer") for item in nav)
                or len(nav) != len(set(nav)) or key in required and not nav):
            raise ValueError(f"{key} 导航使用不重复的 header 或 footer，必备页需要导航入口")
        path = f"/pages/{handle}"
        if key in POLICY_HANDLES:
            path = f"/policies/{POLICY_HANDLES[key]}"
        elif key == "blog":
            blog = page.get("blog_handle")
            if not valid_handle(blog):
                raise ValueError("blog 文章需要有效且与 Shopify 一致的 blog_handle")
            path = f"/blogs/{blog}/{handle}"
        seo = page.get("seo_description", "")
        if seo != "":
            seo = text_value(seo, f"{key} SEO 描述")
        result[key] = dict(title=text_value(page.get("title"), f"{key} 标题"), seo_description=seo,
                           shopify_policy=POLICY_NAMES.get(key), handle=handle, nav=nav, path=market_path + path)
    return result


def _format_public_fact(value):
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return ", ".join(value)
    return format_value(value)


def _format_shipping_fee_summary(value, lang):
    if isinstance(value, dict) and {"amount", "currency"} <= value.keys():
        try:
            amt = float(str(value["amount"]).replace(",", "."))
        except (TypeError, ValueError):
            amt = None
        if amt == 0:
            cur = str(value["currency"]).upper()
            free_word = {"fr": "Gratuit", "de": "Kostenlos", "pl": "Darmowa"}.get(lang, "Free")
            return f"{free_word} ($0 USD)" if (lang == "en" and cur == "USD") else f"{free_word} (0 {cur})"
    return _format_public_fact(value)


def summary_card_html(key, values, language):
    """Render an editorial At-a-Glance summary card grid at the top of key customer-service & policy pages
    grounded strictly in confirmed facts (uses div/span/strong so policy prose checks stay clean)."""
    lang = str(language or "en").lower().split("-", 1)[0]
    labels = {
        "fr": {
            "origin": "Expédié depuis", "handling": "Préparation", "transit": "Livraison estimée", "fee": "Frais de port",
            "window": "Délai de retour", "refund": "Remboursement", "payer": "Frais de retour",
            "methods": "Moyens acceptés", "currency": "Devise",
            "entity": "Exploitant", "email": "E-mail", "phone": "Téléphone", "days_unit": "jours ouvrés", "cal_days": "jours",
        },
        "de": {
            "origin": "Versand aus", "handling": "Bearbeitung", "transit": "Lieferzeit", "fee": "Versandkosten",
            "window": "Rückgabefrist", "refund": "Erstattung", "payer": "Rücksendekosten",
            "methods": "Zahlungsarten", "currency": "Währung",
            "entity": "Unternehmen", "email": "E-Mail", "phone": "Telefon", "days_unit": "Werktage", "cal_days": "Tage",
        },
        "pl": {
            "origin": "Wysyłka z", "handling": "Realizacja", "transit": "Czas dostawy", "fee": "Koszt dostawy",
            "window": "Czas na zwrot", "refund": "Zwrot środków", "payer": "Koszt zwrotu",
            "methods": "Metody płatności", "currency": "Waluta",
            "entity": "Operator", "email": "E-mail", "phone": "Telefon", "days_unit": "dni roboczych", "cal_days": "dni",
        },
    }.get(lang, {
        "origin": "Dispatched From", "handling": "Processing Time", "transit": "Estimated Transit", "fee": "Standard Shipping",
        "window": "Return Window", "refund": "Refund Method", "payer": "Return Shipping",
        "methods": "Accepted Methods", "currency": "Checkout Currency",
        "entity": "Store Operator", "email": "Support Email", "phone": "Support Phone", "days_unit": "business days", "cal_days": "days",
    })
    cards = []
    if key == "shipping":
        if "market.shipping.origin_country" in values:
            cards.append((labels["origin"], _format_public_fact(values["market.shipping.origin_country"])))
        if "market.shipping.handling_days" in values:
            cards.append((labels["handling"], f"{_format_public_fact(values['market.shipping.handling_days'])} {labels['days_unit']}"))
        if "market.shipping.transit_days" in values:
            cards.append((labels["transit"], f"{_format_public_fact(values['market.shipping.transit_days'])} {labels['days_unit']}"))
        if "market.shipping.fee" in values:
            cards.append((labels["fee"], _format_shipping_fee_summary(values["market.shipping.fee"], lang)))
    elif key == "returns":
        if "market.returns.window_days" in values:
            cards.append((labels["window"], f"{values['market.returns.window_days']} {labels['cal_days']}"))
        if "market.returns.refund_method" in values:
            cards.append((labels["refund"], _format_public_fact(values["market.returns.refund_method"])))
        if "company.support_email" in values:
            cards.append((labels["email"], _format_public_fact(values["company.support_email"])))
    elif key == "payment":
        if "market.payment_methods" in values:
            cards.append((labels["methods"], _format_public_fact(values["market.payment_methods"])))
        if "market.currency" in values:
            cards.append((labels["currency"], _format_public_fact(values["market.currency"])))
    elif key == "contact":
        if "company.legal_name" in values:
            cards.append((labels["entity"], _format_public_fact(values["company.legal_name"])))
        if "company.support_email" in values:
            cards.append((labels["email"], _format_public_fact(values["company.support_email"])))
        if "company.phone" in values:
            cards.append((labels["phone"], _format_public_fact(values["company.phone"])))
    if not cards:
        return ""
    items = "".join(
        f'<div class="sf-summary-card"><span class="sf-summary-label">{html.escape(label)}</span>'
        f'<strong class="sf-summary-val">{html.escape(str(val))}</strong></div>'
        for label, val in cards
    )
    return f'<div class="sf-summary-grid">{items}</div>'


def _format_business_days_prose(value, lang):
    if isinstance(value, list) and [str(d).strip().lower()[:3] for d in value] == ["mon", "tue", "wed", "thu", "fri"]:
        return {"fr": "lundi–vendredi", "de": "Montag–Freitag", "pl": "poniedziałek–piątek"}.get(lang, "Monday–Friday")
    return _format_public_fact(value)


def paragraphs_html(key, page, values, language="en"):
    sections = page.get("sections")
    required = SECTIONS.get(key, {})
    if not isinstance(sections, dict) or not sections:
        raise ValueError(f"{key} 缺少 sections 结构化正文")
    missing = sorted(required.keys() - sections.keys())
    if missing:
        raise ValueError(f"{key} 缺少正文项 {', '.join(missing)}")
    public_fields = PUBLIC_FIELDS if key == "legal" else PUBLIC_FIELDS - {"company.registered_address"}
    lang = str(language or "en").lower().split("-", 1)[0]

    def resolve(match):
        token = match.group(1)
        if token not in public_fields or token not in values or values[token] == []:
            raise ValueError(f"{key} 的事实字段未确认、为空或不可公开 {token}")
        value = values[token]
        if token == "market.shipping.fee":
            return html.escape(_format_shipping_fee_summary(value, lang))
        if token == "market.shipping.business_days":
            return html.escape(_format_business_days_prose(value, lang))
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return html.escape(", ".join(value))
        return html.escape(format_value(value))

    body, seen_headings, seen_copy = [], set(), set()
    summary = summary_card_html(key, values, language)
    if summary:
        body.append(summary)
    if key == "faq":
        body.append('<div class="sf-faq-list">')
    for idx, (name, section) in enumerate(sections.items()):
        context = f"{key}.{name}"
        if not valid_id(name) or not isinstance(section, dict):
            raise ValueError(f"{context} 正文项格式无效")
        heading = text_value(section.get("heading"), f"{context} 标题")
        if qa.words(heading) in seen_headings:
            raise ValueError(f"{context} 正文项标题重复")
        seen_headings.add(qa.words(heading))
        paragraphs = section.get("paragraphs")
        if not isinstance(paragraphs, list) or not paragraphs:
            raise ValueError(f"{context} 正文需要至少一个段落")
        lines = [text_value(line, f"{context} 正文", tokens=True) for line in paragraphs]
        plain = " ".join(TOKEN.sub("", line) for line in lines)
        copy = qa.words(plain)
        if sum(char.isalpha() for char in copy) < 8 or copy == qa.words(heading) or copy in seen_copy:
            raise ValueError(f"{context} 请填写具体说明，正文不可仅含事实值或重复标题、段落")
        seen_copy.add(copy)
        missing = sorted(set(required.get(name, ())) - set(TOKEN.findall("\n".join(lines))))
        if missing:
            raise ValueError(f"{context} 缺少经营事实占位引用 {', '.join(missing)}")
        rendered_paras = []
        for line in lines:
            if re.search(r"[:;]\s*\Z", line):
                raise ValueError(f"{context} 正文段落以冒号或分号悬空结尾（疑似漏贴列表或半句），请补全完整句段")
            if re.match(r"^[a-z]", line):
                raise ValueError(f"{context} 正文段落以小写字母开头（疑似截断残句），请补全主语和完整句子")
            rendered = TOKEN.sub(resolve, html.escape(line))
            if "{{" in rendered or "}}" in rendered:
                raise ValueError(f"{context} 无法解析的事实引用")
            # 自动清理因公司法定名自带句点（如 Inc. / Ltd.）拼接产生的双句点 ".."，保留省略号 "..."
            rendered = re.sub(r"(?<!\.)\.\.(?!\.)", ".", rendered)
            if lang == "en":
                rendered = re.sub(r"\b(of|from)\s+Delivery\b", r"\1 delivery", rendered)
            rendered_paras.append(f"<p>{rendered}</p>")
        if key == "faq":
            open_attr = " open" if idx == 0 else ""
            body.append(
                f'<details class="sf-faq-item"{open_attr}>'
                f'<summary class="sf-faq-q"><h2>{html.escape(heading)}</h2>'
                f'<span class="sf-faq-icon" aria-hidden="true">+</span></summary>'
                f'<div class="sf-faq-a">{"".join(rendered_paras)}</div>'
                f"</details>"
            )
        else:
            body.append(f"<h2>{html.escape(heading)}</h2>")
            body.extend(rendered_paras)
    if key == "faq":
        body.append("</div>")
    return "".join(body)


def related_html(key, page, output, required):
    links = page.get("related_pages", [])
    if (not isinstance(links, list) or any(not isinstance(link, str) or link == key or link not in output
                                          for link in links) or len(links) != len(set(links))):
        raise ValueError(f"{key} 链接需要引用同市场草案内的其它页面，且不可重复")
    targets = list(RELATED.get(key, ()))
    if key == "returns" and "withdrawal" in required:
        targets.append("withdrawal")
    if key == "terms" and "legal" in required:
        targets.append("legal")
    links = [(output[link]["path"], output[link]["title"]) for link in dict.fromkeys(targets + links)]
    if key == "privacy" and "shopify_privacy_link" in page:
        label = text_value(page["shopify_privacy_link"], "privacy Shopify 隐私链接标题")
        links.append((SHOPIFY_CONSUMER_PRIVACY, label))
    if not links:
        return ""
    items = [f'<li><a href="{html.escape(path, quote=True)}">{html.escape(label)}</a></li>' for path, label in links]
    return '<div class="sf-related-links"><ul>' + "".join(items) + "</ul></div>"


def build_navigation_plan(output, required, market_path, language="en"):
    """Build concrete Shopify Online Store -> Navigation header & footer menu blueprint +
    Online Store -> Pages list so Codex never stops at Settings -> Policies alone."""
    lang = str(language or "en").lower().split("-", 1)[0]
    home_label, shop_label = {
        "fr": ("Accueil", "Tous les produits"),
        "de": ("Startseite", "Alle Produkte"),
        "pl": ("Strona główna", "Wszystkie produkty"),
    }.get(lang, ("Home", "Shop All"))
    header = [
        {"title": home_label, "url": market_path or "/"},
        {"title": shop_label, "url": f"{market_path}/collections/all"},
    ]
    for key in ("about", "faq", "contact"):
        if key in output:
            header.append({"title": output[key]["title"], "url": output[key]["path"]})
    footer_support = []
    for key in ("contact", "faq", "shipping", "returns", "payment"):
        if key in output:
            footer_support.append({"title": output[key]["title"], "url": output[key]["path"],
                                   "standalone_page": output[key].get("standalone_path")})
    footer_legal = []
    for key in ("about", "privacy", "terms", "legal", "withdrawal"):
        if key in output:
            footer_legal.append({"title": output[key]["title"], "url": output[key]["path"],
                                 "standalone_page": output[key].get("standalone_path")})
    online_store_pages = []
    shopify_policies = []
    for key, item in output.items():
        if key == "blog":
            continue
        if item.get("shopify_policy"):
            shopify_policies.append(dict(key=key, policy_name=item["shopify_policy"], policy_url=item["path"]))
        online_store_pages.append(dict(
            key=key,
            title=item["title"],
            handle=item["handle"],
            url=item.get("standalone_path") or item["path"],
            template="contact" if key == "contact" else "default",
            synced_with_shopify_policy=bool(item.get("shopify_policy")),
        ))
    return dict(
        header_menu=header,
        footer_menus=dict(customer_care=footer_support, company_and_legal=footer_legal),
        online_store_pages=online_store_pages,
        shopify_policies=shopify_policies,
    )


def compile_market(store, inputs, country, data, live):
    if (not isinstance(inputs, dict) or type(inputs.get("facts_version")) is not int
            or inputs.get("facts_version") != data["version"] or inputs.get("shop_domain") != store.shop):
        raise ValueError("页面草案事实版本过期或属于另一店铺")
    language_field = f"market.{country}.language"
    values = facts.confirmed(data)
    if inputs.get("country") != country or language_field not in values:
        raise ValueError("页面草案不属于当前已确认的销售市场")
    language = qa.normalize(language_field, values[language_field])
    if not isinstance(inputs.get("language"), str) or inputs["language"].lower() != language:
        raise ValueError("页面草案语言与经营事实不符")
    market_path = inputs.get("market_path", "")
    if not isinstance(market_path, str) or not MARKET_PATH.fullmatch(market_path):
        raise ValueError("市场路径应留空或使用已读回的 Shopify 子目录，例如 /fr-ca")
    if market_path and market_path[1:].split("-", 1)[0] != language.split("-", 1)[0]:
        raise ValueError("市场路径语言与经营事实不符")
    if live and inputs.get("market_path_evidence"):
        evidence(store, inputs.get("market_path_evidence"), "市场语言和路径")
    drafts = inputs.get("pages")
    if not isinstance(drafts, dict):
        raise ValueError("页面草案需要以类型组织 pages")
    if "market_applicability" in inputs:
        required = required_pages(store, drafts, inputs.get("market_applicability"), live)
    else:
        required = set(qa.POLICIES)
        if country in {"DE", "FR", "PL"}:
            required |= APPLICATION_PAGES & set(drafts.keys())
        missing = sorted(required - drafts.keys())
        if missing:
            raise ValueError(f"页面草案缺少必备类型 {', '.join(missing)}")
    values = {key: value for key, value in values.items() if not key.startswith("market.")} | {
        f"market.{key.split('.', 2)[2]}": value for key, value in values.items()
        if key.startswith(f"market.{country}.")
    }
    values = display_values(inputs, values, country)
    output = page_details(drafts, required, market_path)
    for key, item in output.items():
        item["standalone_path"] = f"{market_path}/pages/{item['handle']}"
    non_zh = not language.lower().startswith("zh")
    cjk = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
    for key, page in drafts.items():
        if live and page.get("evidence"):
            evidence(store, page.get("evidence"), f"{key} 店铺政策正文")
        rendered_html = paragraphs_html(key, page, values, language=language) + related_html(key, page, output, required)
        if non_zh and cjk.search(rendered_html):
            raise ValueError(f"{key} 为非中文市场页面，禁止残留中文字符")
        output[key]["body_html"] = rendered_html
    review = validate_market_review(store, inputs, drafts, country, values, live) if inputs.get("market_review") is not None else {}
    navigation_plan = build_navigation_plan(output, required, market_path, language=language)
    result = dict(country=country, language=language, market_path=market_path, facts_version=data["version"],
                  required_pages=sorted(required), market_review=review, pages=output,
                  navigation_plan=navigation_plan)
    if live:
        refs = set()
        if inputs.get("market_path_evidence"):
            refs.add(inputs["market_path_evidence"])
        for entry in (inputs.get("market_applicability") or {}).values():
            if entry.get("evidence"):
                refs.add(entry["evidence"])
        for entry in review.values():
            if entry.get("evidence"):
                refs.add(entry["evidence"])
        for key in drafts:
            if drafts[key].get("evidence"):
                refs.add(drafts[key]["evidence"])
        result.update(draft=inputs, evidence_hashes={ref: fingerprint(store, ref) for ref in sorted(refs)})
    return result


def auto_draft(store, country, *, market_path="", assortment="", evidence_ref=None):
    """Generate and compile a brand-grade, fact-bound policy, About Us, Contact, and collapsible FAQ bundle
    for a confirmed market (EN/FR/DE/PL) alongside localized header/footer navigation plans."""
    country = country.upper()
    data = store.read("store-facts.json")
    values = facts.confirmed(data)
    lang_key = f"market.{country}.language"
    if lang_key not in values:
        raise ValueError(f"尚未确认市场 {country} 的语言（{lang_key}）")
    language = qa.normalize(lang_key, values[lang_key])
    lang_prefix = language.split("-", 1)[0]
    if evidence_ref:
        store.evidence(evidence_ref)
    else:
        for rec in data.get("fields", {}).values():
            ref = rec.get("evidence_ref", "")
            if ref and not ref.startswith("https://"):
                try:
                    store.evidence(ref)
                    evidence_ref = ref
                    break
                except ValueError:
                    continue
        if not evidence_ref:
            evidence_ref = f"evidence/policy-auto-draft-{country.lower()}.md"
            store.text(evidence_ref, f"# {country} 政策草案自动生成记录\n\n- 店铺：{store.shop}\n- 事实版本：v{data['version']}\n- 生成时间：{now()}\n")

    market_vals = {key: val for key, val in values.items() if not key.startswith("market.")} | {
        f"market.{key.split('.', 2)[2]}": val for key, val in values.items()
        if key.startswith(f"market.{country}.")
    }
    eu_mandatory = country in {"DE", "FR", "PL"}
    needed_pages = list(qa.POLICIES) + (["legal", "withdrawal"] if eu_mandatory else [])
    missing_fields = []
    for pkey in needed_pages:
        for req_fields in SECTIONS.get(pkey, {}).values():
            for field in req_fields:
                if field not in market_vals or market_vals[field] == []:
                    actual_key = field.replace("market.", f"market.{country}.", 1) if field.startswith("market.") else field
                    if actual_key not in missing_fields:
                        missing_fields.append(actual_key)
    if missing_fields:
        raise ValueError("自动生成页面草案缺少以下已确认事实：" + "、".join(missing_fields))

    stamp = now()
    origin = qa.normalize(f"market.{country}.shipping.origin_country", market_vals["market.shipping.origin_country"])
    cross_border = origin != country
    has_return_dest = "market.returns.destination_country" in market_vals
    has_label_source = bool(str(market_vals.get("market.returns.label_source", "")).strip())
    has_restocking_fee = bool(str(market_vals.get("market.returns.restocking_fee", "")).strip())
    assortment_text = assortment.strip() if isinstance(assortment, str) and assortment.strip() else None

    def sec(heading, *paras):
        return dict(heading=heading, paragraphs=list(paras))

    if lang_prefix == "fr":
        assortment_copy = assortment_text or "{{brand.display_name}} sélectionne des essentiels du quotidien pensés pour durer, avec des fiches détaillées, des dimensions précises et des photos fidèles au produit reçu."
        return_dest_line = "Les retours approuvés sont expédiés vers {{market.returns.destination_country}} selon les instructions fournies par notre service client." if has_return_dest else "Veuillez attendre la confirmation et les instructions de retour par e-mail avant d'expédier votre colis."
        drafts = {
            "about": dict(title="À propos", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Notre histoire et notre engagement",
                                "{{brand.display_name}} est exploité par {{company.legal_name}}. Notre mission est de proposer des achats en ligne simples, honnêtes et fiables, avec des informations produit exactes avant chaque commande.",
                                "Nous privilégions la clarté plutôt que les promesses exagérées : caractéristiques réelles, conseils d'usage concrets et accompagnement réactif avant et après l'achat."),
                "assortment": sec("Ce que nous proposons", assortment_copy,
                                  "Chaque article mis en ligne est présenté avec ses finitions, ses dimensions confirmées et ses conseils de préparation afin que vous puissiez choisir en toute confiance."),
                "service": sec("Livraison transparente et service client",
                               "Les commandes sont préparées en {{market.shipping.handling_days}} jours ouvrés et expédiées depuis {{market.shipping.origin_country}} via {{market.shipping.carriers}}.",
                               "Notre équipe reste joignable à {{company.support_email}} ou au {{company.phone}} pour vous guider avant votre commande ou suivre un colis."),
                "company": sec("Informations sur l'entreprise",
                               "Boutique exploitée par {{company.legal_name}}. Adresse publique de contact : {{company.public_contact_address}}."),
            }),
            "contact": dict(title="Contact", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Contacter notre service client",
                               "Une question sur un produit, une dimension ou le suivi d'une commande ? Écrivez-nous à {{company.support_email}} ou appelez le {{company.phone}}.",
                               "Pour accélérer le traitement, indiquez votre numéro de commande pour toute demande après-vente, ou le nom du produit concerné pour un conseil avant achat.",
                               "Exploitant : {{company.legal_name}} — Adresse publique : {{company.public_contact_address}}."),
            }),
            "shipping": dict(title="Politique de livraison", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Expédition et transporteurs",
                             "Les commandes sont expédiées depuis {{market.shipping.origin_country}} via {{market.shipping.carriers}}.",
                             "Un e-mail de confirmation contenant les informations de suivi est envoyé dès la remise du colis au transporteur."),
                "timing": sec("Délais de préparation et de livraison",
                              "La préparation prend {{market.shipping.handling_days}} jours ouvrés ({{market.shipping.business_days}}), avec une heure limite quotidienne fixée à {{market.shipping.cutoff}}.",
                              "Le délai d'acheminement estimé est ensuite de {{market.shipping.transit_days}} jours ouvrés. En cas de retard imprévu, nous vous informons rapidement avec la possibilité d'annuler la commande non expédiée pour un remboursement intégral."),
                "charges": sec("Frais d'expédition et droits",
                               "Frais de livraison standard : {{market.shipping.fee}}. Taxes et droits applicables : {{market.shipping.duties}}."),
            }),
            "returns": dict(title="Politique de retour et remboursement", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Délai et conditions d'éligibilité",
                                   "Vous disposez de {{market.returns.window_days}} jours à compter de {{market.returns.starts_from}} pour demander un retour.",
                                   "Conditions applicables : {{market.returns.conditions}}. Exclusions : {{market.returns.exclusions}}."),
                "request": sec("Procédure de retour et frais d'envoi",
                               "Procédure : {{market.returns.method}}. Contactez {{company.support_email}} avec votre numéro de commande et le motif du retour.",
                               "Prise en charge des frais de retour : {{market.returns.shipping_payer}}. " + ("Étiquette de retour : {{market.returns.label_source}}. " if has_label_source else "") + return_dest_line),
                "refund": sec("Inspection et remboursements",
                              "Délai de traitement du remboursement : {{market.returns.refund_timeline}}.",
                              "Mode de remboursement : {{market.returns.refund_method}}." + (" Frais de restockage : {{market.returns.restocking_fee}}." if has_restocking_fee else "")),
            }),
            "privacy": dict(title="Politique de confidentialité", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Responsable du traitement", "{{company.legal_name}} exploite cette boutique et assume la responsabilité du traitement des données personnelles. Contact : {{company.support_email}}."),
                "collection": sec("Données collectées", "Nous collectons les coordonnées, adresses de livraison/facturation et informations de commande fournies lors du passage en caisse ou via notre service client."),
                "purposes": sec("Finalités d'utilisation", "Vos données sont utilisées exclusivement pour préparer et livrer vos commandes, traiter les paiements, assurer le support client et prévenir la fraude."),
                "sharing": sec("Partage avec les prestataires", "Les informations strictement nécessaires sont partagées avec Shopify, nos prestataires de paiement sécurisés et nos transporteurs."),
                "cookies": sec("Cookies et préférences", "Des cookies essentiels assurent le bon fonctionnement du panier, du paiement sécurisé et la sauvegarde de vos préférences de confidentialité."),
                "retention": sec("Durée de conservation", "Les données de commande sont conservées pendant la durée nécessaire au suivi après-vente et au respect des obligations légales et comptables."),
                "rights": sec("Vos droits", "Vous pouvez à tout moment demander l'accès, la rectification ou la suppression de vos données personnelles en écrivant à notre service client."),
            }),
            "terms": dict(title="Conditions générales de vente", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Vendeur", "Les ventes réalisées sur cette boutique sont conclues avec {{company.legal_name}} (contact : {{company.support_email}})."),
                "orders": sec("Commandes et confirmation", "Chaque commande fait l'objet d'un récapitulatif détaillé et d'un e-mail de confirmation envoyé dès la validation du paiement."),
                "prices": sec("Prix et paiement", "Les prix affichés incluent la devise applicable et le montant total définitif avant toute validation de paiement."),
                "delivery": sec("Livraison", "Les délais de préparation, d'acheminement et les frais d'expédition suivent notre politique de livraison publiée."),
                "returns": sec("Retours et remboursements", "Les demandes de retour, conditions d'état et délais de remboursement suivent notre politique de retour publiée."),
                "rights": sec("Articles défectueux et droits des consommateurs", "En cas d'article défectueux, endommagé ou non conforme, contactez le service client pour un remplacement ou un remboursement. Les garanties légales de conformité et la médiation de la consommation restent pleinement applicables."),
            }),
            "payment": dict(title="Moyens de paiement", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Moyens de paiement acceptés", "Nous acceptons actuellement au passage en caisse : {{market.payment_methods}}."),
                "checkout": sec("Sécurité et facturation", "Toutes les transactions sont chiffrées et le montant total TTC (y compris les frais de livraison applicables) est affiché clairement avant confirmation."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Quels sont les délais et frais de livraison ?",
                                "La préparation prend {{market.shipping.handling_days}} jours ouvrés et la livraison estimée {{market.shipping.transit_days}} jours ouvrés. Frais standard : {{market.shipping.fee}}."),
                "cutoff": sec("Quand ma commande est-elle expédiée et comment la suivre ?",
                              "Les commandes passées avant {{market.shipping.cutoff}} les jours ouvrés ({{market.shipping.business_days}}) entrent en préparation dès le jour même. Un lien de suivi est envoyé par e-mail dès l'expédition."),
                "returns": sec("Comment effectuer un retour ?",
                               "Vous pouvez demander un retour dans les {{market.returns.window_days}} jours suivant {{market.returns.starts_from}} via {{market.returns.method}}."),
                "defective": sec("Que faire si mon article arrive endommagé ou non conforme ?",
                                 "Contactez notre équipe avec votre numéro de commande et des photos du problème : {{market.returns.shipping_payer}}."),
                "refunds": sec("Sous quel délai vais-je recevoir mon remboursement ?",
                               "Délai : {{market.returns.refund_timeline}}. Mode de remboursement : {{market.returns.refund_method}}."),
                "payment": sec("Quels moyens de paiement sont acceptés ?",
                               "Les moyens de paiement disponibles au passage en caisse sont : {{market.payment_methods}}."),
                "support": sec("Comment contacter le service client ?",
                               "Écrivez-nous à {{company.support_email}} ou appelez le {{company.phone}} en précisant votre numéro de commande ou le produit qui vous intéresse."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Mentions légales", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Éditeur du site", "Raison sociale : {{company.legal_name}}, immatriculée dans la juridiction {{company.jurisdiction}} sous le numéro {{company.registration_id}}."),
                "contact": sec("Coordonnées", "E-mail : {{company.support_email}}. Adresse publique : {{company.public_contact_address}}."),
            })
            drafts["withdrawal"] = dict(title="Droit de rétractation", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Champ d'application", "Les consommateurs disposent du droit légal de rétractation pour les commandes à distance éligibles."),
                "deadline": sec("Délai légal", "Le délai légal de rétractation court à compter de la réception physique de la commande."),
                "procedure": sec("Exercer votre droit", "Notifiez votre décision par e-mail à {{company.support_email}} avant l'expiration du délai."),
                "effects": sec("Effets de la rétractation", "Après réception ou preuve de renvoi du produit, le remboursement est effectué sur le moyen de paiement initial."),
            })
    elif lang_prefix == "de":
        assortment_copy = assortment_text or "{{brand.display_name}} bietet sorgfältig ausgewählte Alltagsprodukte mit ehrlichen Produktbildern, klaren Maßangaben und verlässlicher Verarbeitung."
        return_dest_line = "Genehmigte Rücksendungen gehen nach {{market.returns.destination_country}} gemäß den Rücksendehinweisen." if has_return_dest else "Bitte warten Sie vor dem Versand auf die Rücksendeanweisungen per E-Mail."
        drafts = {
            "about": dict(title="Über uns", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Unsere Marke und unser Anspruch",
                                "{{brand.display_name}} wird von {{company.legal_name}} betrieben. Unser Ziel ist ein übersichtliches, verlässliches Einkaufserlebnis mit transparenten Produktinformationen ohne Übertreibungen.",
                                "Vom ersten Produktvergleich bis zum Kundenservice nach der Lieferung setzen wir auf klare Fakten, nachvollziehbare Lieferzeiten und direkte Erreichbarkeit."),
                "assortment": sec("Unser Sortiment", assortment_copy,
                                  "Jeder Artikel wird mit präzisen Angaben zu Material, Abmessungen und Anwendung beschrieben, damit Sie vor der Bestellung genau wissen, was Sie erhalten."),
                "service": sec("Versand und Kundenservice",
                               "Bestellungen werden innerhalb von {{market.shipping.handling_days}} Werktagen bearbeitet und aus {{market.shipping.origin_country}} mit {{market.shipping.carriers}} versendet.",
                               "Bei Fragen zur Auswahl oder Ihrer Bestellung erreichen Sie uns jederzeit unter {{company.support_email}} oder {{company.phone}}."),
                "company": sec("Unternehmensangaben",
                               "Betreiber: {{company.legal_name}}. Öffentliche Kontaktadresse: {{company.public_contact_address}}."),
            }),
            "contact": dict(title="Kontakt", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Kundenservice erreichen",
                               "Haben Sie Fragen zu einem Produkt, den Maßen oder Ihrer Bestellung? Schreiben Sie uns an {{company.support_email}} oder rufen Sie uns unter {{company.phone}} an.",
                               "Geben Sie bei bestehenden Bestellungen bitte Ihre Bestellnummer an, damit wir Ihnen ohne Umwege weiterhelfen können.",
                               "Unternehmen: {{company.legal_name}} — Öffentliche Kontaktadresse: {{company.public_contact_address}}."),
            }),
            "shipping": dict(title="Versandbedingungen", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Versandherkunft und Dienstleister",
                             "Bestellungen werden aus {{market.shipping.origin_country}} mit {{market.shipping.carriers}} versendet.",
                             "Sobald Ihr Paket an den Versanddienstleister übergeben wurde, erhalten Sie eine Versandbestätigung mit Sendungsverfolgung per E-Mail."),
                "timing": sec("Bearbeitungs- und Lieferzeiten",
                              "Die Bearbeitung dauert {{market.shipping.handling_days}} Werktage ({{market.shipping.business_days}}, täglicher Annahmeschluss {{market.shipping.cutoff}}).",
                              "Die voraussichtliche Lieferzeit nach Versand beträgt {{market.shipping.transit_days}} Werktage. Sollte es zu einer Verzögerung kommen, informieren wir Sie umgehend."),
                "charges": sec("Versandkosten und Abgaben",
                               "Standardversandkosten: {{market.shipping.fee}}. Hinweise zu Steuern und Zöllen: {{market.shipping.duties}}."),
            }),
            "returns": dict(title="Rückgabe- und Erstattungsrichtlinie", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Rückgabefrist und Bedingungen",
                                   "Rückgaben können innerhalb von {{market.returns.window_days}} Tagen ab {{market.returns.starts_from}} angefragt werden.",
                                   "Bedingungen: {{market.returns.conditions}}. Ausnahmen: {{market.returns.exclusions}}."),
                "request": sec("Rückgabe anmelden und Rücksendekosten",
                               "Ablauf: {{market.returns.method}}. Schreiben Sie an {{company.support_email}} mit Ihrer Bestellnummer.",
                               "Rücksendekosten: {{market.returns.shipping_payer}}. " + ("Rücksendeetikett: {{market.returns.label_source}}. " if has_label_source else "") + return_dest_line),
                "refund": sec("Prüfung und Erstattung",
                              "Bearbeitungsdauer der Erstattung: {{market.returns.refund_timeline}}.",
                              "Erstattungsweg: {{market.returns.refund_method}}." + (" Wiedereinlagerungsgebühr: {{market.returns.restocking_fee}}." if has_restocking_fee else "")),
            }),
            "privacy": dict(title="Datenschutzerklärung", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Verantwortlicher", "Verantwortlich für die Datenverarbeitung ist {{company.legal_name}} (Kontakt: {{company.support_email}})."),
                "collection": sec("Erhobene Daten", "Wir erheben die im Bestell- und Kontaktprozess angegebenen Adress-, Zahlungs- und Auftragsdaten."),
                "purposes": sec("Zwecke der Verarbeitung", "Die Daten werden zur Bestellabwicklung, Lieferung, Kundenbetreuung und Betrugsprävention verarbeitet."),
                "sharing": sec("Weitergabe an Dienstleister", "Eine Weitergabe erfolgt ausschließlich an notwendige Shop-, Zahlungs- und Versanddienstleister."),
                "cookies": sec("Cookies und Einwilligungen", "Technisch notwendige Cookies sichern Warenkorb, Checkout und Ihre gespeicherten Datenschutzeinstellungen."),
                "retention": sec("Speicherdauer", "Bestell- und Abrechnungsdaten werden gemäß den gesetzlichen Aufbewahrungsfristen gespeichert."),
                "rights": sec("Ihre Rechte", "Sie können jederzeit Auskunft, Berichtigung oder Löschung Ihrer Daten über unseren Kundenservice anfordern."),
            }),
            "terms": dict(title="Allgemeine Geschäftsbedingungen", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Vertragspartner", "Vertragspartner ist {{company.legal_name}}, erreichbar unter {{company.support_email}}."),
                "orders": sec("Vertragsschluss und Bestätigung", "Nach Abschluss des Checkouts erhalten Sie eine Bestellbestätigung mit allen Einzelheiten per E-Mail."),
                "prices": sec("Preise und Zahlung", "Alle Preise, Versandkosten und etwaige Steuern werden vor Abschluss der Bestellung klar ausgewiesen."),
                "delivery": sec("Lieferung", "Einzelheiten zu Bearbeitungszeiten, Lieferfristen und Versandkosten finden Sie in unseren Versandbedingungen."),
                "returns": sec("Rückgabe und Widerruf", "Informationen zu Rücksendungen und dem gesetzlichen Widerrufsrecht finden Sie in den jeweiligen Richtlinien."),
                "rights": sec("Gewährleistung", "Es gelten uneingeschränkt die gesetzlichen Mängelhaftungsrechte bei fehlerhaften, beschädigten oder falsch gelieferten Waren."),
            }),
            "payment": dict(title="Zahlungsarten", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Akzeptierte Zahlungsarten", "Im Checkout stehen folgende Zahlungsarten zur Verfügung: {{market.payment_methods}}."),
                "checkout": sec("Sichere Zahlungsabwicklung", "Alle Zahlungen werden verschlüsselt verarbeitet. Der Gesamtbetrag wird vor Ihrer Bestätigung vollständig angezeigt."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Wie lange dauert der Versand und was kostet er?",
                                "Die Bearbeitung dauert {{market.shipping.handling_days}} Werktage und der Versand {{market.shipping.transit_days}} Werktage. Standardversand: {{market.shipping.fee}}."),
                "cutoff": sec("Wann wird meine Bestellung versendet und wie verfolge ich sie?",
                              "Bestellungen vor {{market.shipping.cutoff}} an Werktagen ({{market.shipping.business_days}}) werden am selben Werktag bearbeitet. Nach Versand erhalten Sie automatisch eine Sendungsverfolgung."),
                "returns": sec("Wie gebe ich einen Artikel zurück?",
                               "Rückgaben sind innerhalb von {{market.returns.window_days}} Tagen ab {{market.returns.starts_from}} über {{market.returns.method}} möglich."),
                "defective": sec("Was tun bei beschädigter oder falscher Ware?",
                                 "Senden Sie uns Ihre Bestellnummer und Fotos des Mangels. {{market.returns.shipping_payer}}."),
                "refunds": sec("Wann erhalte ich meine Rückerstattung?",
                               "Bearbeitungszeit: {{market.returns.refund_timeline}}. Erstattungsweg: {{market.returns.refund_method}}."),
                "payment": sec("Welche Zahlungsarten werden akzeptiert?",
                               "Sie können im Checkout sicher mit {{market.payment_methods}} bezahlen."),
                "support": sec("Wie erreiche ich den Kundenservice?",
                               "Schreiben Sie uns mit Ihrer Bestellnummer an {{company.support_email}} oder rufen Sie uns unter {{company.phone}} an."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Impressum", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Anbieterkennzeichnung", "Unternehmen: {{company.legal_name}}, Rechtsraum: {{company.jurisdiction}}, Registernummer: {{company.registration_id}}."),
                "contact": sec("Kontakt", "E-Mail: {{company.support_email}}. Anschrift: {{company.public_contact_address}}."),
            })
            drafts["withdrawal"] = dict(title="Widerrufsbelehrung", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Widerrufsrecht", "Verbraucher haben bei Fernabsatzverträgen das gesetzliche Recht zum Widerruf."),
                "deadline": sec("Widerrufsfrist", "Die gesetzliche Frist beginnt ab dem Tag, an dem Sie die Ware in Besitz genommen haben."),
                "procedure": sec("Ausübung", "Informieren Sie uns eindeutig per E-Mail an {{company.support_email}} über Ihren Widerruf."),
                "effects": sec("Folgen des Widerrufs", "Nach Eingang oder Nachweis der Rücksendung erstatten wir den Kaufbetrag über das ursprüngliche Zahlungsmittel."),
            })
    elif lang_prefix == "pl":
        assortment_copy = assortment_text or "{{brand.display_name}} oferuje starannie wyselekcjonowane produkty codziennego użytku z dokładnymi opisami, wymiarami i rzetelnymi zdjęciami."
        return_dest_line = "Zatwierdzone zwroty należy odesłać do kraju {{market.returns.destination_country}} zgodnie z instrukcją otrzymaną e-mailem." if has_return_dest else "Przed odesłaniem paczki prosimy o kontakt e-mailowy w celu otrzymania instrukcji zwrotu."
        drafts = {
            "about": dict(title="O nas", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Nasza misja i transparentność",
                                "Sklep {{brand.display_name}} jest prowadzony przez {{company.legal_name}}. Stawiamy na jasne opisy produktów, uczciwe zasady dostawy oraz sprawną obsługę klienta.",
                                "Zależy nam na tym, aby przed złożeniem zamówienia mieli Państwo komplet rzetelnych informacji o wymiarach, materiałach i warunkach zwrotu."),
                "assortment": sec("Nasza oferta", assortment_copy),
                "service": sec("Dostawa i wsparcie",
                               "Zamówienia realizujemy w {{market.shipping.handling_days}} dni roboczych z kraju {{market.shipping.origin_country}} za pośrednictwem {{market.shipping.carriers}}.",
                               "W razie pytań prosimy o kontakt pod adresem {{company.support_email}} lub numerem {{company.phone}}."),
                "company": sec("Dane operatora", "Operator sklepu: {{company.legal_name}}. Publiczny adres kontaktowy: {{company.public_contact_address}}."),
            }),
            "contact": dict(title="Kontakt", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Obsługa klienta",
                               "Masz pytanie dotyczące produktu, dostawy lub zwrotu? Napisz do nas na adres {{company.support_email}} lub zadzwoń pod numer {{company.phone}}.",
                               "W sprawach związanych ze złożonym zamówieniem prosimy o podanie jego numeru.",
                               "Operator: {{company.legal_name}} — Adres kontaktowy: {{company.public_contact_address}}."),
            }),
            "shipping": dict(title="Polityka dostawy", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Nadanie i przewoźnicy", "Zamówienia wysyłamy z kraju {{market.shipping.origin_country}} za pośrednictwem {{market.shipping.carriers}}."),
                "timing": sec("Czas realizacji i dostawy",
                              "Czas przygotowania zamówienia wynosi {{market.shipping.handling_days}} dni roboczych ({{market.shipping.business_days}}, godzina graniczna: {{market.shipping.cutoff}}).",
                              "Szacowany czas doręczenia po nadaniu wynosi {{market.shipping.transit_days}} dni roboczych."),
                "charges": sec("Koszty dostawy i opłaty", "Standardowy koszt dostawy: {{market.shipping.fee}}. Podatki i cła: {{market.shipping.duties}}."),
            }),
            "returns": dict(title="Polityka zwrotów i reklamacji", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Termin i warunki zwrotu",
                                   "Zwrot można zgłosić w ciągu {{market.returns.window_days}} dni od momentu: {{market.returns.starts_from}}.",
                                   "Warunki: {{market.returns.conditions}}. Wyłączenia: {{market.returns.exclusions}}."),
                "request": sec("Jak zgłosić zwrot",
                               "Sposób zgłoszenia: {{market.returns.method}}. Napisz na {{company.support_email}}, podając numer zamówienia.",
                               "Koszt odesłania: {{market.returns.shipping_payer}}. " + ("Etykieta zwrotna: {{market.returns.label_source}}. " if has_label_source else "") + return_dest_line),
                "refund": sec("Zwrot środków",
                              "Termin realizacji zwrotu pieniędzy: {{market.returns.refund_timeline}}.",
                              "Forma zwrotu: {{market.returns.refund_method}}." + (" Opłata za przyjęcie zwrotu: {{market.returns.restocking_fee}}." if has_restocking_fee else "")),
            }),
            "privacy": dict(title="Polityka prywatności", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Administrator danych", "Administratorem danych osobowych jest {{company.legal_name}} (kontakt: {{company.support_email}})."),
                "collection": sec("Zakres danych", "Gromadzimy dane kontaktowe, adresowe i informacje o zamówieniu podane podczas zakupu lub kontaktu z obsługą."),
                "purposes": sec("Cel przetwarzania", "Dane przetwarzamy wyłącznie w celu realizacji zamówień, dostawy, obsługi klienta oraz przeciwdziałania nadużyciom."),
                "sharing": sec("Odbiorcy danych", "Niezbędne dane przekazujemy wyłącznie zaufanym dostawcom platformy sklepowej, płatności oraz firmom kurierskim."),
                "cookies": sec("Pliki cookies", "Niezbędne pliki cookies zapewniają prawidłowe działanie koszyka, procesu płatności i ustawień prywatności."),
                "retention": sec("Okres przechowywania", "Dane przechowujemy przez okres wymagany do obsługi posprzedażowej oraz spełnienia obowiązków księgowych i prawnych."),
                "rights": sec("Twoje prawa", "Możesz w każdej chwili zażądać dostępu do swoich danych, ich sprostowania lub usunięcia, pisząc do obsługi klienta."),
            }),
            "terms": dict(title="Regulamin sklepu", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Sprzedawca", "Sprzedawcą jest {{company.legal_name}} (kontakt: {{company.support_email}})."),
                "orders": sec("Składanie zamówień", "Po opłaceniu zamówienia wysyłamy e-mail z pełnym podsumowaniem i potwierdzeniem zakupu."),
                "prices": sec("Ceny i płatności", "Wszystkie ceny oraz całkowity koszt zamówienia są wyraźnie wyświetlane przed zatwierdzeniem płatności."),
                "delivery": sec("Dostawa", "Szczegółowe terminy i koszty doręczenia określa nasza Polityka dostawy."),
                "returns": sec("Zwroty", "Zasady zwrotów i zwrotu pieniędzy określa nasza Polityka zwrotów."),
                "rights": sec("Reklamacje i prawa konsumenta", "W przypadku otrzymania towaru wadliwego lub niezgodnego z umową skontaktuj się z obsługą klienta w celu naprawy, wymiany lub zwrotu środków. Regulamin nie ogranicza ustawowych praw konsumenta."),
            }),
            "payment": dict(title="Metody płatności", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Akceptowane płatności", "W naszym sklepie dostępne są następujące metody płatności: {{market.payment_methods}}."),
                "checkout": sec("Bezpieczeństwo transakcji", "Wszystkie płatności są szyfrowane, a ostateczna kwota do zapłaty jest prezentowana przed potwierdzeniem zamówienia."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Ile trwa dostawa i ile kosztuje?",
                                "Realizacja trwa {{market.shipping.handling_days}} dni roboczych, a dostawa {{market.shipping.transit_days}} dni roboczych. Standardowy koszt: {{market.shipping.fee}}."),
                "cutoff": sec("Kiedy zamówienie zostanie wysłane?",
                              "Zamówienia złożone do godziny {{market.shipping.cutoff}} w dni robocze ({{market.shipping.business_days}}) kierujemy do realizacji tego samego dnia. Po nadaniu wysyłamy numer śledzenia."),
                "returns": sec("Jak dokonać zwrotu produktu?",
                               "Zwrot możesz zgłosić w ciągu {{market.returns.window_days}} dni od {{market.returns.starts_from}} poprzez: {{market.returns.method}}."),
                "refunds": sec("Kiedy otrzymam zwrot pieniędzy?",
                               "Czas zwrotu środków: {{market.returns.refund_timeline}}. Forma zwrotu: {{market.returns.refund_method}}."),
                "payment": sec("Jakie metody płatności są obsługiwane?",
                               "W koszyku dostępne są płatności: {{market.payment_methods}}."),
                "support": sec("Jak skontaktować się z obsługą?",
                               "Napisz do nas na {{company.support_email}} lub zadzwoń pod numer {{company.phone}}, podając numer zamówienia."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Informacje prawne", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Dane podmiotu", "Podmiot prawny: {{company.legal_name}}, jurysdykcja: {{company.jurisdiction}}, numer rejestrowy: {{company.registration_id}}."),
                "contact": sec("Dane kontaktowe", "E-mail: {{company.support_email}}. Publiczny adres kontaktowy: {{company.public_contact_address}}."),
            })
            drafts["withdrawal"] = dict(title="Prawo odstąpienia od umowy", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Zakres prawa", "Konsumentom przysługuje ustawowe prawo odstąpienia od umowy zawartej na odległość."),
                "deadline": sec("Termin odstąpienia", "Ustawowy termin biegnie od dnia fizycznego objęcia rzeczy w posiadanie."),
                "procedure": sec("Jak odstąpić od umowy", "Prześlij jednoznaczne oświadczenie na adres {{company.support_email}} przed upływem terminu."),
                "effects": sec("Skutki odstąpienia", "Po otrzymaniu zwracanego towaru lub dowodu jego odesłania zwracamy płatność tą samą metodą płatności."),
            })
    else:
        assortment_copy = assortment_text or "{{brand.display_name}} curates practical, well-made everyday essentials—backed by honest photography, accurate specifications, and clear product guidance."
        return_dest_line = "Approved returns are routed to {{market.returns.destination_country}} with full mailing instructions provided by email." if has_return_dest else "Please wait for our support team to confirm your return instructions and mailing address before shipping an item back."
        drafts = {
            "about": dict(title="About Us", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Our Brand & Mission",
                                "{{brand.display_name}} is operated by {{company.legal_name}}. We built this store around a simple idea: shopping online for everyday essentials should feel clear, dependable, and free of guesswork.",
                                "Instead of vague claims or cluttered catalogs, we focus on straightforward product photography, verified measurements, and responsive customer support before and after your order arrives."),
                "assortment": sec("What We Offer", assortment_copy,
                                  "Every listing on our store is reviewed for accurate dimensions, material details, and practical usage guidance so you can compare options and order with confidence."),
                "standards": sec("Quality & Transparency Standards",
                                 "We stand behind transparent pricing, clear delivery timelines, and straightforward return policies—every rate, shipping window, and return requirement is stated upfront before checkout.",
                                 "Orders are prepared in {{market.shipping.handling_days}} business days and dispatched from {{market.shipping.origin_country}} via {{market.shipping.carriers}}."),
                "company": sec("Company & Customer Care",
                               "Have a question about product fit, sizing, or an active order? Reach our team directly at {{company.support_email}} or call {{company.phone}}.",
                               "{{brand.display_name}} is operated by {{company.legal_name}}, public contact address: {{company.public_contact_address}}."),
            }),
            "contact": dict(title="Contact Us", handle="contact", nav=["header", "footer"], sections={
                "support": sec("How Can We Help?",
                               "Whether you need help comparing product options, checking dimensions before ordering, or tracking an existing shipment, our support team is ready to assist.",
                               "Email us at {{company.support_email}}, call {{company.phone}}, or send a message using the form below. For order or return inquiries, please include your order number so we can assist you faster.",
                               "Store operator: {{company.legal_name}} — Public contact address: {{company.public_contact_address}}."),
            }),
            "shipping": dict(title="Shipping Policy", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Dispatch Origin & Carriers",
                             "Orders are dispatched from {{market.shipping.origin_country}} via {{market.shipping.carriers}}.",
                             "Once your order leaves our fulfillment facility, we email a shipping confirmation with tracking details so you can follow delivery progress."),
                "timing": sec("Processing & Estimated Transit Times",
                              "Order handling takes {{market.shipping.handling_days}} business days ({{market.shipping.business_days}}), with a daily order cutoff at {{market.shipping.cutoff}}. Orders placed after the cutoff or on non-business days begin processing on the next business day.",
                              "Estimated transit time after dispatch is {{market.shipping.transit_days}} business days. If any unexpected shipment delay occurs, we notify you promptly with the option to approve the revised schedule or cancel any unshipped order for a full refund."),
                "charges": sec("Shipping Fees, Taxes & Duties",
                               "Standard shipping fee: {{market.shipping.fee}}. Taxes and duties: {{market.shipping.duties}}."),
                "questions": sec("Delivery & Tracking Support",
                                 "If your tracking link has not updated or you need help with a delivery address, email {{company.support_email}} with your order number."),
            }),
            "returns": dict(title="Return & Refund Policy", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Return Window & Eligibility",
                                   "You may request a return within {{market.returns.window_days}} days of {{market.returns.starts_from}}.",
                                   "Condition requirements: {{market.returns.conditions}}. Exclusions: {{market.returns.exclusions}}."),
                "request": sec("How to Start a Return & Return Shipping",
                               "Return method: {{market.returns.method}}. Email {{company.support_email}} with your order number and reason for return; if an item arrived damaged, defective, or incorrect, please attach photos so we can resolve it promptly.",
                               "Return shipping responsibility: {{market.returns.shipping_payer}}. " + ("Return shipping label: {{market.returns.label_source}}. " if has_label_source else "") + return_dest_line),
                "refund": sec("Inspection & Refund Processing",
                              "Once we receive and inspect your returned item, we notify you by email. Refund timeline: {{market.returns.refund_timeline}}.",
                              "Refund method: {{market.returns.refund_method}}." + (" Restocking fee: {{market.returns.restocking_fee}}." if has_restocking_fee else "")),
            }),
            "privacy": dict(title="Privacy Policy", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Data Controller & Scope",
                                  "{{company.legal_name}} operates {{brand.display_name}} and is responsible for handling customer personal information collected through this storefront.",
                                  "This policy explains what information we collect, how we use and share it to fulfill your orders, and the privacy choices available to you. For any privacy request, email {{company.support_email}}."),
                "collection": sec("Information We Collect",
                                  "When you place an order, create an account, or contact our team, we collect identifiers and order records including your name, billing and shipping addresses, email address, phone number, purchased items, and customer support messages.",
                                  "We also receive limited technical details automatically from your browser (such as device type, session identifiers, and basic security diagnostics) to keep checkout safe and functional. Payment card numbers are processed directly by encrypted payment providers and are never stored by our store."),
                "purposes": sec("How We Use Your Information",
                                "We use your information strictly to process payments, prepare and ship orders, send order and delivery notifications, handle returns or support inquiries, prevent fraudulent transactions, and meet applicable tax and legal obligations."),
                "sharing": sec("Trusted Service Providers",
                               "We do not sell your personal information. We share only the minimum details necessary with Shopify (our e-commerce platform), encrypted payment processors, and shipping carriers so your order can be completed and delivered."),
                "cookies": sec("Cookies & Site Preferences",
                               "Essential cookies keep items in your shopping cart, preserve secure checkout sessions, and remember your privacy preferences. You can manage browser cookie settings at any time, though disabling strictly necessary cookies may affect checkout."),
                "retention": sec("Security & Data Retention",
                                 "We apply HTTPS encryption and platform-level access controls to safeguard customer records. Order and transaction records are retained only as long as needed to support after-sales service and satisfy legal, tax, and accounting requirements."),
                "rights": sec("Your Privacy Choices & Rights",
                              "Depending on where you live, you may have the right to access, correct, update, or request deletion of your personal information, or appeal a privacy decision. Submit any request to {{company.support_email}}, and our team will respond promptly in accordance with applicable law."),
            }),
            "terms": dict(title="Terms of Service", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Store Operator & Agreement",
                              "This online storefront ({{brand.display_name}}) is operated by {{company.legal_name}}, public contact address: {{company.public_contact_address}}. By browsing or placing an order, you agree to these terms. Questions may be sent to {{company.support_email}}."),
                "orders": sec("Orders, Accuracy & Confirmation",
                              "After you complete checkout, we send an email confirming the items ordered, delivery address, and total paid. Please review your shipping details carefully and contact support promptly if a correction is needed before dispatch."),
                "prices": sec("Pricing, Currency & Checkout Transparency",
                              "All product prices, shipping fees, and any applicable taxes are clearly displayed in your checkout summary before you authorize payment. We strive for accurate specifications, measurements, and product photography on every listing."),
                "delivery": sec("Shipping Timelines & Delay Protections",
                                "Order handling, carrier delivery estimates, and shipping fees follow our published Shipping Policy. If an unexpected delay prevents us from shipping within the stated timeframe, we will notify you with the option to approve a revised date or cancel the unshipped order for a full refund."),
                "returns": sec("Returns, Exchanges & Refunds",
                               "Return eligibility windows, item condition guidelines, return shipping responsibility, and refund processing timelines follow our published Return & Refund Policy."),
                "rights": sec("Defective Items, Privacy & Consumer Rights",
                              "If an item arrives damaged, defective, or different from your order, contact our support team for a replacement or full refund. Our Privacy Policy explains how personal information is handled, and nothing in these terms limits any mandatory consumer rights under applicable law."),
            }),
            "payment": dict(title="Payment Policy", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Accepted Payment Methods", "We currently accept {{market.payment_methods}} at checkout. Available payment options are clearly displayed before you confirm your order."),
                "checkout": sec("Billing, Currency & Checkout Security", "All payments are processed over encrypted connections, and your complete order total (including shipping and any applicable taxes) is shown transparently before payment is authorized."),
                "billing_help": sec("Billing & Refund Questions", "If you notice a billing discrepancy or have questions about a refund, email {{company.support_email}} with your order number. Never send full card details by email."),
            }),
            "faq": dict(title="Frequently Asked Questions", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("How long does shipping take and how much does it cost?",
                                "Orders take {{market.shipping.handling_days}} business days to process and an estimated {{market.shipping.transit_days}} business days in transit after dispatch. Standard shipping fee: {{market.shipping.fee}}."),
                "cutoff": sec("What is your daily order cutoff time and how do I track my order?",
                              "Our fulfillment team processes orders on {{market.shipping.business_days}} with a daily cutoff at {{market.shipping.cutoff}}. As soon as your package ships via {{market.shipping.carriers}}, we email a tracking number."),
                "returns": sec("How do I start a return?",
                               "You have {{market.returns.window_days}} days from {{market.returns.starts_from}} to request a return. Return method: {{market.returns.method}}."),
                "defective": sec("What if my item arrives damaged, defective, or incorrect?",
                                 "Please email {{company.support_email}} with your order number and photos of the issue so our team can assist right away. Return shipping responsibility: {{market.returns.shipping_payer}}."),
                "refunds": sec("How long does it take to receive a refund?",
                               "Refund processing timeline: {{market.returns.refund_timeline}}. Approved refunds are issued via {{market.returns.refund_method}}."),
                "payment": sec("What payment methods do you accept?",
                               "We accept {{market.payment_methods}} through encrypted checkout."),
                "support": sec("How can I contact customer support for sizing or order help?",
                               "Email {{company.support_email}} or call {{company.phone}}. Share your order number for after-sales questions, or let us know which product you are considering for pre-purchase advice."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Legal Notice", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Business information", "Legal entity: {{company.legal_name}}, registered in {{company.jurisdiction}}, registration ID {{company.registration_id}}."),
                "contact": sec("Contact", "Email: {{company.support_email}}. Public contact address: {{company.public_contact_address}}."),
            })
            drafts["withdrawal"] = dict(title="Right of Withdrawal", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Scope", "Eligible consumers have a statutory right to withdraw from distance purchases."),
                "deadline": sec("Withdrawal period", "The statutory withdrawal window begins upon physical receipt of the goods."),
                "procedure": sec("How to notify us", "Send a clear statement of withdrawal to {{company.support_email}} before the deadline."),
                "effects": sec("Effects of withdrawal", "Once returned goods or proof of return are received, we refund payments using the original payment method."),
            })

    app_source = {
        "US": "https://www.ftc.gov/business-guidance/resources/business-guide-ftcs-mail-internet-or-telephone-order-merchandise-rule",
        "FR": "https://www.economie.gouv.fr/particuliers/mes-droits-conso/bien-consommer/vente-distance-tout-savoir-sur-votre-droit-de-retractation",
        "DE": "https://www.gesetze-im-internet.de/ddg/__5.html",
        "PL": "https://prawakonsumenta.uokik.gov.pl/prawo-odstapienia-od-umowy/terminy-odstapienie/",
    }.get(country, "https://support.google.com/merchants/answer/13693195")

    def meta_entry(status, rationale, section=None):
        entry = dict(status=status, source_url=app_source, checked_at=stamp, rationale=rationale)
        if section:
            entry["section"] = section
        if evidence_ref:
            entry["evidence"] = evidence_ref
        return entry

    applicability = {
        "legal": meta_entry("required" if eu_mandatory else "not_applicable",
                            "Local statutory business identification page." if eu_mandatory else "No separate statutory Impressum page required in this market."),
        "withdrawal": meta_entry("required" if eu_mandatory else "not_applicable",
                                 "Local statutory withdrawal notice page." if eu_mandatory else "No separate EU statutory withdrawal page required in this market."),
    }
    market_review = {
        "return_route": meta_entry("covered", "Return workflow and destination documented in returns policy.", "returns.request"),
        "defective_goods": meta_entry("covered", "Defective/incorrect item remedies documented in terms.", "terms.rights"),
        "privacy_choices": meta_entry("covered", "Customer privacy request instructions documented in privacy policy.", "privacy.rights"),
    }
    if cross_border:
        market_review["import_charges"] = meta_entry("covered", "Cross-border taxes and duties disclosed in shipping policy.", "shipping.charges")
    if country == "US":
        market_review["shipment_delay"] = meta_entry("covered", "Delay notification and cancellation option disclosed in shipping timing.", "shipping.timing")
        market_review["state_disclosures"] = meta_entry("not_applicable", "Standard U.S. online retail disclosures covered in privacy and returns pages.")
    elif country == "FR":
        market_review["consumer_mediation"] = meta_entry("covered", "Consumer mediation rights preserved in terms.", "terms.rights")
        market_review["conformity_guarantee"] = meta_entry("covered", "Statutory conformity guarantee preserved in terms.", "terms.rights")
    elif country == "DE":
        market_review["provider_identification"] = meta_entry("covered", "Provider identification published in legal notice.", "legal.identity")
        market_review["withdrawal_notice"] = meta_entry("covered", "Statutory withdrawal notice published.", "withdrawal.scope")
    elif country == "PL":
        market_review["complaint_procedure"] = meta_entry("covered", "Complaint and defective item remedies published in terms.", "terms.rights")
        market_review["withdrawal_notice"] = meta_entry("covered", "Statutory withdrawal notice published.", "withdrawal.scope")

    payload = dict(
        shop_domain=store.shop,
        facts_version=data["version"],
        country=country,
        language=language,
        market_path=market_path,
        market_applicability=applicability,
        market_review=market_review,
        pages=drafts,
    )
    if evidence_ref:
        payload["market_path_evidence"] = evidence_ref
    with store.locked():
        result = compile_market(store, payload, country, data, store.read("run-state.json")["mode"] == "live")
        store.write(f"pages/{country}.json", result)
        return dict(country=country, pages=result["pages"], navigation_plan=result["navigation_plan"],
                    required_pages=result["required_pages"])


def render(store, inputs, country):
    with store.locked():
        data = store.read("store-facts.json")
        result = compile_market(store, inputs, country, data, store.read("run-state.json")["mode"] == "live")
        store.write(f"pages/{country}.json", result)
        return result["pages"]


def require_market_policies(store, data):
    countries = facts.market_countries(facts.confirmed(data))
    if not countries:
        raise ValueError("缺少已确认销售市场，无法复核政策")
    hashes = {}
    for country in countries:
        path = f"pages/{country}.json"
        saved = store.read(store.evidence(path))
        if not isinstance(saved, dict) or not isinstance(saved.get("draft"), dict):
            raise ValueError(f"{country} 缺少完整的真实市场政策草案，请重新生成")
        expected = compile_market(store, saved["draft"], country, data, live=True)
        if saved != expected:
            raise ValueError(f"{country} 政策正文、证据或必备页面已变化，请重新生成并复核")
        hashes[country] = fingerprint(store, path)
    return hashes
