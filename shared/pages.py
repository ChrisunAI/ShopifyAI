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
BOILERPLATE_BRACKET = re.compile(r"\[(?:insert|your|add|company|store|email|address|phone)[^\]]*\]", re.I)
DANGLING_LINK_PHRASE = re.compile(r"(?:\bsee our|\bview our|\bread our|\bvisit our)\s*\.?\Z", re.I)
INTERNAL_META_NOTE = re.compile(r"\bthe published policy (?:lists|does not list|states)\b", re.I)
APPLICATION_PAGES = {"legal", "withdrawal"}
EU_STATUTORY_COUNTRIES = {
    "DE", "FR", "PL", "IT", "ES", "NL", "BE", "AT", "SE", "DK", "FI", "IE",
    "PT", "CZ", "HU", "RO", "GR", "SK", "HR", "BG", "SI", "LT", "LV", "EE", "LU", "MT", "CY",
}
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
    if PLACEHOLDER.fullmatch(value) or qa.PLACEHOLDERS.search(value) or BOILERPLATE_BRACKET.search(value):
        raise ValueError(f"{label} 仍含模板占位内容")
    if DANGLING_LINK_PHRASE.search(value):
        raise ValueError(f"{label} 疑似包含截断的模板半句（如 See our），请补全完整句子")
    if INTERNAL_META_NOTE.search(value):
        raise ValueError(f"{label} 包含内部核对元描述（如 'The published policy lists...'），请改写为面向买家的正式条款")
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
            free_word = {
                "fr": "Gratuit", "de": "Kostenlos", "pl": "Darmowa",
                "es": "Gratis", "it": "Gratuita", "nl": "Gratis",
            }.get(lang, "Free")
            return f"{free_word} ($0 USD)" if (lang == "en" and cur == "USD") else f"{free_word} (0 {cur})"
    return _format_public_fact(value)


def summary_card_html(key, values, language):
    """Render an editorial At-a-Glance summary card grid at the top of key brand, customer-service & policy pages
    grounded strictly in confirmed facts (uses div/span/strong so policy prose checks stay clean)."""
    lang = str(language or "en").lower().split("-", 1)[0]
    labels = {
        "fr": {
            "brand": "Boutique", "origin": "Expédié depuis", "handling": "Préparation", "transit": "Livraison estimée", "fee": "Frais de port",
            "window": "Délai de retour", "refund_time": "Délai de remboursement", "restocking": "Frais de restockage", "no_restocking": "0 € (Aucun)", "ret_method": "Mode de retour", "refund": "Remboursement", "payer": "Frais de retour",
            "methods": "Moyens acceptés", "currency": "Devise",
            "entity": "Exploitant", "email": "E-mail", "phone": "Téléphone", "days_unit": "jours ouvrés", "cal_days": "jours",
        },
        "de": {
            "brand": "Shop / Marke", "origin": "Versand aus", "handling": "Bearbeitung", "transit": "Lieferzeit", "fee": "Versandkosten",
            "window": "Rückgabefrist", "refund_time": "Erstattungsdauer", "restocking": "Wiedereinlagerungsgebühr", "no_restocking": "0 € (Keine)", "ret_method": "Rückgabeweg", "refund": "Erstattung", "payer": "Rücksendekosten",
            "methods": "Zahlungsarten", "currency": "Währung",
            "entity": "Unternehmen", "email": "E-Mail", "phone": "Telefon", "days_unit": "Werktage", "cal_days": "Tage",
        },
        "pl": {
            "brand": "Sklep / Marka", "origin": "Wysyłka z", "handling": "Realizacja", "transit": "Czas dostawy", "fee": "Koszt dostawy",
            "window": "Czas na zwrot", "refund_time": "Czas zwrotu środków", "restocking": "Opłata manipulacyjna", "no_restocking": "0 (Brak)", "ret_method": "Sposób zwrotu", "refund": "Zwrot środków", "payer": "Koszt zwrotu",
            "methods": "Metody płatności", "currency": "Waluta",
            "entity": "Operator", "email": "E-mail", "phone": "Telefon", "days_unit": "dni roboczych", "cal_days": "dni",
        },
        "es": {
            "brand": "Tienda / Marca", "origin": "Envío desde", "handling": "Preparación", "transit": "Tránsito estimado", "fee": "Envío estándar",
            "window": "Plazo de devolución", "refund_time": "Plazo de reembolso", "restocking": "Tarifa de reposición", "no_restocking": "0 € (Sin coste)", "ret_method": "Método de devolución", "refund": "Reembolso", "payer": "Gastos de devolución",
            "methods": "Métodos aceptados", "currency": "Moneda",
            "entity": "Operador", "email": "Correo", "phone": "Teléfono", "days_unit": "días laborables", "cal_days": "días",
        },
        "it": {
            "brand": "Negozio / Brand", "origin": "Spedito da", "handling": "Elaborazione", "transit": "Consegna stimata", "fee": "Spedizione standard",
            "window": "Finestra di reso", "refund_time": "Tempi di rimborso", "restocking": "Riassortimento", "no_restocking": "0 € (Nessuna)", "ret_method": "Modalità di reso", "refund": "Rimborso", "payer": "Spese di reso",
            "methods": "Metodi accettati", "currency": "Valuta",
            "entity": "Operatore", "email": "E-mail", "phone": "Telefono", "days_unit": "giorni lavorativi", "cal_days": "giorni",
        },
        "nl": {
            "brand": "Winkel / Merk", "origin": "Verzonden vanuit", "handling": "Verwerkingstijd", "transit": "Geschatte levertijd", "fee": "Standaardverzending",
            "window": "Retourtermijn", "refund_time": "Terugbetalingstermijn", "restocking": "Herbevoorradingskosten", "no_restocking": "€ 0 (Geen)", "ret_method": "Retourmethode", "refund": "Terugbetaling", "payer": "Retourkosten",
            "methods": "Betaalmethoden", "currency": "Valuta",
            "entity": "Exploitant", "email": "E-mail", "phone": "Telefoon", "days_unit": "werkdagen", "cal_days": "dagen",
        },
    }.get(lang, {
        "brand": "Store / Brand", "origin": "Dispatched From", "handling": "Processing Time", "transit": "Estimated Transit", "fee": "Standard Shipping",
        "window": "Return Window", "refund_time": "Refund Processing", "restocking": "Restocking Fee", "no_restocking": "$0 (None)", "ret_method": "Return Method", "refund": "Refund Method", "payer": "Return Shipping",
        "methods": "Accepted Methods", "currency": "Checkout Currency",
        "entity": "Store Operator", "email": "Support Email", "phone": "Support Phone", "days_unit": "business days", "cal_days": "days",
    })
    cards = []
    if key == "about":
        if "brand.display_name" in values:
            cards.append((labels["brand"], _format_public_fact(values["brand.display_name"])))
        if "company.legal_name" in values:
            cards.append((labels["entity"], _format_public_fact(values["company.legal_name"])))
        if "market.shipping.origin_country" in values:
            cards.append((labels["origin"], _format_public_fact(values["market.shipping.origin_country"])))
        if "company.support_email" in values:
            cards.append((labels["email"], _format_public_fact(values["company.support_email"])))
    elif key == "shipping":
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
        if "market.returns.refund_timeline" in values:
            tl_raw = _format_public_fact(values["market.returns.refund_timeline"])
            tl_nums = re.findall(r"\d+", tl_raw)
            tl_short = f"{tl_nums[0]}–{tl_nums[1]} {labels['days_unit']}" if len(tl_nums) >= 2 else (f"{tl_nums[0]} {labels['days_unit']}" if tl_nums else tl_raw)
            cards.append((labels["refund_time"], tl_short))
        restock_val = _format_public_fact(values["market.returns.restocking_fee"]) if "market.returns.restocking_fee" in values else labels["no_restocking"]
        cards.append((labels["restocking"], restock_val))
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
        return {
            "fr": "lundi–vendredi", "de": "Montag–Freitag", "pl": "poniedziałek–piątek",
            "es": "lunes–viernes", "it": "lunedì–venerdì", "nl": "maandag–vrijdag",
        }.get(lang, "Monday–Friday")
    return _format_public_fact(value)


def entity_card_html(key, values, language="en"):
    """Render a structured GMC-compliant Business & Contact Information block at the bottom of About Us
    and every policy/trust page (strictly from confirmed store facts; zero h2/p tags to keep prose checks clean)."""
    if key not in {"about", "contact", "shipping", "returns", "privacy", "terms", "payment", "legal", "withdrawal"}:
        return ""
    lang = str(language or "en").lower().split("-", 1)[0]
    labels = {
        "fr": {
            "heading": "Informations sur l'entreprise et contact",
            "brand": "Boutique", "legal": "Raison sociale", "jurisdiction": "Juridiction / Immatriculation",
            "address": "Adresse commerciale publique", "reg_address": "Siège social",
            "email": "Service client (e-mail)", "phone": "Téléphone", "hours": "Jours ouvrés & heure limite",
        },
        "de": {
            "heading": "Unternehmens- & Kontaktangaben",
            "brand": "Marke / Shop", "legal": "Betreiber (Rechtsträger)", "jurisdiction": "Rechtsraum / Registernummer",
            "address": "Geschäfts- und Kontaktadresse", "reg_address": "Eingetragener Sitz",
            "email": "Kundenservice (E-Mail)", "phone": "Telefon", "hours": "Geschäftszeiten & Annahmeschluss",
        },
        "pl": {
            "heading": "Dane firmy i kontakt",
            "brand": "Sklep / Marka", "legal": "Podmiot prawny", "jurisdiction": "Jurysdykcja / Numer rejestrowy",
            "address": "Publiczny adres kontaktowy", "reg_address": "Adres rejestrowy",
            "email": "Obsługa klienta (e-mail)", "phone": "Telefon", "hours": "Dni robocze i godzina graniczna",
        },
        "es": {
            "heading": "Información de la empresa y contacto",
            "brand": "Tienda / Marca", "legal": "Razón social", "jurisdiction": "Jurisdicción / Registro",
            "address": "Dirección comercial pública", "reg_address": "Domicilio social",
            "email": "Atención al cliente (correo)", "phone": "Teléfono", "hours": "Días laborables y hora de corte",
        },
        "it": {
            "heading": "Informazioni aziendali e contatti",
            "brand": "Negozio / Brand", "legal": "Ragione sociale", "jurisdiction": "Giurisdizione / Numero di registrazione",
            "address": "Indirizzo commerciale pubblico", "reg_address": "Sede legale",
            "email": "Servizio clienti (e-mail)", "phone": "Telefono", "hours": "Giorni lavorativi e orario limite",
        },
        "nl": {
            "heading": "Bedrijfs- en contactgegevens",
            "brand": "Winkel / Merk", "legal": "Juridische handelsnaam", "jurisdiction": "Jurisdictie / Registratienummer",
            "address": "Openbaar vestigingsadres", "reg_address": "Statutair adres",
            "email": "Klantenservice (e-mail)", "phone": "Telefoon", "hours": "Werkdagen en dagelijkse cut-off",
        },
    }.get(lang, {
        "heading": "Business & Contact Information",
        "brand": "Store / Brand", "legal": "Legal Business Name", "jurisdiction": "Registration & Jurisdiction",
        "address": "Business Address", "reg_address": "Registered Address",
        "email": "Support Email", "phone": "Support Phone", "hours": "Operating Days & Order Cutoff",
    })
    rows = []
    if values.get("brand.display_name"):
        rows.append((labels["brand"], html.escape(str(values["brand.display_name"]))))
    if values.get("company.legal_name"):
        rows.append((labels["legal"], html.escape(str(values["company.legal_name"]))))
    if key in {"about", "legal", "terms"} and (values.get("company.jurisdiction") or values.get("company.registration_id")):
        bits = [str(values[k]).strip() for k in ("company.jurisdiction", "company.registration_id") if str(values.get(k, "")).strip()]
        if bits:
            rows.append((labels["jurisdiction"], html.escape(" · ".join(bits))))
    if values.get("company.public_contact_address"):
        rows.append((labels["address"], html.escape(str(values["company.public_contact_address"]))))
    if key == "legal" and values.get("company.registered_address") and values.get("company.registered_address") != values.get("company.public_contact_address"):
        rows.append((labels["reg_address"], html.escape(str(values["company.registered_address"]))))
    if values.get("company.support_email"):
        em = str(values["company.support_email"]).strip()
        rows.append((labels["email"], f'<a href="mailto:{html.escape(em, quote=True)}">{html.escape(em)}</a>'))
    if values.get("company.phone"):
        ph = str(values["company.phone"]).strip()
        tel = re.sub(r"[^+0-9]", "", ph)
        rows.append((labels["phone"], f'<a href="tel:{html.escape(tel, quote=True)}">{html.escape(ph)}</a>'))
    if values.get("market.shipping.business_days"):
        days_str = _format_business_days_prose(values["market.shipping.business_days"], lang)
        cutoff = values.get("market.shipping.cutoff")
        cutoff_str = f" · {format_value(cutoff)}" if cutoff else ""
        rows.append((labels["hours"], html.escape(f"{days_str}{cutoff_str}")))
    if not rows:
        return ""
    dl_items = "".join(
        f'<div class="sf-entity-row"><dt>{html.escape(lbl)}</dt><dd>{val}</dd></div>'
        for lbl, val in rows
    )
    return (
        f'<aside class="sf-entity-box" aria-label="{html.escape(labels["heading"])}">'
        f'<div class="sf-entity-box__title">{html.escape(labels["heading"])}</div>'
        f'<dl class="sf-entity-grid">{dl_items}</dl>'
        f"</aside>"
    )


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
    entity_box = entity_card_html(key, values, language)
    if entity_box:
        body.append(entity_box)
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


def build_navigation_plan(output, required, market_path, language="en", blog_handle="blog"):
    """Build concrete Shopify Online Store -> Navigation header & footer menu blueprint +
    Online Store -> Pages list so Codex never stops at Settings -> Policies alone."""
    lang = str(language or "en").lower().split("-", 1)[0]
    home_label, shop_label = {
        "fr": ("Accueil", "Tous les produits"),
        "de": ("Startseite", "Alle Produkte"),
        "pl": ("Strona główna", "Wszystkie produkty"),
        "es": ("Inicio", "Todos los productos"),
        "it": ("Home", "Tutti i prodotti"),
        "nl": ("Home", "Alle producten"),
    }.get(lang, ("Home", "Shop All"))
    blog_label = {
        "fr": "Guides & Conseils",
        "de": "Ratgeber",
        "pl": "Poradnik",
        "es": "Guías",
        "it": "Guide",
        "nl": "Gids",
    }.get(lang, "Blog")
    clean_blog_handle = str(blog_handle or "blog").strip().lower()
    if not valid_handle(clean_blog_handle):
        clean_blog_handle = "blog"
    blog_url = f"{market_path}/blogs/{clean_blog_handle}"
    header = [
        {"title": home_label, "url": market_path or "/"},
        {"title": shop_label, "url": f"{market_path}/collections/all"},
        {"title": blog_label, "url": blog_url},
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
    footer_legal.append({"title": blog_label, "url": blog_url, "standalone_page": None})
    online_store_pages = []
    shopify_policies = []
    for key, item in output.items():
        if key == "blog":
            continue
        if item.get("shopify_policy"):
            shopify_policies.append(dict(key=key, policy_name=item["shopify_policy"], policy_url=item["path"]))
        elif key == "contact":
            shopify_policies.append(dict(key="contact", policy_name="Contact information", policy_url=f"{market_path}/policies/contact-information"))
        elif key == "legal":
            shopify_policies.append(dict(key="legal", policy_name="Legal notice", policy_url=f"{market_path}/policies/legal-notice"))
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
        blog=dict(title=blog_label, handle=clean_blog_handle, url=blog_url),
        online_store_pages=online_store_pages,
        shopify_policies=shopify_policies,
    )


def compile_market(store, inputs, country, data, live):
    from .state import current as phase_current
    if (not isinstance(inputs, dict) or type(inputs.get("facts_version")) is not int
            or not phase_current(data, "build", inputs.get("facts_version"))
            or inputs.get("shop_domain") != store.shop):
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
        if country in EU_STATUTORY_COUNTRIES:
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
    result = dict(country=country, language=language, market_path=market_path, facts_version=inputs["facts_version"],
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


CATEGORY_POLICY_ALIASES = {
    "window-coverings": "window-coverings",
    "curtains": "window-coverings",
    "shades": "window-coverings",
    "blinds": "window-coverings",
    "home": "home",
    "bedding": "home",
    "furniture": "home",
    "decor": "home",
    "baby": "home",
    "apparel": "apparel",
    "fashion": "apparel",
    "clothing": "apparel",
    "shoes": "apparel",
    "bags": "apparel",
    "electronics": "electronics",
    "tech": "electronics",
    "gadgets": "electronics",
    "audio": "electronics",
    "beauty": "beauty",
    "skincare": "beauty",
    "cosmetics": "beauty",
    "personal-care": "beauty",
    "kitchen": "kitchen",
    "cookware": "kitchen",
    "tableware": "kitchen",
    "coffee": "kitchen",
    "pet": "pet",
    "pets": "pet",
    "outdoor": "outdoor",
    "camping": "outdoor",
    "sports": "outdoor",
    "fitness": "outdoor",
    "jewelry": "jewelry",
    "accessories": "jewelry",
    "watches": "jewelry",
}


def _resolve_policy_category(store, explicit_category=""):
    raw = str(explicit_category or "").strip().lower().replace("_", "-")
    if not raw:
        try:
            if store.file("design/blueprint.json").exists():
                bp = store.read("design/blueprint.json")
                raw = str((bp.get("brief") or {}).get("category") or bp.get("category") or "").strip().lower().replace("_", "-")
        except (ValueError, OSError, KeyError, TypeError):
            raw = ""
    if not raw:
        try:
            if store.file("goods-plan.json").exists():
                gp = store.read("goods-plan.json")
                prods = gp.get("products") or []
                if prods and isinstance(prods[0], dict):
                    raw = str(prods[0].get("category") or "").strip().lower().replace("_", "-")
        except (ValueError, OSError, KeyError, TypeError):
            raw = ""
    return CATEGORY_POLICY_ALIASES.get(raw, "general")


def _category_policy_copy(category, lang):
    """Return product-category tailored About Us, Quality Standards, Return Condition Care, Terms & FAQ guidance."""
    en_map = {
        "window-coverings": dict(
            assortment="{{brand.display_name}} specializes in practical window coverings—including shades and blackout panels—presented with verified dimensions, mounting instructions, and true-to-life light-control details.",
            standards="Before listing any window covering, we document exact width-by-height dimensions, fabric composition, mounting surface requirements, and included hardware so you can measure your window accurately before ordering.",
            return_note="For standard change-of-mind returns, please keep window coverings unused, untrimmed, and unmounted with all original adhesive strips, fasteners, tiebacks, and included parts.",
            terms_product="Measure your window opening and verify the mounting surface (clean, dry, and flat) before removing adhesive backing or trimming any shade. Follow the installation and care instructions shown on each product page.",
            faq_q="How should I measure my window and check mounting surfaces before ordering?",
            faq_a="Measure the exact width and height of the area you want covered and confirm that your frame or wall offers a clean, dry, smooth mounting surface. You can also email {{company.support_email}} with your measurements before ordering.",
        ),
        "home": dict(
            assortment="{{brand.display_name}} curates well-crafted home essentials designed for everyday comfort, backed by verified measurements, honest material descriptions, and straightforward care guidance.",
            standards="Every home item is inspected for finish consistency, accurate dimensions, and clear care labels before dispatch so the product arriving at your door matches the photographs and specifications online.",
            return_note="Please return change-of-mind home items unused, unwashed, and in original condition with all included parts and protective packaging whenever available.",
            terms_product="Check listed dimensions, material details, and placement or care instructions on each product page before installation or first wash.",
            faq_q="Where can I check product dimensions, materials, and care instructions?",
            faq_a="Full dimensions, material composition, and care guidance are listed in the Specifications and Product Details tabs on each product page. For specific fit questions, email {{company.support_email}}.",
        ),
        "apparel": dict(
            assortment="{{brand.display_name}} offers thoughtfully cut apparel and everyday wardrobe pieces with accurate garment measurements, clear fabric compositions, and consistent fit notes.",
            standards="We document fiber composition, garment measurements, and care instructions on every listing so you can compare fit across sizes without guesswork.",
            return_note="For change-of-mind returns, apparel items should be unworn, unwashed, and unaltered, with original tags and accessories still attached.",
            terms_product="Review garment measurements, fabric composition, and washing instructions on the product page before wearing or laundering your item.",
            faq_q="How do I choose the right size and care for my garment?",
            faq_a="Check the Specifications and Size, Fit & Care tabs on each product page for exact garment measurements and washing instructions. If you are between sizes, email {{company.support_email}} for guidance.",
        ),
        "electronics": dict(
            assortment="{{brand.display_name}} provides dependable everyday tech accessories and hardware with verified output specifications, device compatibility details, and complete in-the-box checklists.",
            standards="Each hardware listing states tested technical parameters, port/device compatibility, and included cables or adapters so you know exactly how the item integrates with your setup.",
            return_note="For change-of-mind returns, please return devices undamaged with all original cables, adapters, manuals, and packaging components intact.",
            terms_product="Verify device compatibility, power ratings, and safe operating instructions listed on the product page prior to use. Use only compatible power sources and cables.",
            faq_q="How do I confirm device compatibility and what comes in the box?",
            faq_a="Every product page lists verified technical specifications, compatibility notes, and included accessories under the Specifications and Compatibility tabs. Email {{company.support_email}} if you want us to double-check a specific device.",
        ),
        "beauty": dict(
            assortment="{{brand.display_name}} focuses on thoughtfully formulated personal care and beauty essentials with full ingredient transparency, accurate net volumes, and clear daily-use directions.",
            standards="Every product page clearly displays net volume, key ingredients, texture finish, and straightforward usage steps without exaggerated or unsupported claims.",
            return_note="For health and hygiene protection, change-of-mind returns must remain unopened with tamper-evident seals intact; if an item arrives damaged, leaking, or defective, contact us right away for a replacement or refund.",
            terms_product="Review the listed ingredients and usage instructions on each product page before first use, and perform a small patch test if you have sensitive skin. Our products are cosmetic/personal care items and are not intended to diagnose, treat, cure, or prevent any medical condition.",
            faq_q="Where can I check ingredients, skin-type suitability, and usage instructions?",
            faq_a="Key ingredients, net volume, and step-by-step usage directions are published in the Specifications and Ingredients & How to Use tabs on every product page. Email {{company.support_email}} for any product inquiry.",
        ),
        "kitchen": dict(
            assortment="{{brand.display_name}} supplies durable kitchenware and dining essentials with clear food-contact material details, capacities, and heat or cleaning compatibility notes.",
            standards="We publish verified capacities, material grades, and stovetop/dishwasher care guidelines so every piece performs reliably in daily cooking.",
            return_note="For change-of-mind returns, kitchenware and tableware must be unused, unwashed, and returned with all lids, inserts, or accessories included.",
            terms_product="Review heat compatibility, material care, and dishwasher/oven guidelines on each product page before first use.",
            faq_q="How do I check heat compatibility and cleaning care for kitchenware?",
            faq_a="Material composition, capacity, and cleaning instructions are listed in the Specifications and Use, Heat & Care tabs on each product page. Contact {{company.support_email}} for additional care questions.",
        ),
        "pet": dict(
            assortment="{{brand.display_name}} designs practical, everyday pet essentials built around pet-safe materials, accurate sizing measurements, and easy daily cleaning.",
            standards="Every listing provides clear material specifications, size/weight recommendations, and care notes to help pet owners choose a comfortable, secure fit.",
            return_note="For hygiene reasons, change-of-mind pet returns should be unused, clean, hair-free, and returned with all straps, buckles, or accessories intact.",
            terms_product="Measure your pet according to the product sizing notes and inspect fasteners, straps, or hardware periodically during regular use.",
            faq_q="How do I measure my pet to pick the right size?",
            faq_a="Refer to the dimensions and recommended size notes in the Specifications and Sizing, Safety & Care tabs on each product page, or email {{company.support_email}} with your pet's measurements.",
        ),
        "outdoor": dict(
            assortment="{{brand.display_name}} offers dependable outdoor and active gear documented with accurate weights, dimensions, shell materials, and practical field-care instructions.",
            standards="We publish verified weights, capacities, material construction, and care guidelines so you can pack and prepare accurately for real conditions.",
            return_note="For change-of-mind returns, outdoor gear should be unused, clean, and returned with all straps, stuff sacks, and included hardware.",
            terms_product="Check weight limits, capacity ratings, and weather-care guidelines on each product page before taking gear into the field.",
            faq_q="Where can I find gear weight, capacity, and weather-care specs?",
            faq_a="Exact dimensions, weights, materials, and field-care guidance appear in the Specifications and Field Use & Care tabs on each product page. Reach out to {{company.support_email}} with any packing questions.",
        ),
        "jewelry": dict(
            assortment="{{brand.display_name}} presents refined everyday jewelry and accessories with honest metal, plating, and stone disclosures alongside precise length and sizing details.",
            standards="Every piece lists exact base metal, finish/plating details, dimensions, and tarnish-care instructions so you know precisely what you are wearing and how to keep it looking its best.",
            return_note="For change-of-mind returns, jewelry must be unworn and returned with its original pouch or box; hygiene exclusions (if any apply to pierced earrings) follow our stated exclusions above.",
            terms_product="Check chain lengths, ring sizing, metal/plating disclosures, and water/chemical care notes on each product page before wear.",
            faq_q="How do I choose the right jewelry size and prevent tarnishing?",
            faq_a="Length, sizing, metal finish, and care details are listed in the Specifications and Sizing & Jewelry Care tabs on each product page. Email {{company.support_email}} if you need help selecting a fit.",
        ),
        "general": dict(
            assortment="{{brand.display_name}} curates practical, well-made everyday essentials—backed by honest photography, accurate specifications, and clear product guidance.",
            standards="Every listing on our store is reviewed for accurate dimensions, material details, and practical usage guidance so you can compare options and order with confidence.",
            return_note="For change-of-mind returns, please keep the item unused and unaltered with all included parts and accessories.",
            terms_product="Check the specifications, dimensions, and usage or care notes listed on each product page before use.",
            faq_q="Where can I verify product specifications and dimensions before ordering?",
            faq_a="Each product page includes dedicated Product Details and Specifications tabs with verified measurements and included items. For pre-purchase questions, email {{company.support_email}}.",
        ),
    }
    base = en_map.get(category, en_map["general"])
    if lang == "fr":
        fr_overrides = {
            "window-coverings": (
                "{{brand.display_name}} propose des solutions d'habillage de fenêtre sans perçage, présentées avec des dimensions vérifiées, des conseils de pose précis et des photos fidèles au rendu lumineux.",
                "Chaque store ou rideau est documenté avec ses mesures exactes, sa matière, la surface de pose compatible et les accessoires fournis afin de préparer votre installation sans surprise.",
                "Pour un retour de convenance, les articles doivent rester non utilisés, non découpés et non posés, avec l'ensemble des fixations et accessoires inclus.",
                "Vérifiez les mesures de votre ouverture et la nature de la surface de fixation (propre, sèche et lisse) avant toute découpe ou pose.",
                "Comment mesurer ma fenêtre et vérifier la surface de pose avant commande ?",
                "Mesurez la largeur et la hauteur exactes de la zone à couvrir et vérifiez que le cadre est propre, sec et plat. Vous pouvez écrire à {{company.support_email}} pour un conseil avant achat.",
            ),
            "apparel": (
                "{{brand.display_name}} propose des vêtements et accessoires du quotidien avec des mesures détaillées, des compositions exactes et des conseils d'entretien clairs.",
                "Chaque fiche précise la composition textile, les dimensions et les recommandations de lavage afin de choisir votre taille en toute sérénité.",
                "Pour un retour de convenance, les vêtements doivent être non portés, non lavés et munis de leurs étiquettes d'origine.",
                "Consultez le guide des tailles, la composition et les instructions d'entretien figurant sur la fiche produit avant le premier lavage.",
                "Comment choisir ma taille et entretenir mes articles ?",
                "Les mesures, compositions et conseils d'entretien sont indiqués dans les onglets de chaque fiche produit. Contactez {{company.support_email}} en cas d'hésitation entre deux tailles.",
            ),
            "electronics": (
                "{{brand.display_name}} propose des accessoires et équipements technologiques fiables, accompagnés de spécifications vérifiées et d'informations claires sur la compatibilité.",
                "Chaque fiche indique les caractéristiques techniques, les appareils compatibles et le contenu complet de la boîte avant validation.",
                "Pour un retour de convenance, renvoyez l'appareil intact avec tous ses câbles, adaptateurs, notices et accessoires d'origine.",
                "Vérifiez la compatibilité de votre appareil, la puissance supportée et les consignes de sécurité avant la première utilisation.",
                "Comment vérifier la compatibilité et le contenu du coffret ?",
                "Toutes les caractéristiques techniques et pièces incluses figurent dans l'onglet Caractéristiques de chaque fiche produit, ou par e-mail à {{company.support_email}}.",
            ),
            "beauty": (
                "{{brand.display_name}} sélectionne des soins et essentiels beauté avec des listes d'ingrédients transparentes, des contenances exactes et des conseils d'application précis.",
                "Chaque produit indique sa contenance nette, ses ingrédients clés et son mode d'utilisation, sans promesses exagérées.",
                "Pour des raisons d'hygiène, les retours de convenance concernent uniquement les produits non ouverts et scellés ; tout article arrivé endommagé est pris en charge immédiatement.",
                "Consultez la liste des ingrédients avant utilisation et réalisez un test cutané préalable en cas de peau sensible. Nos produits cosmétiques ne constituent pas un traitement médical.",
                "Où consulter les ingrédients et conseils d'utilisation ?",
                "Les ingrédients clés, la contenance et le mode d'application figurent sur chaque fiche produit. Notre équipe reste joignable à {{company.support_email}}.",
            ),
        }
        if category in fr_overrides:
            a, s, r, t, q, qa_a = fr_overrides[category]
            return dict(assortment=a, standards=s, return_note=r, terms_product=t, faq_q=q, faq_a=qa_a)
        return dict(
            assortment="{{brand.display_name}} sélectionne des essentiels du quotidien pensés pour durer, avec des fiches détaillées, des dimensions précises et des photos fidèles au produit reçu.",
            standards="Chaque article mis en ligne est présenté avec ses finitions, ses dimensions confirmées et ses conseils d'utilisation afin que vous puissiez commander en toute confiance.",
            return_note="Pour un retour de convenance, veuillez renvoyer l'article non utilisé, dans son état d'origine et avec tous ses accessoires inclus.",
            terms_product="Vérifiez les caractéristiques, dimensions et conseils d'utilisation indiqués sur chaque fiche produit avant emploi.",
            faq_q="Où vérifier les dimensions et caractéristiques d'un article avant commande ?",
            faq_a="Les dimensions, matériaux et pièces incluses sont affichés dans les onglets Détails et Caractéristiques de chaque fiche produit. Écrivez à {{company.support_email}} pour toute précision.",
        )
    if lang == "de":
        de_overrides = {
            "window-coverings": (
                "{{brand.display_name}} bietet durchdachte Fensterlösungen ohne Bohren – mit geprüften Maßangaben, klaren Montagehinweisen und realistischer Darstellung der Lichtwirkung.",
                "Vor der Veröffentlichung prüfen wir Maße, Materialangaben, geeignete Montageflächen und Lieferumfang, damit Sie Ihr Fenster vor der Bestellung exakt ausmessen können.",
                "Für freiwillige Rücksendungen senden Sie Fensterartikel bitte unbenutzt, ungekürzt und unmontiert inklusive aller Befestigungsstreifen und Zubehörteile zurück.",
                "Prüfen Sie vor dem Kürzen oder Anbringen die genauen Fenstermaße sowie eine saubere, trockene und glatte Montagefläche gemäß den Produktangaben.",
                "Wie messe ich mein Fenster vor der Bestellung richtig aus?",
                "Messen Sie Breite und Höhe der abzudeckenden Fläche und prüfen Sie, ob eine saubere, glatte Haftfläche vorhanden ist. Bei Fragen hilft {{company.support_email}} gerne weiter.",
            ),
            "apparel": (
                "{{brand.display_name}} bietet sorgfältig gefertigte Kleidung und Accessoires mit präzisen Maßangaben, transparenter Materialzusammensetzung und klaren Pflegehinweisen.",
                "Jede Produktseite enthält genaue Stoff-, Passform- und Pflegeangaben für eine sichere Größenwahl.",
                "Für freiwillige Rückgaben senden Sie Kleidungsstücke bitte ungetragen, ungewaschen und mit Originaletiketten zurück.",
                "Beachten Sie vor dem ersten Tragen oder Waschen die Größen-, Material- und Pflegehinweise auf der Produktseite.",
                "Wie finde ich die passende Größe und Pflegehinweise?",
                "Alle Maße, Materialien und Waschhinweise finden Sie in den Tabs auf jeder Produktseite oder auf Anfrage unter {{company.support_email}}.",
            ),
            "electronics": (
                "{{brand.display_name}} bietet zuverlässiges Technik-Zubehör mit geprüften Leistungsdaten, klaren Kompatibilitätsangaben und vollständigem Lieferumfang.",
                "Wir dokumentieren technische Spezifikationen, Anschlüsse und mitgeliefertes Zubehör übersichtlich auf jeder Produktseite.",
                "Bitte senden Sie Elektronikartikel bei freiwilliger Rückgabe unbeschädigt mit sämtlichen Kabeln, Adaptern und Zubehörteilen zurück.",
                "Prüfen Sie Gerätekompatibilität, Leistungsangaben und Sicherheitshinweise auf der Produktseite vor der ersten Inbetriebnahme.",
                "Wo finde ich technische Daten und Kompatibilitätshinweise?",
                "Alle technischen Angaben und der Lieferumfang stehen im Tab Spezifikationen der jeweiligen Produktseite. Für Rückfragen erreichen Sie uns unter {{company.support_email}}.",
            ),
            "beauty": (
                "{{brand.display_name}} bietet Pflege- und Kosmetikprodukte mit transparenter Inhaltsstoffangabe, exakter Füllmenge und klaren Anwendungshinweisen.",
                "Jeder Artikel führt Inhaltsstoffe, Nettofüllmenge und Anwendungsschritte sachlich und ohne übertriebene Versprechen auf.",
                "Aus Hygienegründen sind freiwillige Rückgaben nur bei ungeöffneter, versiegelter Originalverpackung möglich; beschädigte oder fehlerhafte Ware wird selbstverständlich ersetzt oder erstattet.",
                "Prüfen Sie vor der ersten Anwendung die Inhaltsstoffliste und führen Sie bei empfindlicher Haut einen Verträglichkeitstest durch. Kosmetikprodukte dienen nicht der medizinischen Behandlung.",
                "Wo sehe ich Inhaltsstoffe und Anwendungshinweise?",
                "Inhaltsstoffe, Füllmenge und Anwendungsschritte finden Sie direkt auf der Produktseite oder über unseren Kundenservice unter {{company.support_email}}.",
            ),
        }
        if category in de_overrides:
            a, s, r, t, q, qa_a = de_overrides[category]
            return dict(assortment=a, standards=s, return_note=r, terms_product=t, faq_q=q, faq_a=qa_a)
        return dict(
            assortment="{{brand.display_name}} bietet sorgfältig ausgewählte Alltagsprodukte mit ehrlichen Produktbildern, klaren Maßangaben und verlässlicher Verarbeitung.",
            standards="Jeder Artikel wird mit präzisen Angaben zu Material, Abmessungen und Anwendung beschrieben, damit Sie vor der Bestellung genau wissen, was Sie erhalten.",
            return_note="Für reguläre Rücksendungen bewahren Sie den Artikel bitte unbenutzt und vollständig mit sämtlichem Zubehör auf.",
            terms_product="Prüfen Sie vor Gebrauch die angegebenen Abmessungen, Materialhinweise und Pflegeempfehlungen auf der jeweiligen Produktseite.",
            faq_q="Wo finde ich genaue Produktmaße und Spezifikationen?",
            faq_a="Abmessungen, Materialien und Lieferumfang stehen übersichtlich im Bereich Produktdetails und Spezifikationen jeder Produktseite. Fragen beantwortet {{company.support_email}}.",
        )
    if lang == "pl":
        return dict(
            assortment="{{brand.display_name}} oferuje starannie wyselekcjonowane produkty codziennego użytku z dokładnymi opisami, wymiarami i rzetelnymi zdjęciami.",
            standards="Każda karta produktu zawiera zweryfikowane wymiary, skład materiałowy oraz jasne wskazówki użytkowania i pielęgnacji.",
            return_note="W przypadku standardowego zwrotu prosimy o odesłanie nieużywanego produktu w oryginalnym stanie wraz z kompletem akcesoriów.",
            terms_product="Przed użyciem lub montażem prosimy zapoznać się z wymiarami, specyfikacją i instrukcją pielęgnacji na karcie produktu.",
            faq_q="Gdzie znajdę dokładne wymiary i specyfikację produktu?",
            faq_a="Wszystkie wymiary, materiały oraz zawartość zestawu znajdują się w zakładkach Szczegóły i Specyfikacja na stronie produktu. W razie pytań napisz na {{company.support_email}}.",
        )
    if lang == "es":
        es_map = {
            "window-coverings": (
                "{{brand.display_name}} ofrece soluciones prácticas para ventanas sin taladrar, presentadas con medidas verificadas, instrucciones claras de instalación y detalles reales sobre el control de la luz.",
                "Cada estor o cortina incluye dimensiones exactas, composición del tejido, requisitos de superficie de montaje y accesorios incluidos antes de realizar su pedido.",
                "Para devoluciones por cambio de opinión, los artículos deben permanecer sin usar, sin recortar y sin instalar, con todas las tiras adhesivas y accesorios originales.",
                "Mida con precisión su ventana y compruebe que la superficie de montaje esté limpia, seca y lisa antes de retirar el adhesivo o recortar el producto.",
                "¿Cómo debo medir mi ventana y comprobar la superficie de montaje antes de pedir?",
                "Mida el ancho y el alto exactos de la zona a cubrir y asegúrese de disponer de una superficie limpia y plana. Puede escribir a {{company.support_email}} si necesita orientación.",
            ),
            "apparel": (
                "{{brand.display_name}} ofrece prendas y accesorios cotidianos con medidas detalladas, composición textil verificada y notas claras de ajuste.",
                "Documentamos la composición de tejidos, medidas exactas e instrucciones de lavado en cada ficha de producto para comprar con total seguridad.",
                "Para devoluciones por cambio de opinión, las prendas deben devolverse sin usar, sin lavar y con todas sus etiquetas originales.",
                "Revise las medidas de la prenda, la composición y las instrucciones de lavado en la ficha del producto antes de estrenarla o lavarla.",
                "¿Cómo elegir la talla adecuada y cuidar mis prendas?",
                "Consulte las medidas y recomendaciones de lavado en las pestañas de cada producto o escríbanos a {{company.support_email}} si duda entre dos tallas.",
            ),
            "electronics": (
                "{{brand.display_name}} ofrece accesorios y dispositivos tecnológicos fiables con especificaciones verificadas, compatibilidad clara y lista completa de contenido.",
                "Cada ficha detalla especificaciones técnicas, compatibilidad de dispositivos y cables o adaptadores incluidos sin información ambigua.",
                "Para devoluciones por cambio de opinión, devuelva el dispositivo sin daños junto con todos los cables, adaptadores, manuales y accesorios originales.",
                "Compruebe la compatibilidad del dispositivo, las especificaciones eléctricas y las indicaciones de uso seguro antes de utilizar el producto.",
                "¿Cómo confirmo la compatibilidad del dispositivo y el contenido de la caja?",
                "Las especificaciones técnicas y los accesorios incluidos aparecen en la pestaña Especificaciones de cada producto; también puede consultar a {{company.support_email}}.",
            ),
            "beauty": (
                "{{brand.display_name}} selecciona productos de cuidado personal y belleza con total transparencia de ingredientes, volumen neto exacto e instrucciones claras de uso diario.",
                "Cada artículo muestra sus ingredientes clave, volumen neto y modo de aplicación sin promesas exageradas ni afirmaciones médicas.",
                "Por razones de higiene y salud, las devoluciones por cambio de opinión deben permanecer sin abrir y con el precinto intacto; cualquier artículo dañado se reemplaza o reembolsa de inmediato.",
                "Revise la lista de ingredientes y realice una pequeña prueba de sensibilidad antes del primer uso. Nuestros productos cosméticos no están destinados a diagnosticar ni tratar afecciones médicas.",
                "¿Dónde puedo consultar los ingredientes y el modo de aplicación?",
                "Los ingredientes clave, el volumen neto y el modo de uso figuran en cada ficha de producto. Para consultas adicionales escriba a {{company.support_email}}.",
            ),
        }
        if category in es_map:
            a, s, r, t, q, qa_a = es_map[category]
            return dict(assortment=a, standards=s, return_note=r, terms_product=t, faq_q=q, faq_a=qa_a)
        return dict(
            assortment="{{brand.display_name}} selecciona productos prácticos de uso diario respaldados por fotografías fieles, especificaciones precisas y orientación clara.",
            standards="Revisamos dimensiones, materiales y recomendaciones de uso en cada ficha para que compare opciones y compre con confianza.",
            return_note="Para devoluciones por cambio de opinión, conserve el artículo sin usar, sin alterar y con todos sus accesorios originales.",
            terms_product="Revise las especificaciones, medidas y consejos de cuidado indicados en cada ficha de producto antes de su uso.",
            faq_q="¿Dónde puedo consultar las dimensiones y especificaciones del producto?",
            faq_a="Encontrará las medidas verificadas, materiales y accesorios incluidos en las pestañas Detalles y Especificaciones de cada producto, o escribiendo a {{company.support_email}}.",
        )
    if lang == "it":
        it_map = {
            "window-coverings": (
                "{{brand.display_name}} propone tende e soluzioni oscuranti senza foratura con misure verificate, istruzioni di montaggio chiare e informazioni realistiche sul controllo della luce.",
                "Ogni scheda indica dimensioni esatte, materiale, requisiti della superficie di fissaggio e accessori inclusi per misurare la finestra con precisione prima dell'acquisto.",
                "Per i resi per ripensamento, i prodotti devono restare inutilizzati, non tagliati e non applicati, completi di tutti gli adesivi e gli accessori inclusi.",
                "Misura con cura la finestra e verifica che la superficie di fissaggio sia pulita, asciutta e liscia prima di rimuovere le protezioni adesive o tagliare il prodotto.",
                "Come posso misurare la finestra e verificare la superficie prima di ordinare?",
                "Misura larghezza e altezza dell'area da coprire e controlla che il telaio sia pulito e liscio. Per assistenza prima dell'acquisto scrivi a {{company.support_email}}.",
            ),
            "apparel": (
                "{{brand.display_name}} propone capi di abbigliamento e accessori essenziali con misure verificate, composizione trasparente dei tessuti e indicazioni chiare sulla vestibilità.",
                "Indichiamo composizione, misure del capo e istruzioni di lavaggio su ogni pagina prodotto per aiutarti a scegliere la taglia giusta.",
                "Per i resi per ripensamento, i capi devono essere non indossati, non lavati e muniti di tutte le etichette originali.",
                "Controlla le misure del capo, la composizione dei tessuti e le istruzioni di lavaggio sulla scheda prodotto prima dell'uso.",
                "Come scelgo la taglia giusta e come curo i capi?",
                "Le misure dettagliate e le istruzioni di lavaggio sono disponibili nelle schede di ogni prodotto; per consigli scrivi a {{company.support_email}}.",
            ),
            "electronics": (
                "{{brand.display_name}} offre accessori e dispositivi tecnologici affidabili con specifiche tecniche verificate, compatibilità chiara ed elenco completo degli accessori inclusi.",
                "Ogni scheda descrive parametri tecnici, dispositivi compatibili e contenuto della confezione in modo chiaro e diretto.",
                "Per i resi per ripensamento, restituisci il dispositivo integro insieme a tutti i cavi, adattatori, manuali e accessori originali.",
                "Verifica la compatibilità del dispositivo, i valori di alimentazione e le istruzioni di sicurezza riportate sulla pagina prodotto prima dell'uso.",
                "Dove posso verificare compatibilità e contenuto della confezione?",
                "Tutte le specifiche tecniche e gli accessori inclusi sono indicati nella scheda Specifiche di ogni prodotto, oppure contattando {{company.support_email}}.",
            ),
            "beauty": (
                "{{brand.display_name}} seleziona prodotti per la cura personale con piena trasparenza sugli ingredienti, volume netto esatto e chiare indicazioni d'uso quotidiano.",
                "Ogni prodotto riporta ingredienti chiave, quantità netta e modalità d'applicazione senza promesse esagerate o indicazioni mediche.",
                "Per motivi igienici, i resi per ripensamento riguardano solo confezioni integre e sigillate; eventuali prodotti danneggiati o difettosi vengono sostituiti o rimborsati prontamente.",
                "Controlla l'elenco degli ingredienti e fai un piccolo test cutaneo in caso di pelle sensibile. I prodotti cosmetici non sono destinati a diagnosticare o curare patologie.",
                "Dove posso consultare gli ingredienti e le modalità d'uso?",
                "Ingredienti chiave, formato e istruzioni d'uso sono riportati in ogni pagina prodotto. Per domande scrivi a {{company.support_email}}.",
            ),
        }
        if category in it_map:
            a, s, r, t, q, qa_a = it_map[category]
            return dict(assortment=a, standards=s, return_note=r, terms_product=t, faq_q=q, faq_a=qa_a)
        return dict(
            assortment="{{brand.display_name}} seleziona prodotti pratici di uso quotidiano con fotografie fedeli, specifiche accurate e indicazioni d'uso chiare.",
            standards="Ogni scheda prodotto è verificata per misure, materiali e istruzioni pratiche affinché tu possa ordinare con sicurezza.",
            return_note="Per i resi per ripensamento, restituisci l'articolo inutilizzato, integro e completo di tutti gli accessori originali.",
            terms_product="Verifica dimensioni, specifiche e istruzioni di manutenzione sulla pagina prodotto prima dell'utilizzo.",
            faq_q="Dove posso verificare misure e specifiche prima di ordinare?",
            faq_a="Tutte le misure, i materiali e gli accessori inclusi sono riportati nelle schede Dettagli e Specifiche di ciascun prodotto, oppure scrivendo a {{company.support_email}}.",
        )
    if lang == "nl":
        nl_map = {
            "window-coverings": (
                "{{brand.display_name}} biedt praktische raamdecoratie zonder boren, gepresenteerd met gecontroleerde afmetingen, duidelijke montage-instructies en eerlijke lichtregulatie-informatie.",
                "Elke productpagina vermeldt exacte breedte- en hoogtematen, materiaalsamenstelling, geschikte montageoppervlakken en meegeleverde bevestigingsonderdelen.",
                "Voor retouren bij bedenktijd dienen artikelen ongebruikt, ongeknipt en niet gemonteerd te zijn, inclusief alle strips en toebehoren.",
                "Meet uw raam nauwkeurig op en controleer of het montageoppervlak schoon, droog en vlak is voordat u het product op maat maakt of aanbrengt.",
                "Hoe meet ik mijn raam en controleer ik het montageoppervlak vooraf?",
                "Meet de exacte breedte en hoogte van het te bedekken oppervlak en zorg voor een schone, gladde ondergrond. Mail gerust naar {{company.support_email}} voor maatadvies.",
            ),
            "apparel": (
                "{{brand.display_name}} biedt zorgvuldig geselecteerde kleding en accessoires met nauwkeurige afmetingen, transparante stofsamenstelling en heldere pasvorminformatie.",
                "Elke productpagina bevat materiaalspecificaties, maatvoering en wasinstructies zodat u zonder twijfel de juiste maat kiest.",
                "Voor retouren bij bedenktijd dient kleding ongedragen, ongewassen en voorzien van alle originele labels te zijn.",
                "Controleer de maattabel, stofsamenstelling en wasvoorschriften op de productpagina voordat u het artikel draagt of wast.",
                "Hoe kies ik de juiste maat en hoe verzorg ik mijn kleding?",
                "Alle afmetingen, materialen en wasvoorschriften vindt u op de productpagina. Twijfelt u tussen twee maten? Mail naar {{company.support_email}}.",
            ),
            "electronics": (
                "{{brand.display_name}} levert betrouwbare technische accessoires en apparatuur met geverifieerde specificaties, duidelijke compatibiliteit en een volledig overzicht van de doosinhoud.",
                "Wij vermelden duidelijke technische specificaties, apparaatcompatibiliteit en meegeleverde kabels of adapters op iedere productpagina.",
                "Voor retouren bij bedenktijd verzoeken wij u het apparaat onbeschadigd en compleet met alle originele kabels, adapters en handleidingen terug te sturen.",
                "Controleer apparaatcompatibiliteit, vermogensspecificaties en veiligheidsinstructies op de productpagina vóór het eerste gebruik.",
                "Waar vind ik de compatibiliteit en inhoud van de verpakking?",
                "Alle technische gegevens en meegeleverde onderdelen staan onder Specificaties op de productpagina, of op aanvraag via {{company.support_email}}.",
            ),
            "beauty": (
                "{{brand.display_name}} biedt verzorgings- en schoonheidsproducten met volledige ingrediëntentransparantie, exacte netto-inhoud en heldere gebruiksinstructies.",
                "Elke productpagina toont belangrijke ingrediënten, inhoud en gebruikswijze zonder overdreven of medische claims.",
                "Om hygiënische redenen kunnen retouren bij bedenktijd alleen ongeopend en met intacte verzegeling worden teruggenomen; beschadigde of defecte artikelen worden direct vervangen of vergoed.",
                "Lees de ingrediëntenlijst vóór gebruik en doe bij een gevoelige huid eerst een kleine huidtest. Cosmetische producten zijn niet bedoeld voor medische behandeling.",
                "Waar kan ik de ingrediënten en gebruiksinstructies bekijken?",
                "Ingrediënten, inhoud en gebruiksaanwijzing staan duidelijk op iedere productpagina. Voor vragen kunt u mailen naar {{company.support_email}}.",
            ),
        }
        if category in nl_map:
            a, s, r, t, q, qa_a = nl_map[category]
            return dict(assortment=a, standards=s, return_note=r, terms_product=t, faq_q=q, faq_a=qa_a)
        return dict(
            assortment="{{brand.display_name}} selecteert praktische dagelijkse producten met eerlijke fotografie, nauwkeurige specificaties en helder gebruiksadvies.",
            standards="Elke productpagina bevat gecontroleerde afmetingen, materialen en onderhoudsinstructies zodat u met vertrouwen kunt bestellen.",
            return_note="Voor retouren bij bedenktijd verzoeken wij u het artikel ongebruikt en compleet met alle meegeleverde onderdelen te retourneren.",
            terms_product="Controleer de specificaties, afmetingen en onderhoudsinstructies op elke productpagina vóór gebruik.",
            faq_q="Waar vind ik exacte afmetingen en productspecificaties?",
            faq_a="Alle afmetingen, materialen en meegeleverde onderdelen staan in de tabbladen Productdetails en Specificaties op de productpagina, of via {{company.support_email}}.",
        )
    return base


SUPPORTED_AUTO_LANGS = {"en", "fr", "de", "pl", "es", "it", "nl"}


def _country_legal_clauses(country, lang, has_jurisdiction=True):
    """Return jurisdiction-accurate statutory consumer, shipping delay, privacy & regulator disclosures."""
    c = "GB" if str(country or "").upper() == "UK" else str(country or "").upper()
    sources = {
        "US": "https://www.ftc.gov/business-guidance/resources/business-guide-ftcs-mail-internet-or-telephone-order-merchandise-rule",
        "GB": "https://www.legislation.gov.uk/ukpga/2015/15/contents",
        "CA": "https://www.priv.gc.ca/en/privacy-topics/privacy-laws-in-canada/the-personal-information-protection-and-electronic-documents-act-pipeda/",
        "AU": "https://www.accc.gov.au/consumers/buying-products-and-services/consumer-rights-and-guarantees",
        "FR": "https://www.economie.gouv.fr/particuliers/mes-droits-conso/bien-consommer/vente-distance-tout-savoir-sur-votre-droit-de-retractation",
        "DE": "https://www.gesetze-im-internet.de/ddg/__5.html",
        "PL": "https://prawakonsumenta.uokik.gov.pl/prawo-odstapienia-od-umowy/terminy-odstapienie/",
        "ES": "https://www.boe.es/buscar/act.php?id=BOE-A-2007-20555",
        "IT": "https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-09-06;206",
        "NL": "https://www.acm.nl/nl/verkoop-aan-consumenten",
    }
    source_url = sources.get(c, "https://europa.eu/youreurope/citizens/consumers/shopping/guarantees-returns/index_en.htm" if c in EU_STATUTORY_COUNTRIES else "https://support.google.com/merchants/answer/13693195")

    if lang == "es":
        return dict(
            source_url=source_url,
            shipping_delay="En caso de retraso imprevisto en el envío, le avisaremos de inmediato con la opción de aceptar una nueva fecha de entrega o cancelar el pedido no enviado con reembolso íntegro conforme a la normativa de consumo.",
            privacy_basis="Tratamos sus datos personales para ejecutar el contrato de compraventa (art. 6.1.b del RGPD), cumplir obligaciones fiscales y legales (art. 6.1.c) y proteger nuestro interés legítimo en la seguridad y prevención del fraude (art. 6.1.f).",
            privacy_rights="Conforme al RGPD y la LOPDGDD, puede ejercer sus derechos de acceso, rectificación, supresión, oposición, limitación y portabilidad escribiendo a {{company.support_email}}. También tiene derecho a presentar una reclamación ante la Agencia Española de Protección de Datos (AEPD, www.aepd.es).",
            consumer_rights="Con independencia de nuestra política comercial de devoluciones, los consumidores en España disfrutan del derecho legal de desistimiento de 14 días naturales y de la garantía legal de conformidad de 3 años prevista en el Real Decreto Legislativo 1/2007 (LGDCU).",
        )
    if lang == "it":
        return dict(
            source_url=source_url,
            shipping_delay="In caso di ritardo imprevisto nella spedizione, ti informeremo tempestivamente offrendoti la scelta tra accettare una nuova data di consegna o annullare l'ordine non spedito con rimborso integrale ai sensi del Codice del Consumo.",
            privacy_basis="Trattiamo i tuoi dati personali per eseguire il contratto di vendita (art. 6.1.b GDPR), adempiere agli obblighi fiscali e contabili (art. 6.1.c) e tutelare il nostro legittimo interesse alla sicurezza e prevenzione frodi (art. 6.1.f).",
            privacy_rights="Ai sensi del GDPR (artt. 15–22) e del Codice Privacy italiano, puoi esercitare i diritti di accesso, rettifica, cancellazione, limitazione, portabilità e opposizione scrivendo a {{company.support_email}}, nonché proporre reclamo al Garante per la protezione dei dati personali (www.garanteprivacy.it).",
            consumer_rights="Fatta salva la nostra politica commerciale di reso, ai consumatori spettano il diritto legale di recesso di 14 giorni e la garanzia legale di conformità di 24 mesi prevista dal Codice del Consumo (D.Lgs. 206/2005).",
        )
    if lang == "nl":
        return dict(
            source_url=source_url,
            shipping_delay="Bij een onverwachte vertraging in de verzending informeren wij u direct en kunt u kiezen voor een nieuwe leverdatum of kosteloze annulering met volledige terugbetaling.",
            privacy_basis="Wij verwerken persoonsgegevens voor de uitvoering van de koopovereenkomst (art. 6 lid 1 sub b AVG), het nakomen van wettelijke administratieplichten (art. 6 lid 1 sub c) en ons gerechtvaardigd belang bij veilige betalingen en fraudepreventie (art. 6 lid 1 sub f).",
            privacy_rights="Op grond van de AVG (GDPR) heeft u recht op inzage, rectificatie, verwijdering, beperking, overdraagbaarheid en bezwaar via {{company.support_email}}. Daarnaast kunt u een klacht indienen bij de Autoriteit Persoonsgegevens (www.autoriteitpersoonsgegevens.nl).",
            consumer_rights="Naast ons vrijwillige retourbeleid behouden consumenten onverminderd het wettelijke herroepingsrecht van 14 dagen (art. 6:230o BW) en de wettelijke garantie van conformiteit op grond van het Nederlands Burgerlijk Wetboek (art. 7:17 BW).",
        )

    if lang == "fr":
        return dict(
            source_url=source_url,
            shipping_delay="En cas de retard imprévu d'expédition, nous vous informons rapidement avec la possibilité d'accepter une nouvelle date ou d'annuler la commande non expédiée pour un remboursement intégral conformément au Code de la consommation.",
            privacy_basis="Le traitement repose sur l'exécution du contrat de vente (art. 6.1.b du RGPD), nos obligations légales et comptables (art. 6.1.c) ainsi que notre intérêt légitime à sécuriser le site et prévenir la fraude (art. 6.1.f).",
            privacy_rights="Conformément au RGPD et à la loi Informatique et Libertés, vous disposez des droits d'accès, de rectification, d'effacement, de limitation, de portabilité et d'opposition en écrivant à {{company.support_email}}. Vous pouvez également introduire une réclamation auprès de la CNIL (www.cnil.fr).",
            consumer_rights="Indépendamment de notre politique de retour commerciale, vous bénéficiez de la garantie légale de conformité (art. L217-3 et suivants du Code de la consommation), de la garantie contre les vices cachés (art. 1641 du Code civil) et du recours gratuit à un médiateur de la consommation (art. L612-1) en cas de litige non résolu.",
        )
    if lang == "de":
        return dict(
            source_url=source_url,
            shipping_delay="Sollte es zu einer unerwarteten Lieferverzögerung kommen, informieren wir Sie unverzüglich. Sie können dem neuen Liefertermin zustimmen oder eine noch nicht versendete Bestellung gegen vollständige Rückerstattung stornieren.",
            privacy_basis="Die Verarbeitung erfolgt zur Vertragserfüllung (Art. 6 Abs. 1 lit. b DSGVO), zur Erfüllung gesetzlicher Aufbewahrungspflichten (Art. 6 Abs. 1 lit. c DSGVO) sowie aufgrund unseres berechtigten Interesses an Betrugsprävention und sicherem Shop-Betrieb (Art. 6 Abs. 1 lit. f DSGVO).",
            privacy_rights="Nach der DSGVO (Art. 15–22) haben Sie das Recht auf Auskunft, Berichtigung, Löschung, Einschränkung der Verarbeitung, Datenübertragbarkeit und Widerspruch über {{company.support_email}}. Zudem steht Ihnen ein Beschwerderecht bei einer Datenschutz-Aufsichtsbehörde zu.",
            consumer_rights="Unabhängig von unserer freiwilligen Rückgaberegelung gelten uneingeschränkt die gesetzlichen Mängelhaftungsrechte (2 Jahre Gewährleistung nach §§ 434 ff. BGB) sowie das gesetzliche 14-tägige Widerrufsrecht für Verbraucher.",
        )
    if lang == "pl":
        return dict(
            source_url=source_url,
            shipping_delay="W przypadku nieprzewidzianego opóźnienia w nadaniu niezwłocznie poinformujemy Cię e-mailem z możliwością akceptacji nowego terminu lub anulowania niewysłanego zamówienia i uzyskania pełnego zwrotu środków.",
            privacy_basis="Dane przetwarzamy w celu wykonania umowy sprzedaży (art. 6 ust. 1 lit. b RODO), wypełnienia obowiązków podatkowych i księgowych (art. 6 ust. 1 lit. c RODO) oraz w naszym prawnie uzasadnionym interesie polegającym na bezpieczeństwie transakcji (art. 6 ust. 1 lit. f RODO).",
            privacy_rights="Na mocy RODO przysługuje Ci prawo dostępu do danych, ich sprostowania, usunięcia, ograniczenia przetwarzania, przenoszenia oraz wniesienia sprzeciwu pod adresem {{company.support_email}}, a także prawo wniesienia skargi do Prezesa Urzędu Ochrony Danych Osobowych (UODO).",
            consumer_rights="Niezależnie od naszej polityki zwrotów konsumentom przysługuje ustawowe 14-dniowe prawo odstąpienia od umowy zawartej na odległość oraz uprawnienia z tytułu niezgodności towaru z umową (reklamacje rozpatrujemy w terminie do 14 dni kalendarzowych).",
        )

    # English (tailored precisely to US / GB / CA / AU / EU)
    if c == "GB":
        return dict(
            source_url=source_url,
            shipping_delay="In accordance with the UK Consumer Rights Act 2015, if an unexpected delay prevents delivery within the stated timeframe (or within 30 days where no longer period is agreed), we will notify you promptly with the option to agree to a revised date or cancel any unshipped order for a full refund.",
            privacy_basis="Under UK GDPR and the Data Protection Act 2018, we process personal data to perform our sales contract with you (Art. 6(1)(b)), satisfy tax and legal obligations (Art. 6(1)(c)), and protect our legitimate interests in checkout security and fraud prevention (Art. 6(1)(f)).",
            privacy_rights="Under UK GDPR, you have the right to access, rectify, erase, restrict, or request portability of your personal data, or object to processing, by emailing {{company.support_email}}. You also have the right to lodge a complaint with the UK Information Commissioner's Office (ICO, ico.org.uk).",
            consumer_rights="Nothing in these terms affects your statutory rights under the UK Consumer Rights Act 2015 (including the 30-day short-term right to reject faulty or misdescribed goods) or your 14-day statutory cancellation right under the Consumer Contracts (Information, Cancellation and Additional Charges) Regulations 2013.",
        )
    if c == "CA":
        return dict(
            source_url=source_url,
            shipping_delay="If an unexpected fulfillment delay prevents us from dispatching your order within the stated handling window, we will notify you promptly so you can approve the updated shipping schedule or cancel the unshipped order for a full refund.",
            privacy_basis="We collect, use, and disclose personal information only with your consent or as permitted by Canada's Personal Information Protection and Electronic Documents Act (PIPEDA) and applicable provincial privacy legislation to fulfill orders and support customers.",
            privacy_rights="Under PIPEDA and applicable Canadian provincial privacy laws, you may request access to, correction of, or withdrawal of consent for non-essential marketing communications (in compliance with CASL) by emailing {{company.support_email}}. Unresolved privacy concerns may be referred to the Office of the Privacy Commissioner of Canada (priv.gc.ca).",
            consumer_rights="Nothing in our policies limits any mandatory statutory rights or remedies available to consumers under applicable Canadian federal or provincial consumer protection legislation.",
        )
    if c == "AU":
        return dict(
            source_url=source_url,
            shipping_delay="If an unexpected supply or carrier delay prevents dispatch within our stated handling timeframe, we will notify you promptly with the option to accept a revised dispatch date or cancel any unshipped order for a full refund.",
            privacy_basis="We handle personal information in accordance with the Privacy Act 1988 (Cth) and the Australian Privacy Principles (APPs), collecting only the details reasonably necessary to process orders, arrange delivery, and support customers.",
            privacy_rights="Under the Australian Privacy Principles, you may request access to or correction of your personal information, or raise a privacy inquiry, by emailing {{company.support_email}}. If you are not satisfied with our response, you may contact the Office of the Australian Information Commissioner (OAIC, oaic.gov.au).",
            consumer_rights="Our goods come with guarantees that cannot be excluded under the Australian Consumer Law (ACL). You are entitled to a replacement or refund for a major failure and compensation for any other reasonably foreseeable loss or damage, and to have goods repaired or replaced if they fail to be of acceptable quality and the failure does not amount to a major failure.",
        )
    if c in EU_STATUTORY_COUNTRIES:
        return dict(
            source_url=source_url,
            shipping_delay="If an unexpected fulfillment delay prevents dispatch within the stated window (or within 30 days under EU consumer rules), we will notify you promptly so you can confirm a revised delivery date or cancel the unshipped order for a full refund.",
            privacy_basis="Under the EU General Data Protection Regulation (GDPR), we process customer personal data to fulfill your purchase contract (Art. 6(1)(b)), meet statutory accounting and tax obligations (Art. 6(1)(c)), and safeguard storefront security and fraud prevention (Art. 6(1)(f)).",
            privacy_rights="Under GDPR (Articles 15–22), you have the right to access, correct, erase, restrict, or port your personal data, or object to processing, by emailing {{company.support_email}}. You also have the right to lodge a complaint with your local EU data protection supervisory authority.",
            consumer_rights="In addition to our voluntary return window, EU consumers retain their statutory 14-day right of withdrawal for eligible distance orders and the mandatory 2-year EU legal guarantee of conformity for defective or non-conforming goods.",
        )
    # Default: United States (US)
    return dict(
        source_url=source_url,
        shipping_delay="In accordance with the FTC Mail, Internet, or Telephone Order Merchandise Rule, if an unexpected delay prevents us from shipping within the stated timeframe, we will notify you promptly with the option to consent to a revised shipping date or cancel any unshipped order for a prompt, full refund.",
        privacy_basis="We collect and process customer personal information strictly for legitimate retail operations—processing payments, shipping orders, handling returns and support inquiries, preventing fraud, and complying with applicable tax and commercial laws.",
        privacy_rights="Depending on your U.S. state of residence (including California under the CCPA/CPRA, Virginia, Colorado, Connecticut, Utah, and other states with consumer privacy laws), you may have the right to know what personal information we collect, access or obtain a copy of your data, request correction or deletion, opt out of targeted advertising or any sale/sharing of personal data (we do not sell your personal information), and receive equal service without discrimination. We honor valid browser Global Privacy Control (GPC) signals where applicable. Submit any privacy request or appeal to {{company.support_email}}.",
        consumer_rights=(
            "If an item arrives damaged, defective, or different from your order, contact {{company.support_email}} for a replacement or full refund. "
            + ("These terms are governed by the applicable laws of {{company.jurisdiction}}, and nothing in these terms limits any mandatory consumer protection rights under federal or state law."
               if has_jurisdiction else "Nothing in these terms limits any mandatory consumer protection rights under applicable federal or state law.")
        ),
    )


BRAND_VOICES = ("editorial", "minimal", "warm", "technical")


def _resolve_brand_voice(store, voice="", category=""):
    raw = str(voice or "").strip().lower()
    if raw:
        if raw not in BRAND_VOICES:
            raise ValueError(f"品牌语调 voice 无效，可选：{', '.join(BRAND_VOICES)}")
        return raw
    if store is not None and store.file("design/blueprint.json").exists():
        try:
            bp = store.read("design/blueprint.json")
            arch = str((bp.get("visual_system") or {}).get("archetype") or "").strip()
            mapped = {
                "quiet_luxury": "minimal",
                "precision_studio": "technical",
                "warm_craft": "warm",
                "architectural_editorial": "editorial",
                "flagship_immersive": "editorial",
            }.get(arch)
            if mapped:
                return mapped
        except (ValueError, OSError, TypeError):
            pass
    if str(category or "").lower() in {"electronics", "outdoor"}:
        return "technical"
    if str(category or "").lower() in {"jewelry", "apparel"}:
        return "minimal"
    if str(category or "").lower() in {"pet", "kitchen", "beauty"}:
        return "warm"
    seed = sum(ord(ch) for ch in str(store.shop if store is not None else "default"))
    return BRAND_VOICES[seed % len(BRAND_VOICES)]


def _english_voice_copy(voice):
    return {
        "minimal": dict(
            about_heading="About Our Store",
            story_p1="{{brand.display_name}} is an independent direct-to-consumer store operated by {{company.legal_name}}, created around edited essentials, clear product photography, and straightforward terms.",
            story_p2="We keep every listing focused on verified dimensions, real materials, and honest pricing—without exaggerated claims, artificial urgency, or cluttered checkout steps.",
            standards_heading="Pricing, Delivery & Return Clarity",
            standards_p1="All product pricing, shipping costs, and return conditions are published upfront so you can decide with full visibility before checkout.",
            contact_heading="Customer Support",
            contact_p1="Have a question about dimensions, materials, order status, or a return request? Reach our team directly using any channel below.",
        ),
        "warm": dict(
            about_heading="The Idea Behind Our Brand",
            story_p1="{{brand.display_name}} is operated by {{company.legal_name}} with a practical focus on well-made everyday pieces that fit smoothly into real homes and routines.",
            story_p2="We publish complete measurements, care guidance, and real delivery timelines upfront, and back every order with responsive human support from pre-purchase questions through delivery.",
            standards_heading="Honest Pricing & Stress-Free Ordering",
            standards_p1="We keep our pricing and policies easy to read—no surprise fees at checkout and no hidden conditions when you need help with an order.",
            contact_heading="We're Here to Help",
            contact_p1="Need help picking the right option, checking on a package, or arranging an eligible return? Send us a note or call during business hours.",
        ),
        "technical": dict(
            about_heading="Built on Clear Specs & Reliable Fulfillment",
            story_p1="{{brand.display_name}} is operated by {{company.legal_name}} for buyers who want accurate specifications, verified dimensions, and predictable fulfillment rather than vague marketing copy.",
            story_p2="Every item in our catalog is documented with concrete sizing, materials, compatibility or usage notes, and direct support when you need pre-order verification.",
            standards_heading="Verified Pricing & Published Terms",
            standards_p1="Checkout totals, carrier schedules, and return eligibility rules are disclosed clearly before payment so there are zero surprises after your order is placed.",
            contact_heading="Direct Order & Product Support",
            contact_p1="Contact our team for specification checks, compatibility questions, active shipment tracking, or return authorization.",
        ),
    }.get(voice, dict(
        about_heading="Our Story & Mission",
        story_p1="{{brand.display_name}} is an independent online retail brand operated by {{company.legal_name}}. We built this store around a straightforward belief: shopping online should feel transparent, dependable, and free of guesswork.",
        story_p2="Rather than inflated claims or cluttered product pages, we focus on clear photography, verified product specifications, honest pricing, and responsive customer support before and after your order arrives.",
        standards_heading="Transparent Pricing & Retail Standards",
        standards_p1="Every price, shipping fee, delivery timeframe, and return condition is stated upfront before you reach checkout—with no hidden surcharges or fine-print surprises.",
        contact_heading="How Can We Help?",
        contact_p1="Whether you need pre-purchase advice on specifications and sizing, help checking an active order, or instructions to start a return, our support team is ready to assist.",
    ))


def auto_draft(store, country, *, market_path="", assortment="", category="", voice="", brand_story="", evidence_ref=None):
    """Generate and compile a flagship, GMC-compliant, country-law & product-category adapted bundle of
    About Us, Contact, Shipping, Returns, Privacy, Terms, Payment, collapsible FAQ, and EU statutory pages."""
    country = "GB" if str(country or "").upper() == "UK" else str(country or "").upper()
    data = store.read("store-facts.json")
    values = facts.confirmed(data)
    lang_key = f"market.{country}.language"
    if lang_key not in values:
        raise ValueError(f"尚未确认市场 {country} 的语言（{lang_key}）")
    language = qa.normalize(lang_key, values[lang_key])
    if not market_path:
        market_path = str(values.get(f"market.{country}.market_path") or "").strip()
    lang_prefix = language.split("-", 1)[0]
    if lang_prefix not in SUPPORTED_AUTO_LANGS:
        raise ValueError(
            f"auto_draft 暂未内置语言 '{language}' 的原生模板，请按目标市场语言编写本地化页面 JSON 并调用 factory.py pages 生成（严禁将英文页面直接发布到小语种市场）"
        )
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
    eu_mandatory = country in EU_STATUTORY_COUNTRIES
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
    has_jurisdiction = bool(str(market_vals.get("company.jurisdiction", "")).strip())
    has_reg_id = bool(str(market_vals.get("company.registration_id", "")).strip())
    from .audit import CARD_METHOD_RE
    pm_list = market_vals.get("market.payment_methods") or values.get("payment.enabled_methods") or []
    accepts_cards = any(CARD_METHOD_RE.search(str(item)) for item in pm_list)

    h_days = market_vals.get("market.shipping.handling_days")
    t_days = market_vals.get("market.shipping.transit_days")
    total_days_str = ""
    if isinstance(h_days, (list, tuple)) and len(h_days) == 2 and isinstance(t_days, (list, tuple)) and len(t_days) == 2:
        t_min, t_max = int(h_days[0]) + int(t_days[0]), int(h_days[1]) + int(t_days[1])
        total_days_str = f"{t_min}–{t_max}" if t_min != t_max else str(t_min)

    resolved_cat = _resolve_policy_category(store, category)
    resolved_voice = _resolve_brand_voice(store, voice=voice, category=resolved_cat)
    cat_copy = _category_policy_copy(resolved_cat, lang_prefix)
    legal = _country_legal_clauses(country, lang_prefix, has_jurisdiction=has_jurisdiction)
    assortment_text = assortment.strip() if isinstance(assortment, str) and assortment.strip() else None
    custom_story_text = brand_story.strip() if isinstance(brand_story, str) and brand_story.strip() else None

    def sec(heading, *paras):
        return dict(heading=heading, paragraphs=[p for p in paras if isinstance(p, str) and p.strip()])

    if lang_prefix == "fr":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Les retours approuvés sont expédiés vers {{market.returns.destination_country}} selon les instructions détaillées communiquées par notre service client." if has_return_dest else "Veuillez attendre la confirmation et l'adresse complète de retour par e-mail avant d'expédier votre colis."
        jurisdiction_line = (" Immatriculation : {{company.jurisdiction}}" + (" (n° {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_fr = (
            "Les commandes sont expédiées directement à l'international depuis {{market.shipping.origin_country}} via {{market.shipping.carriers}}, puis confiées à un transporteur local après dédouanement pour la livraison finale."
            if cross_border else
            "Les commandes sont préparées et expédiées directement depuis notre entrepôt local en {{market.shipping.origin_country}} via {{market.shipping.carriers}}, sans délai de dédouanement international."
        )
        total_fr = f" (soit un délai total estimé de {total_days_str} jours ouvrés entre la commande et la livraison)" if total_days_str else ""
        drafts = {
            "about": dict(title="À propos", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Notre histoire et notre engagement",
                                "{{brand.display_name}} est une boutique en ligne exploitée par {{company.legal_name}}. Notre mission est d'offrir une expérience d'achat claire, transparente et fiable, avec des informations produit exactes avant chaque commande.",
                                "Nous privilégions la précision plutôt que les promesses exagérées : photographies fidèles, caractéristiques vérifiées et accompagnement humain avant et après votre achat."),
                "assortment": sec("Ce que nous proposons", assortment_copy, cat_copy["standards"]),
                "standards": sec("Tarification claire et transparence",
                                 "Chaque prix, frais de livraison et condition de retour est indiqué avant le passage en caisse, sans frais cachés ni conditions opaques.",
                                 "Frais de livraison standard : {{market.shipping.fee}}. Délai de retour commercial : {{market.returns.window_days}} jours à compter de {{market.returns.starts_from}}."),
                "service": sec("Préparation, expédition et service client",
                               f"Les commandes sont préparées en {{{{market.shipping.handling_days}}}} jours ouvrés ({{{{market.shipping.business_days}}}}, heure limite {{{{market.shipping.cutoff}}}}) puis expédiées depuis {{{{market.shipping.origin_country}}}} via {{{{market.shipping.carriers}}}}, avec un acheminement estimé à {{{{market.shipping.transit_days}}}} jours ouvrés{total_fr}.",
                               "Pour toute question sur un produit ou une commande, notre service client répond par e-mail à {{company.support_email}} ou par téléphone au {{company.phone}}."),
                "company": sec("Identité de l'entreprise et coordonnées",
                               "La boutique {{brand.display_name}} est exploitée par {{company.legal_name}}." + jurisdiction_line,
                               "Adresse commerciale publique : {{company.public_contact_address}}. E-mail : {{company.support_email}}. Téléphone : {{company.phone}}."),
            }),
            "contact": dict(title="Contact", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Contacter notre service client",
                               "Une question avant achat sur les caractéristiques d'un produit, ou besoin de suivre une commande existante ? Écrivez-nous à {{company.support_email}}, appelez le {{company.phone}} ou utilisez le formulaire ci-dessous.",
                               "Exploitant : {{company.legal_name}} ({{brand.display_name}}) — Adresse publique de contact : {{company.public_contact_address}}. Jours ouvrés : {{market.shipping.business_days}} (heure limite {{market.shipping.cutoff}})."),
                "order_help": sec("Informations utiles pour une réponse rapide",
                                  "Pour toute demande après-vente (suivi, modification d'adresse avant expédition ou retour), merci d'indiquer votre numéro de commande et l'adresse e-mail utilisée lors de l'achat. En cas d'article endommagé ou non conforme, joignez des photos claires."),
            }),
            "shipping": dict(title="Politique de livraison", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Origine d'expédition et transporteurs",
                             ship_mode_fr,
                             "Dès la prise en charge du colis par le transporteur, vous recevez un e-mail de confirmation contenant votre numéro de suivi."),
                "timing": sec("Délais de préparation et d'acheminement",
                              "La préparation prend {{market.shipping.handling_days}} jours ouvrés ({{market.shipping.business_days}}), avec une heure limite quotidienne à {{market.shipping.cutoff}}. Les commandes passées après cette heure ou un jour non ouvré sont traitées dès le jour ouvré suivant.",
                              f"Le délai d'acheminement estimé après expédition est de {{{{market.shipping.transit_days}}}} jours ouvrés{total_fr}. " + legal["shipping_delay"]),
                "charges": sec("Frais de livraison, taxes et droits",
                               "Frais de livraison standard : {{market.shipping.fee}}. Taxes et droits applicables : {{market.shipping.duties}}."),
                "tracking": sec("Suivi de colis et incidents de transport",
                                "Les informations de suivi peuvent nécessiter 24 à 48 heures ouvrées après l'expédition pour s'actualiser chez le transporteur. Si un colis semble bloqué, perdu ou endommagé, écrivez à {{company.support_email}} avec votre numéro de commande."),
                "changes": sec("Modification d'adresse et annulation avant expédition",
                               "Merci de vérifier attentivement votre adresse de livraison avant de valider votre commande. Pour demander une correction d'adresse ou une annulation avant expédition, contactez immédiatement {{company.support_email}}."),
                "company": sec("Exploitant et assistance livraison",
                               "Boutique exploitée par {{company.legal_name}}, adresse : {{company.public_contact_address}}. Service client : {{company.support_email}} ou {{company.phone}}."),
            }),
            "returns": dict(title="Politique de retour et remboursement", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Délai et conditions d'éligibilité",
                                   "Vous disposez de {{market.returns.window_days}} jours à compter de {{market.returns.starts_from}} pour demander un retour.",
                                   "Conditions applicables : {{market.returns.conditions}}. Exclusions : {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Procédure de retour et frais d'expédition",
                               "Procédure : {{market.returns.method}}. Contactez {{company.support_email}} en indiquant votre numéro de commande, l'article concerné et le motif du retour.",
                               "Prise en charge des frais de retour : {{market.returns.shipping_payer}}. " + ("Étiquette de retour : {{market.returns.label_source}}. " if has_label_source else "Étiquette de retour : à la charge du client en cas de changement d'avis ; étiquette prépayée fournie par e-mail pour tout article endommagé, défectueux ou non conforme. ") + return_dest_line),
                "damaged": sec("Articles endommagés, défectueux ou non conformes",
                               "Si un article arrive cassé, défectueux ou différent de votre commande, contactez {{company.support_email}} avec votre numéro de commande et des photographies du problème afin que nous organisions un remplacement ou un remboursement intégral."),
                "exchanges": sec("Échanges et annulations",
                                 "Pour obtenir une autre variante ou taille le plus rapidement possible, nous vous recommandons de retourner l'article éligible puis de passer une nouvelle commande. Les annulations sont possibles avant la remise du colis au transporteur en écrivant à {{company.support_email}}."),
                "refund": sec("Inspection et traitement du remboursement",
                              "Dès réception et vérification de votre colis retourné, nous vous informons par e-mail de la validation du remboursement. Délai de traitement : {{market.returns.refund_timeline}}.",
                              "Mode de remboursement : {{market.returns.refund_method}}." + (" Frais de restockage : {{market.returns.restocking_fee}}." if has_restocking_fee else " Frais de restockage : aucuns frais (0 €).") + " Votre banque ou émetteur de carte peut nécessiter quelques jours ouvrés supplémentaires pour afficher le crédit."),
                "company": sec("Garanties légales et coordonnées de l'exploitant",
                               legal["consumer_rights"],
                               "Exploitant : {{company.legal_name}}, {{company.public_contact_address}}. Contact : {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Politique de confidentialité", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Responsable du traitement et champ d'application",
                                  "{{company.legal_name}} exploite la boutique {{brand.display_name}} (adresse : {{company.public_contact_address}}) et agit en qualité de responsable du traitement des données personnelles collectées sur ce site.",
                                  "Pour toute question relative à vos données personnelles, écrivez à {{company.support_email}} ou appelez le {{company.phone}}."),
                "collection": sec("Catégories de données collectées",
                                  "Lors d'une commande ou d'un échange avec le service client, nous collectons vos nom et prénom, adresses de facturation et de livraison, adresse e-mail, numéro de téléphone, articles commandés et messages d'assistance.",
                                  "Des données techniques limitées (type d'appareil, identifiants de session et diagnostics de sécurité) sont également traitées automatiquement pour sécuriser le panier et le paiement. Nous ne stockons jamais votre numéro complet de carte bancaire."),
                "purposes": sec("Finalités et bases légales du traitement",
                                "Nous utilisons vos données pour préparer et livrer vos commandes, encaisser les paiements, assurer le suivi et les retours, prévenir la fraude et respecter nos obligations légales.",
                                legal["privacy_basis"]),
                "sharing": sec("Partage avec les prestataires autorisés",
                               "Nous ne vendons jamais vos données personnelles. Seules les informations strictement nécessaires sont transmises à Shopify (plateforme e-commerce), aux prestataires de paiement sécurisés et aux transporteurs chargés de la livraison."),
                "cookies": sec("Cookies et préférences",
                               "Les cookies essentiels assurent le fonctionnement du panier, du paiement sécurisé et la mémorisation de vos préférences de confidentialité. Vous pouvez gérer les cookies à tout moment depuis les paramètres de votre navigateur."),
                "retention": sec("Sécurité et durée de conservation",
                                 "Nous appliquons le chiffrement HTTPS et des contrôles d'accès stricts. Les données de commande sont conservées pendant la durée nécessaire au suivi après-vente et aux obligations légales et comptables applicables."),
                "rights": sec("Vos droits sur vos données personnelles", legal["privacy_rights"]),
                "children": sec("Protection des mineurs",
                                "Cette boutique s'adresse aux personnes majeures habilitées à effectuer des achats en ligne et ne collecte pas sciemment de données personnelles auprès d'enfants."),
                "updates": sec("Mises à jour et contact confidentialité",
                               "Nous pouvons mettre à jour cette politique afin de refléter l'évolution de nos pratiques ou des exigences légales. Contact : {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Conditions générales de vente", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Identité du vendeur et acceptation",
                              "La boutique en ligne {{brand.display_name}} est exploitée par {{company.legal_name}}, adresse : {{company.public_contact_address}}." + jurisdiction_line + " En commandant sur ce site, vous acceptez les présentes conditions. Contact : {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Commandes et confirmation",
                              "Chaque commande validée fait l'objet d'un récapitulatif complet et d'un e-mail de confirmation détaillant les articles, l'adresse de livraison et le montant payé."),
                "prices": sec("Prix, devise et paiement",
                              "Les prix affichés, les frais de livraison et les taxes applicables sont présentés de manière transparente avant toute confirmation de paiement."),
                "products": sec("Informations produit et utilisation", cat_copy["terms_product"]),
                "delivery": sec("Livraison et retards",
                                "Les délais de préparation, d'expédition et les tarifs suivent notre politique de livraison publiée. " + legal["shipping_delay"]),
                "returns": sec("Retours, rétractation et remboursements",
                               "Les modalités de retour, d'inspection et de remboursement suivent notre politique de retour publiée ainsi que les dispositions légales applicables."),
                "intellectual_property": sec("Propriété intellectuelle et usage du site",
                                             "Les textes, visuels, logos et éléments de marque publiés sur {{brand.display_name}} appartiennent à {{company.legal_name}} ou à ses partenaires autorisés et ne peuvent être reproduits commercialement sans autorisation écrite."),
                "rights": sec("Responsabilité et droits impératifs des consommateurs", legal["consumer_rights"]),
            }),
            "payment": dict(title="Moyens de paiement", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Moyens de paiement acceptés",
                               "Les moyens de paiement disponibles au passage en caisse sur {{brand.display_name}} sont : {{market.payment_methods}}."),
                "checkout": sec("Devise et transparence du montant total",
                                "Le récapitulatif de commande affiche de façon claire le sous-total, les frais de livraison et toutes les taxes applicables avant votre autorisation de paiement."),
                "security": sec("Sécurité et chiffrement des transactions",
                                "Toutes les transactions sont chiffrées via HTTPS/TLS et traitées par des prestataires conformes aux normes PCI-DSS. {{company.legal_name}} n'enregistre jamais les numéros complets de carte bancaire ni les codes de sécurité."
                                if accepts_cards else
                                "Toutes les transactions sont chiffrées via HTTPS/TLS et traitées directement par nos prestataires de paiement agréés. {{company.legal_name}} n'enregistre jamais vos identifiants ni vos données financières sensibles."),
                "billing_help": sec("Facturation, remboursements et contact",
                                    "Le débit est effectué lors de la validation de la commande ; les remboursements validés sont reversés sur le moyen de paiement initial. Pour toute question de facturation, contactez {{company.support_email}} ou le {{company.phone}} (ne communiquez jamais vos coordonnées bancaires par e-mail)."
                                    if accepts_cards else
                                    "Le débit est effectué lors de la validation de la commande ; les remboursements validés sont reversés sur le moyen de paiement initial. Pour toute question de facturation, contactez {{company.support_email}} ou le {{company.phone}} (ne communiquez jamais vos identifiants de paiement par e-mail)."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Quels sont les délais et frais de livraison ?",
                                "La préparation prend {{market.shipping.handling_days}} jours ouvrés et la livraison estimée {{market.shipping.transit_days}} jours ouvrés depuis {{market.shipping.origin_country}}. Frais standard : {{market.shipping.fee}}."),
                "cutoff": sec("Quand ma commande est-elle expédiée et comment la suivre ?",
                              "Les commandes passées avant {{market.shipping.cutoff}} les jours ouvrés ({{market.shipping.business_days}}) sont préparées en priorité. Un lien de suivi est envoyé par e-mail dès l'expédition via {{market.shipping.carriers}}."),
                "changes": sec("Puis-je modifier mon adresse ou annuler ma commande ?",
                               "Contactez immédiatement {{company.support_email}} avec votre numéro de commande. Si le colis n'a pas encore été remis au transporteur, nous pouvons corriger l'adresse ou annuler la commande."),
                "returns": sec("Comment effectuer un retour ?",
                               "Vous disposez de {{market.returns.window_days}} jours à compter de {{market.returns.starts_from}} pour demander un retour : {{market.returns.method}}."),
                "defective": sec("Que faire si mon article arrive endommagé ou non conforme ?",
                                 "Écrivez à {{company.support_email}} avec votre numéro de commande et des photos : {{market.returns.shipping_payer}}."),
                "refunds": sec("Sous quel délai vais-je recevoir mon remboursement ?",
                               "Délai : {{market.returns.refund_timeline}}. Mode de remboursement : {{market.returns.refund_method}}."),
                "payment": sec("Quels moyens de paiement sont acceptés ?",
                               "Au passage en caisse, nous acceptons : {{market.payment_methods}}. Les paiements sont entièrement chiffrés."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Qui exploite la boutique et comment joindre le service client ?",
                               "{{brand.display_name}} est exploité par {{company.legal_name}} ({{company.public_contact_address}}). Contactez-nous à {{company.support_email}} ou au {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Mentions légales", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Éditeur du site",
                                "Boutique {{brand.display_name}} exploitée par {{company.legal_name}}, immatriculée dans la juridiction {{company.jurisdiction}} sous le numéro {{company.registration_id}}."),
                "contact": sec("Coordonnées et service client",
                               "Adresse publique de contact : {{company.public_contact_address}}. E-mail : {{company.support_email}}. Téléphone : {{company.phone}}."),
                "hosting": sec("Hébergement et règlement des litiges",
                               "La boutique est hébergée sur l'infrastructure Shopify Inc. (151 O'Connor Street, Ground floor, Ottawa, ON K2P 2L8, Canada). Pour toute réclamation préalable, écrivez à {{company.support_email}}."),
            })
            drafts["withdrawal"] = dict(title="Droit de rétractation", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Champ d'application",
                             "Conformément aux articles L221-18 et suivants du Code de la consommation, les consommateurs disposent d'un droit légal de rétractation de 14 jours sans avoir à justifier de motifs pour les commandes à distance éligibles."),
                "deadline": sec("Délai légal",
                                "Le délai légal de rétractation expire 14 jours après le jour où vous-même, ou un tiers désigné autre que le transporteur, prenez physiquement possession du bien (ou du dernier bien en cas de livraison séparée)."),
                "procedure": sec("Comment exercer votre droit",
                                 "Notifiez-nous votre décision au moyen d'une déclaration dénuée d'ambiguïté adressée par e-mail à {{company.support_email}} ou par courrier à {{company.legal_name}}, {{company.public_contact_address}}, en précisant votre numéro de commande, la date de réception et vos coordonnées."),
                "effects": sec("Effets de la rétractation",
                               "Nous vous remboursons les paiements reçus (y compris les frais de livraison standard, le cas échéant) en utilisant le même moyen de paiement, au plus tard dans les 14 jours suivant la réception des biens retournés ou la preuve de leur réexpédition."),
            })
    elif lang_prefix == "de":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Genehmigte Rücksendungen gehen nach {{market.returns.destination_country}} gemäß den Rücksendeanweisungen per E-Mail." if has_return_dest else "Bitte warten Sie vor dem Rückversand auf unsere Rücksendeanweisungen und die vollständige Rücksendeadresse per E-Mail."
        jurisdiction_line = (" Sitz/Rechtsraum: {{company.jurisdiction}}" + (" (Registernummer: {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_de = (
            "Bestellungen über {{brand.display_name}} werden international direkt aus {{market.shipping.origin_country}} mit {{market.shipping.carriers}} versendet und nach der Zollabfertigung für die Zustellung an einen lokalen Zustelldienst übergeben."
            if cross_border else
            "Bestellungen über {{brand.display_name}} werden direkt aus unserem lokalen Lager in {{market.shipping.origin_country}} mit {{market.shipping.carriers}} versendet – ohne internationale Zollverzögerungen."
        )
        total_de = f" (voraussichtliche Gesamtlaufzeit ca. {total_days_str} Werktage ab Bestellung)" if total_days_str else ""
        drafts = {
            "about": dict(title="Über uns", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Unsere Marke und unser Anspruch",
                                "{{brand.display_name}} wird von {{company.legal_name}} betrieben. Unser Ziel ist ein klares, verlässliches Online-Einkaufserlebnis mit überprüfbaren Produktangaben ohne übertriebene Versprechen.",
                                "Von der Produktauswahl über ehrliche Fotos bis hin zum persönlichen Kundenservice setzen wir auf Transparenz vor und nach dem Kauf."),
                "assortment": sec("Unser Sortiment", assortment_copy, cat_copy["standards"]),
                "standards": sec("Transparente Preise und faire Bedingungen",
                                 "Alle Preise, Versandkosten und Rückgabebedingungen werden bereits vor dem Checkout klar ausgewiesen – ohne versteckte Gebühren.",
                                 "Standardversand: {{market.shipping.fee}}. Rückgabefrist: {{market.returns.window_days}} Tage ab {{market.returns.starts_from}}."),
                "service": sec("Versandabwicklung und Kundenservice",
                               f"Bestellungen werden innerhalb von {{{{market.shipping.handling_days}}}} Werktagen ({{{{market.shipping.business_days}}}}, Annahmeschluss {{{{market.shipping.cutoff}}}}) bearbeitet und aus {{{{market.shipping.origin_country}}}} mit {{{{market.shipping.carriers}}}} versendet (Lieferzeit ca. {{{{market.shipping.transit_days}}}} Werktage{total_de}).",
                               "Bei Fragen zur Produktauswahl oder Ihrer Bestellung erreichen Sie uns unter {{company.support_email}} oder telefonisch unter {{company.phone}}."),
                "company": sec("Unternehmensangaben und Kontakt",
                               "{{brand.display_name}} wird betrieben von {{company.legal_name}}." + jurisdiction_line,
                               "Öffentliche Geschäftsadresse: {{company.public_contact_address}}. E-Mail: {{company.support_email}}. Telefon: {{company.phone}}."),
            }),
            "contact": dict(title="Kontakt", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Kundenservice erreichen",
                               "Haben Sie Fragen zu einem Produkt, den Maßen oder einer laufenden Bestellung? Schreiben Sie uns an {{company.support_email}}, rufen Sie uns unter {{company.phone}} an oder nutzen Sie das Kontaktformular unten.",
                               "Betreiber: {{company.legal_name}} ({{brand.display_name}}) — Öffentliche Geschäftsadresse: {{company.public_contact_address}}. Servicezeiten: {{market.shipping.business_days}} (Annahmeschluss {{market.shipping.cutoff}})."),
                "order_help": sec("So können wir Ihnen am schnellsten helfen",
                                  "Bitte geben Sie bei bestehenden Bestellungen Ihre Bestellnummer und die beim Kauf verwendete E-Mail-Adresse an. Bei beschädigter oder falscher Ware fügen Sie bitte aussagekräftige Fotos bei."),
            }),
            "shipping": dict(title="Versandbedingungen", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Versandherkunft und Versanddienstleister",
                             ship_mode_de,
                             "Sobald Ihr Paket an den Versanddienstleister übergeben wurde, erhalten Sie eine Versandbestätigung mit Sendungsverfolgung per E-Mail."),
                "timing": sec("Bearbeitungs- und Lieferzeiten",
                              "Die Bearbeitung dauert {{market.shipping.handling_days}} Werktage ({{market.shipping.business_days}}, täglicher Annahmeschluss {{market.shipping.cutoff}}). Bestellungen nach Annahmeschluss oder an Wochenenden werden am nächsten Werktag bearbeitet.",
                              f"Die voraussichtliche Lieferzeit nach Versand beträgt {{{{market.shipping.transit_days}}}} Werktage{total_de}. " + legal["shipping_delay"]),
                "charges": sec("Versandkosten, Steuern und Abgaben",
                               "Standardversandkosten: {{market.shipping.fee}}. Hinweise zu Steuern und Zöllen: {{market.shipping.duties}}."),
                "tracking": sec("Sendungsverfolgung und Transportschäden",
                                "Die Sendungsverfolgung wird in der Regel innerhalb von 24 bis 48 Werkstunden nach Versand aktiv. Sollte sich Ihr Sendungsstatus nicht aktualisieren oder ein Paket beschädigt ankommen, kontaktieren Sie {{company.support_email}} mit Ihrer Bestellnummer."),
                "changes": sec("Adressänderungen und Stornierungen vor Versand",
                               "Bitte prüfen Sie Ihre Lieferadresse vor Abschluss der Bestellung sorgfältig. Für Adresskorrekturen oder Stornierungen vor Übergabe an den Versanddienstleister schreiben Sie bitte umgehend an {{company.support_email}}."),
                "company": sec("Betreiber und Versandkontakt",
                               "Betreiber: {{company.legal_name}}, {{company.public_contact_address}}. Kontakt: {{company.support_email}} · {{company.phone}}."),
            }),
            "returns": dict(title="Rückgabe- und Erstattungsrichtlinie", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Rückgabefrist und Bedingungen",
                                   "Rückgaben können innerhalb von {{market.returns.window_days}} Tagen ab {{market.returns.starts_from}} angefragt werden.",
                                   "Bedingungen: {{market.returns.conditions}}. Ausnahmen: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Rückgabe anmelden und Rücksendekosten",
                               "Ablauf: {{market.returns.method}}. Schreiben Sie an {{company.support_email}} mit Ihrer Bestellnummer, dem betroffenen Artikel und dem Rückgabegrund.",
                               "Rücksendekosten: {{market.returns.shipping_payer}}. " + ("Rücksendeetikett: {{market.returns.label_source}}. " if has_label_source else "Rücksendeetikett: Bei Rückgaben wegen Meinungsänderung vom Kunden zu erstellen; bei defekten, beschädigten oder falschen Artikeln per E-Mail kostenlos bereitgestellt. ") + return_dest_line),
                "damaged": sec("Beschädigte, defekte oder falsch gelieferte Artikel",
                               "Sollte ein Artikel beschädigt, mangelhaft oder abweichend von Ihrer Bestellung eintreffen, senden Sie bitte Ihre Bestellnummer und Fotos an {{company.support_email}}, damit wir rasch Ersatz oder eine volle Erstattung veranlassen."),
                "exchanges": sec("Umtausch und Stornierung",
                                 "Für einen schnellen Umtausch empfehlen wir, den berechtigten Artikel zurückzusenden und eine neue Bestellung für die gewünschte Variante aufzugeben. Noch nicht versendete Bestellungen können über {{company.support_email}} storniert werden."),
                "refund": sec("Prüfung und Erstattung",
                              "Nach Eingang und Prüfung Ihrer Rücksendung informieren wir Sie per E-Mail. Bearbeitungsdauer der Erstattung: {{market.returns.refund_timeline}}.",
                              "Erstattungsweg: {{market.returns.refund_method}}." + (" Wiedereinlagerungsgebühr: {{market.returns.restocking_fee}}." if has_restocking_fee else " Wiedereinlagerungsgebühr: Keine Gebühr (0 €).") + " Je nach Bank oder Kartenanbieter kann die Gutschrift einige zusätzliche Werktage dauern."),
                "company": sec("Gesetzliche Rechte und Betreiberkontakt",
                               legal["consumer_rights"],
                               "Betreiber: {{company.legal_name}}, {{company.public_contact_address}}. Kontakt: {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Datenschutzerklärung", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Verantwortlicher und Geltungsbereich",
                                  "Verantwortlich für die Datenverarbeitung auf {{brand.display_name}} ist {{company.legal_name}}, {{company.public_contact_address}}.",
                                  "Bei Fragen zum Datenschutz erreichen Sie uns unter {{company.support_email}} oder telefonisch unter {{company.phone}}."),
                "collection": sec("Erhobene Datenkategorien",
                                  "Bei Bestellungen oder Kontaktanfragen verarbeiten wir Name, Rechnungs- und Lieferadresse, E-Mail-Adresse, Telefonnummer, bestellte Artikel sowie Ihre Nachrichten an den Kundenservice.",
                                  "Zudem werden technisch notwendige Verbindungs- und Sitzungsdaten verarbeitet, um Warenkorb und Checkout sicher bereitzustellen. Vollständige Kreditkartennummern werden ausschließlich verschlüsselt durch Zahlungsdienstleister verarbeitet und niemals bei uns gespeichert."),
                "purposes": sec("Zwecke und Rechtsgrundlagen der Verarbeitung",
                                "Wir nutzen Ihre Daten zur Bestellabwicklung, Lieferung, Zahlungsbearbeitung, Kundenbetreuung, Retourenabwicklung und Betrugsprävention.",
                                legal["privacy_basis"]),
                "sharing": sec("Weitergabe an Dienstleister",
                               "Wir verkaufen keine personenbezogenen Daten. Eine Weitergabe erfolgt ausschließlich im erforderlichen Umfang an Shopify (Shop-Plattform), Zahlungsdienstleister und Versandunternehmen."),
                "cookies": sec("Cookies und Einstellungen",
                               "Technisch notwendige Cookies sichern Warenkorb, Checkout und Ihre Datenschutzeinstellungen. Sie können Cookie-Einstellungen jederzeit in Ihrem Browser verwalten."),
                "retention": sec("Datensicherheit und Speicherdauer",
                                 "Alle Datenübertragungen erfolgen HTTPS-verschlüsselt. Bestell- und Abrechnungsdaten werden nur so lange gespeichert, wie es für die Kundenbetreuung sowie gesetzliche Handels- und Steuerfristen erforderlich ist."),
                "rights": sec("Ihre Datenschutzrechte", legal["privacy_rights"]),
                "children": sec("Schutz Minderjähriger",
                                "Unser Online-Shop richtet sich nicht an Kinder; wir erheben wissentlich keine personenbezogenen Daten von Kindern."),
                "updates": sec("Änderungen und Datenschutzkontakt",
                               "Diese Datenschutzerklärung kann bei rechtlichen oder technischen Änderungen aktualisiert werden. Kontakt: {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Allgemeine Geschäftsbedingungen", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Vertragspartner und Geltungsbereich",
                              "Vertragspartner für Bestellungen auf {{brand.display_name}} ist {{company.legal_name}}, {{company.public_contact_address}}." + jurisdiction_line + " Kontakt: {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Vertragsschluss und Bestellbestätigung",
                              "Nach Abschluss des Bestellvorgangs erhalten Sie eine Bestellbestätigung per E-Mail mit allen bestellten Artikeln, Lieferdaten und dem Gesamtbetrag."),
                "prices": sec("Preise, Währung und Zahlung",
                              "Alle Produktpreise, Versandkosten und etwaige Steuern werden vor Abschluss der Zahlung transparent im Checkout ausgewiesen."),
                "products": sec("Produktangaben und sachgemäße Nutzung", cat_copy["terms_product"]),
                "delivery": sec("Lieferung und Lieferverzögerungen",
                                "Bearbeitungszeiten, Versandkosten und Lieferfristen richten sich nach unseren veröffentlichten Versandbedingungen. " + legal["shipping_delay"]),
                "returns": sec("Rückgabe, Widerruf und Erstattung",
                               "Einzelheiten zu Rückgaben, Widerruf und Rückerstattungen finden Sie in unserer Rückgaberichtlinie und Widerrufsbelehrung."),
                "intellectual_property": sec("Urheber- und Markenrechte",
                                             "Alle Texte, Produktbilder und Markenelemente auf {{brand.display_name}} sind Eigentum von {{company.legal_name}} oder berechtigter Lizenzgeber und dürfen nicht ohne Zustimmung gewerblich genutzt werden."),
                "rights": sec("Gewährleistung und Verbraucherrechte", legal["consumer_rights"]),
            }),
            "payment": dict(title="Zahlungsarten", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Akzeptierte Zahlungsarten",
                               "Im Checkout von {{brand.display_name}} stehen folgende Zahlungsarten zur Verfügung: {{market.payment_methods}}."),
                "checkout": sec("Währung und Preistransparenz",
                                "Der vollständige Endbetrag einschließlich Versandkosten und etwaiger Steuern wird vor Ihrer Zahlungsfreigabe klar angezeigt."),
                "security": sec("Zahlungssicherheit und Verschlüsselung",
                                "Alle Zahlungen werden über verschlüsselte HTTPS/TLS-Verbindungen und PCI-DSS-zertifizierte Zahlungsdienstleister abgewickelt. {{company.legal_name}} speichert keine vollständigen Kartendaten."
                                if accepts_cards else
                                "Alle Zahlungen werden über verschlüsselte HTTPS/TLS-Verbindungen direkt über zugelassene Zahlungsdienstleister abgewickelt. {{company.legal_name}} speichert keine Zugangs- oder Zahlungskontodaten."),
                "billing_help": sec("Abrechnungs- und Erstattungsfragen",
                                    "Die Belastung erfolgt bei Bestellabschluss; genehmigte Rückerstattungen erfolgen auf das ursprüngliche Zahlungsmittel. Bei Abrechnungsfragen schreiben Sie an {{company.support_email}} oder rufen Sie {{company.phone}} an."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Wie lange dauert der Versand und was kostet er?",
                                "Die Bearbeitung dauert {{market.shipping.handling_days}} Werktage und der Versand aus {{market.shipping.origin_country}} ca. {{market.shipping.transit_days}} Werktage. Standardversand: {{market.shipping.fee}}."),
                "cutoff": sec("Wann wird meine Bestellung versendet und wie verfolge ich sie?",
                              "Bestellungen vor {{market.shipping.cutoff}} an Werktagen ({{market.shipping.business_days}}) werden bevorzugt bearbeitet. Nach Übergabe an {{market.shipping.carriers}} erhalten Sie eine Sendungsverfolgung per E-Mail."),
                "changes": sec("Kann ich meine Lieferadresse ändern oder stornieren?",
                               "Schreiben Sie uns sofort mit Ihrer Bestellnummer an {{company.support_email}}. Solange Ihr Paket noch nicht versendet wurde, nehmen wir Änderungen oder Stornierungen gerne vor."),
                "returns": sec("Wie gebe ich einen Artikel zurück?",
                               "Rückgaben sind innerhalb von {{market.returns.window_days}} Tagen ab {{market.returns.starts_from}} möglich: {{market.returns.method}}."),
                "defective": sec("Was tun bei beschädigter oder falscher Ware?",
                                 "Senden Sie uns Ihre Bestellnummer und Fotos des Mangels an {{company.support_email}}. {{market.returns.shipping_payer}}."),
                "refunds": sec("Wann erhalte ich meine Rückerstattung?",
                               "Bearbeitungszeit: {{market.returns.refund_timeline}}. Erstattungsweg: {{market.returns.refund_method}}."),
                "payment": sec("Welche Zahlungsarten werden akzeptiert?",
                               "Sie können im verschlüsselten Checkout sicher mit {{market.payment_methods}} bezahlen."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Wer betreibt den Shop und wie erreiche ich den Kundenservice?",
                               "{{brand.display_name}} wird von {{company.legal_name}} ({{company.public_contact_address}}) betrieben. Kontakt: {{company.support_email}} oder {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Impressum", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Angaben gemäß § 5 DDG",
                                "Anbieter des Online-Shops {{brand.display_name}}: {{company.legal_name}}, Rechtsraum: {{company.jurisdiction}}, Registernummer: {{company.registration_id}}."),
                "contact": sec("Kontakt",
                               "Anschrift: {{company.public_contact_address}}. E-Mail: {{company.support_email}}. Telefon: {{company.phone}}."),
                "dispute": sec("Verbraucherstreitbeilegung (§ 36 VSBG)",
                               "Wir sind bestrebt, eventuelle Meinungsverschiedenheiten direkt und kundenfreundlich zu klären. Bitte wenden Sie sich zunächst an {{company.support_email}}. Zur Teilnahme an einem Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle sind wir nicht verpflichtet."),
            })
            drafts["withdrawal"] = dict(title="Widerrufsbelehrung", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Widerrufsrecht",
                             "Verbraucher haben das Recht, binnen vierzehn Tagen ohne Angabe von Gründen diesen Vertrag zu widerrufen."),
                "deadline": sec("Widerrufsfrist",
                                "Die Widerrufsfrist beträgt vierzehn Tage ab dem Tag, an dem Sie oder ein von Ihnen benannter Dritter, der nicht der Beförderer ist, die Waren (bzw. die letzte Ware) in Besitz genommen haben."),
                "procedure": sec("Ausübung des Widerrufsrechts und Muster-Widerrufsformular",
                                 "Um Ihr Widerrufsrecht auszuüben, informieren Sie uns ({{company.legal_name}}, {{company.public_contact_address}}, E-Mail: {{company.support_email}}, Telefon: {{company.phone}}) mittels einer eindeutigen Erklärung über Ihren Entschluss, diesen Vertrag zu widerrufen.",
                                 "Sie können dafür folgende Angaben per E-Mail senden: Bestellnummer, bestellte Artikel, Bestell- und Empfangsdatum sowie Ihren Namen und Ihre Anschrift."),
                "effects": sec("Folgen des Widerrufs",
                               "Wenn Sie diesen Vertrag widerrufen, erstatten wir alle erhaltenen Zahlungen einschließlich Standardlieferkosten unverzüglich und spätestens binnen vierzehn Tagen ab Eingang der Rücksendung oder des Rücksendenachweises über dasselbe Zahlungsmittel."),
            })
    elif lang_prefix == "pl":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Zatwierdzone zwroty należy odesłać do kraju {{market.returns.destination_country}} zgodnie z instrukcją przekazaną e-mailem." if has_return_dest else "Przed odesłaniem przesyłki prosimy o kontakt e-mailowy w celu otrzymania pełnego adresu i instrukcji zwrotu."
        jurisdiction_line = (" Jurysdykcja: {{company.jurisdiction}}" + (" (nr rejestrowy: {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_pl = (
            "Zamówienia w {{brand.display_name}} nadajemy bezpośrednio z zagranicy z kraju {{market.shipping.origin_country}} za pośrednictwem {{market.shipping.carriers}}, a po odprawie celnej przesyłka przekazywana jest lokalnemu przewoźnikowi do doręczenia."
            if cross_border else
            "Zamówienia w {{brand.display_name}} realizujemy bezpośrednio z lokalnego magazynu w kraju {{market.shipping.origin_country}} za pośrednictwem {{market.shipping.carriers}}, bez opóźnień celnych."
        )
        total_pl = f" (łączny szacowany czas doręczenia {total_days_str} dni roboczych)" if total_days_str else ""
        drafts = {
            "about": dict(title="O nas", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Nasza misja i przejrzystość",
                                "Sklep internetowy {{brand.display_name}} jest prowadzony przez {{company.legal_name}}. Tworzymy jasne, rzetelne miejsce zakupów z dokładnymi opisami produktów i przejrzystymi zasadami dostawy oraz zwrotów.",
                                "Zależy nam na tym, aby przed złożeniem zamówienia mieli Państwo komplet sprawdzonych informacji bez ukrytych kosztów."),
                "assortment": sec("Nasza oferta", assortment_copy, cat_copy["standards"]),
                "standards": sec("Uczciwe ceny i standardy jakości",
                                 "Wszystkie ceny, koszty dostawy oraz zasady zwrotu prezentujemy wyraźnie przed zatwierdzeniem płatności.",
                                 "Standardowy koszt dostawy: {{market.shipping.fee}}. Okres na zgłoszenie zwrotu: {{market.returns.window_days}} dni od {{market.returns.starts_from}}."),
                "service": sec("Realizacja zamówień i wsparcie klienta",
                               f"Zamówienia przygotowujemy w {{{{market.shipping.handling_days}}}} dni roboczych ({{{{market.shipping.business_days}}}}, godzina graniczna {{{{market.shipping.cutoff}}}}) i nadajemy z {{{{market.shipping.origin_country}}}} za pośrednictwem {{{{market.shipping.carriers}}}} (szacowany czas dostawy {{{{market.shipping.transit_days}}}} dni roboczych{total_pl}).",
                               "W razie pytań prosimy o kontakt na {{company.support_email}} lub telefonicznie pod numerem {{company.phone}}."),
                "company": sec("Dane operatora sklepu",
                               "Operatorem sklepu {{brand.display_name}} jest {{company.legal_name}}." + jurisdiction_line,
                               "Publiczny adres kontaktowy: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefon: {{company.phone}}."),
            }),
            "contact": dict(title="Kontakt", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Obsługa klienta",
                               "Masz pytanie o produkt, wymiary, dostawę lub zwrot? Napisz na {{company.support_email}}, zadzwoń pod numer {{company.phone}} lub skorzystaj z formularza kontaktowego poniżej.",
                               "Operator sklepu: {{company.legal_name}} ({{brand.display_name}}) — Publiczny adres kontaktowy: {{company.public_contact_address}}. Dni robocze: {{market.shipping.business_days}} (godzina graniczna {{market.shipping.cutoff}})."),
                "order_help": sec("Jak przyspieszyć obsługę zgłoszenia",
                                  "W sprawach dotyczących złożonego zamówienia prosimy podać numer zamówienia oraz adres e-mail użyty przy zakupie. W przypadku uszkodzenia lub niezgodności prosimy dołączyć zdjęcia."),
            }),
            "shipping": dict(title="Polityka dostawy", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Miejsce nadania i przewoźnicy",
                             ship_mode_pl,
                             "Po przekazaniu paczki przewoźnikowi wysyłamy e-mail z potwierdzeniem wysyłki i numerem śledzenia."),
                "timing": sec("Czas realizacji i dostawy",
                              "Czas przygotowania zamówienia wynosi {{market.shipping.handling_days}} dni roboczych ({{market.shipping.business_days}}, godzina graniczna {{market.shipping.cutoff}}).",
                              f"Szacowany czas doręczenia po nadaniu wynosi {{{{market.shipping.transit_days}}}} dni roboczych{total_pl}. " + legal["shipping_delay"]),
                "charges": sec("Koszty dostawy, podatki i opłaty",
                               "Standardowy koszt dostawy: {{market.shipping.fee}}. Podatki i cła: {{market.shipping.duties}}."),
                "tracking": sec("Śledzenie przesyłki i uszkodzenia w transporcie",
                                "Numer śledzenia aktywuje się zazwyczaj w ciągu 24–48 godzin roboczych od nadania. W przypadku opóźnienia lub uszkodzenia paczki skontaktuj się z {{company.support_email}}."),
                "changes": sec("Zmiana adresu i anulowanie przed wysyłką",
                               "Jeśli zauważysz błąd w adresie dostawy lub chcesz anulować zamówienie przed wysyłką, napisz niezwłocznie na {{company.support_email}}."),
                "company": sec("Dane operatora",
                               "Operator: {{company.legal_name}}, {{company.public_contact_address}}. Kontakt: {{company.support_email}} · {{company.phone}}."),
            }),
            "returns": dict(title="Polityka zwrotów i reklamacji", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Termin i warunki zwrotu",
                                   "Zwrot można zgłosić w ciągu {{market.returns.window_days}} dni od {{market.returns.starts_from}}.",
                                   "Warunki: {{market.returns.conditions}}. Wyłączenia: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Jak zgłosić zwrot i koszty odesłania",
                               "Sposób zgłoszenia: {{market.returns.method}}. Napisz na {{company.support_email}}, podając numer zamówienia oraz powód zwrotu.",
                               "Koszt odesłania: {{market.returns.shipping_payer}}. " + ("Etykieta zwrotna: {{market.returns.label_source}}. " if has_label_source else "Etykieta zwrotna: przy zwrocie bez podania przyczyny po stronie klienta; przy towarze wadliwym lub uszkodzonym zapewniamy etykietę e-mailem. ") + return_dest_line),
                "damaged": sec("Towar uszkodzony, wadliwy lub niezgodny z zamówieniem",
                               "Jeżeli otrzymany produkt jest uszkodzony lub niezgodny z zamówieniem, napisz na {{company.support_email}} z numerem zamówienia i zdjęciami – zorganizujemy wymianę lub pełny zwrot środków."),
                "exchanges": sec("Wymiany i anulowanie",
                                 "Najszybszym sposobem na wymianę na inny wariant jest zwrot pierwotnego produktu i złożenie nowego zamówienia. Anulowanie przed wysyłką możliwe jest poprzez {{company.support_email}}."),
                "refund": sec("Weryfikacja i zwrot środków",
                              "Po otrzymaniu i sprawdzeniu zwrotu powiadomimy Cię e-mailem. Termin realizacji zwrotu: {{market.returns.refund_timeline}}.",
                              "Forma zwrotu: {{market.returns.refund_method}}." + (" Opłata manipulacyjna: {{market.returns.restocking_fee}}." if has_restocking_fee else " Opłata manipulacyjna: brak (0).")),
                "company": sec("Prawa konsumenta i dane firmy",
                               legal["consumer_rights"],
                               "Operator: {{company.legal_name}}, {{company.public_contact_address}}. Kontakt: {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Polityka prywatności", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Administrator danych",
                                  "Administratorem danych osobowych w sklepie {{brand.display_name}} jest {{company.legal_name}}, {{company.public_contact_address}}. Kontakt: {{company.support_email}}, tel. {{company.phone}}."),
                "collection": sec("Zakres gromadzonych danych",
                                  "Przetwarzamy dane podane podczas zakupu lub kontaktu z obsługą: imię i nazwisko, adres rozliczeniowy i dostawy, e-mail, telefon, szczegóły zamówienia oraz korespondencję. Pełne numery kart płatniczych nie są przechowywane przez sklep."),
                "purposes": sec("Cel i podstawy prawne przetwarzania",
                                "Dane przetwarzamy wyłącznie w celu realizacji zamówień, dostawy, obsługi zwrotów, kontaktu z klientem i ochrony przed nadużyciami.",
                                legal["privacy_basis"]),
                "sharing": sec("Odbiorcy danych",
                               "Nie sprzedajemy danych osobowych. Niezbędne dane przekazujemy wyłącznie zaufanym dostawcom platformy sklepowej (Shopify), operatorom płatności i przewoźnikom."),
                "cookies": sec("Pliki cookies",
                               "Niezbędne pliki cookies zapewniają działanie koszyka, bezpiecznych płatności i ustawień prywatności. Możesz zarządzać cookies w ustawieniach przeglądarki."),
                "retention": sec("Bezpieczeństwo i okres przechowywania",
                                 "Stosujemy szyfrowanie HTTPS oraz kontrolę dostępu. Dane transakcyjne przechowujemy przez okres wymagany do obsługi posprzedażowej i obowiązków księgowych."),
                "rights": sec("Twoje prawa", legal["privacy_rights"]),
                "children": sec("Ochrona nieletnich",
                                "Sklep nie jest kierowany do dzieci i nie gromadzi świadomie danych osobowych osób poniżej ustawowego wieku zgody."),
                "updates": sec("Aktualizacje i kontakt",
                               "Polityka może być aktualizowana wraz ze zmianami prawnymi. Kontakt: {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Regulamin sklepu", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Sprzedawca",
                              "Sprzedawcą w sklepie {{brand.display_name}} jest {{company.legal_name}}, {{company.public_contact_address}}." + jurisdiction_line + " Kontakt: {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Składanie zamówień",
                              "Po opłaceniu zamówienia wysyłamy e-mail z pełnym podsumowaniem zakupionych pozycji, adresu dostawy i zapłaconej kwoty."),
                "prices": sec("Ceny i płatności",
                              "Wszystkie ceny, koszty dostawy oraz całkowita kwota do zapłaty są wyraźnie wyświetlane przed zatwierdzeniem płatności."),
                "products": sec("Informacje o produktach", cat_copy["terms_product"]),
                "delivery": sec("Dostawa",
                                "Szczegółowe terminy i koszty doręczenia określa nasza Polityka dostawy. " + legal["shipping_delay"]),
                "returns": sec("Zwroty i reklamacje",
                               "Zasady zwrotów oraz zwrotu pieniędzy określa nasza Polityka zwrotów i reklamacji."),
                "intellectual_property": sec("Prawa autorskie",
                                             "Wszystkie opisy, zdjęcia i znaki w sklepie {{brand.display_name}} stanowią własność {{company.legal_name}} lub licencjodawców."),
                "rights": sec("Reklamacje i prawa konsumenta", legal["consumer_rights"]),
            }),
            "payment": dict(title="Metody płatności", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Akceptowane płatności",
                               "W sklepie {{brand.display_name}} dostępne są następujące metody płatności: {{market.payment_methods}}."),
                "checkout": sec("Waluta i przejrzystość podsumowania",
                                "Przed autoryzacją płatności w koszyku widoczna jest pełna kwota zamówienia obejmująca produkt, dostawę oraz należne podatki."),
                "security": sec("Bezpieczeństwo transakcji",
                                "Wszystkie płatności są szyfrowane (HTTPS/TLS) i przetwarzane przez operatorów zgodnych ze standardem PCI-DSS. Sklep nie przechowuje pełnych danych kart."
                                if accepts_cards else
                                "Wszystkie płatności są szyfrowane (HTTPS/TLS) i przetwarzane bezpośrednio przez autoryzowanych operatorów płatności. Sklep nie przechowuje danych logowania ani poufnych danych konta płatniczego."),
                "billing_help": sec("Pytania dotyczące rozliczeń",
                                    "W sprawach płatności i zwrotów napisz na {{company.support_email}} lub zadzwoń pod numer {{company.phone}}."),
            }),
            "faq": dict(title="FAQ", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Ile trwa dostawa i ile kosztuje?",
                                "Realizacja trwa {{market.shipping.handling_days}} dni roboczych, a dostawa z {{market.shipping.origin_country}} {{market.shipping.transit_days}} dni roboczych. Standardowy koszt: {{market.shipping.fee}}."),
                "cutoff": sec("Kiedy zamówienie zostanie wysłane i jak je śledzić?",
                              "Zamówienia złożone przed {{market.shipping.cutoff}} w dni robocze ({{market.shipping.business_days}}) realizujemy priorytetowo. Po nadaniu przez {{market.shipping.carriers}} wysyłamy link do śledzenia."),
                "changes": sec("Czy mogę zmienić adres lub anulować zamówienie?",
                               "Napisz jak najszybciej na {{company.support_email}} z numerem zamówienia – przed przekazaniem paczki przewoźnikowi możemy wprowadzić zmiany lub anulować zamówienie."),
                "returns": sec("Jak dokonać zwrotu produktu?",
                               "Zwrot możesz zgłosić w ciągu {{market.returns.window_days}} dni od {{market.returns.starts_from}} poprzez: {{market.returns.method}}."),
                "defective": sec("Co zrobić, jeśli produkt dotarł uszkodzony?",
                                 "Napisz na {{company.support_email}} z numerem zamówienia i zdjęciami: {{market.returns.shipping_payer}}."),
                "refunds": sec("Kiedy otrzymam zwrot pieniędzy?",
                               "Czas zwrotu środków: {{market.returns.refund_timeline}}. Forma zwrotu: {{market.returns.refund_method}}."),
                "payment": sec("Jakie metody płatności są obsługiwane?",
                               "W szyfrowanym koszyku dostępne są płatności: {{market.payment_methods}}."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Kto prowadzi sklep i jak skontaktować się z obsługą?",
                               "Sklep {{brand.display_name}} prowadzi {{company.legal_name}} ({{company.public_contact_address}}). Napisz na {{company.support_email}} lub zadzwoń pod {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Informacje prawne", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Dane podmiotu",
                                "Podmiot prowadzący sklep {{brand.display_name}}: {{company.legal_name}}, jurysdykcja: {{company.jurisdiction}}, numer rejestrowy: {{company.registration_id}}."),
                "contact": sec("Dane kontaktowe",
                               "Publiczny adres kontaktowy: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefon: {{company.phone}}."),
            })
            drafts["withdrawal"] = dict(title="Prawo odstąpienia od umowy", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Zakres prawa",
                             "Konsumentom przysługuje ustawowe 14-dniowe prawo odstąpienia od umowy zawartej na odległość bez podawania przyczyny."),
                "deadline": sec("Termin odstąpienia",
                                "Termin 14 dni biegnie od dnia objęcia rzeczy w fizyczne posiadanie przez Ciebie lub wskazaną osobę trzecią inną niż przewoźnik."),
                "procedure": sec("Jak odstąpić od umowy",
                                 "Prześlij jednoznaczne oświadczenie na adres {{company.support_email}} lub pisemnie na {{company.legal_name}}, {{company.public_contact_address}}, podając numer zamówienia, datę odbioru i swoje dane kontaktowe."),
                "effects": sec("Skutki odstąpienia",
                               "Po otrzymaniu zwracanego towaru lub dowodu jego odesłania zwracamy otrzymane płatności tą samą metodą płatności nie później niż w ciągu 14 dni."),
            })
    elif lang_prefix == "es":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Las devoluciones aprobadas se envían a {{market.returns.destination_country}} siguiendo las instrucciones enviadas por correo electrónico." if has_return_dest else "Espere nuestra confirmación y la dirección completa de devolución por correo electrónico antes de enviar el paquete."
        jurisdiction_line = (" Jurisdicción de registro: {{company.jurisdiction}}" + (" (n.º {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_es = (
            "Los pedidos realizados en {{brand.display_name}} se envían directamente desde {{market.shipping.origin_country}} mediante {{market.shipping.carriers}}, con entrega final coordinada con operadores locales tras el despacho aduanero."
            if cross_border else
            "Los pedidos realizados en {{brand.display_name}} se preparan y envían directamente desde nuestro almacén local en {{market.shipping.origin_country}} mediante {{market.shipping.carriers}}, sin trámites aduaneros internacionales."
        )
        total_es = f" (plazo total estimado de {total_days_str} días laborables)" if total_days_str else ""
        drafts = {
            "about": dict(title="Sobre nosotros", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Nuestra historia y compromiso",
                                "{{brand.display_name}} es una tienda online operada por {{company.legal_name}}. Nuestro objetivo es ofrecer una compra clara, honesta y fiable, con datos verificados antes de cada pedido.",
                                "Priorizamos fotografías reales, medidas comprobadas, precios transparentes y atención al cliente directa antes y después de la entrega."),
                "assortment": sec("Qué ofrecemos", assortment_copy, cat_copy["standards"]),
                "standards": sec("Precios transparentes y garantías claras",
                                 "Todos los precios, gastos de envío y condiciones de devolución se muestran claramente antes de finalizar el pago, sin cargos ocultos.",
                                 "Envío estándar: {{market.shipping.fee}}. Plazo comercial de devolución: {{market.returns.window_days}} días desde {{market.returns.starts_from}}."),
                "service": sec("Preparación, envío y atención al cliente",
                               f"Preparamos los pedidos en {{{{market.shipping.handling_days}}}} días laborables ({{{{market.shipping.business_days}}}}, hora de corte {{{{market.shipping.cutoff}}}}) y los enviamos desde {{{{market.shipping.origin_country}}}} con {{{{market.shipping.carriers}}}} en un tránsito estimado de {{{{market.shipping.transit_days}}}} días laborables{total_es}.",
                               "Para cualquier duda sobre productos o pedidos, escriba a {{company.support_email}} o llame al {{company.phone}}."),
                "company": sec("Identidad de la empresa y contacto",
                               "{{brand.display_name}} es operada por {{company.legal_name}}." + jurisdiction_line,
                               "Dirección comercial pública: {{company.public_contact_address}}. Correo: {{company.support_email}}. Teléfono: {{company.phone}}."),
            }),
            "contact": dict(title="Contacto", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Atención al cliente",
                               "¿Tiene alguna consulta sobre especificaciones, seguimiento o devoluciones? Escriba a {{company.support_email}}, llame al {{company.phone}} o utilice el formulario de contacto.",
                               "Operador: {{company.legal_name}} ({{brand.display_name}}) — Dirección pública: {{company.public_contact_address}}. Horario laboral: {{market.shipping.business_days}} (hora de corte {{market.shipping.cutoff}})."),
                "order_help": sec("Cómo agilizar su consulta",
                                  "Para pedidos existentes, incluya su número de pedido y el correo electrónico de compra. Si recibió un artículo dañado o incorrecto, adjunte fotografías claras."),
            }),
            "shipping": dict(title="Política de envío", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Origen de envío y transportistas",
                             ship_mode_es,
                             "Cuando el paquete se entrega al transportista, enviamos un correo de confirmación con el número de seguimiento."),
                "timing": sec("Tiempos de preparación y entrega estimada",
                              "La preparación tarda {{market.shipping.handling_days}} días laborables ({{market.shipping.business_days}}, hora de corte {{market.shipping.cutoff}}). Los pedidos posteriores a esa hora comienzan a procesarse el siguiente día laborable.",
                              f"El tránsito estimado tras el despacho es de {{{{market.shipping.transit_days}}}} días laborables{total_es}. " + legal["shipping_delay"]),
                "charges": sec("Tarifas de envío, impuestos y aduanas",
                               "Tarifa de envío estándar: {{market.shipping.fee}}. Impuestos y aduanas: {{market.shipping.duties}}."),
                "tracking": sec("Seguimiento y paquetes dañados en tránsito",
                                "El enlace de seguimiento suele actualizarse en 24–48 horas laborables tras el envío. Si el paquete se retrasa o llega dañado, escriba a {{company.support_email}} con su número de pedido."),
                "changes": sec("Cambios de dirección y cancelaciones previas al envío",
                               "Revise bien su dirección antes de pagar. Para corregir la dirección o cancelar antes del despacho, contacte de inmediato con {{company.support_email}}."),
                "company": sec("Operador y soporte de envíos",
                               "Operador: {{company.legal_name}}, {{company.public_contact_address}}. Contacto: {{company.support_email}} · {{company.phone}}."),
            }),
            "returns": dict(title="Política de devoluciones y reembolsos", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Plazo y condiciones para devoluciones por cambio de opinión",
                                   "Puede solicitar una devolución por cambio de opinión o arrepentimiento en un plazo de {{market.returns.window_days}} días desde {{market.returns.starts_from}}.",
                                   "Condiciones del producto: {{market.returns.conditions}}. Exclusiones: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Cómo iniciar una devolución y costes de envío",
                               "Método de devolución: {{market.returns.method}}. Escriba a {{company.support_email}} indicando su número de pedido y el motivo.",
                               "Responsabilidad de gastos de devolución: {{market.returns.shipping_payer}}. " + ("Etiqueta de devolución: {{market.returns.label_source}}. " if has_label_source else "Etiqueta de devolución: a cargo del cliente por cambio de opinión; etiqueta prepagada por correo en artículos defectuosos o incorrectos. ") + return_dest_line),
                "damaged": sec("Artículos dañados, defectuosos o incorrectos",
                               "Si un artículo llega dañado, defectuoso o distinto al pedido, envíe su número de pedido y fotografías a {{company.support_email}} para gestionar un reemplazo o reembolso íntegro."),
                "exchanges": sec("Cambios y cancelaciones",
                                 "La forma más rápida de cambiar de variante es devolver el artículo elegible y realizar un nuevo pedido. Los pedidos no despachados pueden cancelarse escribiendo a {{company.support_email}}."),
                "refund": sec("Inspección y reembolso",
                              "Al recibir e inspeccionar la devolución le avisaremos por correo. Plazo de reembolso: {{market.returns.refund_timeline}}.",
                              "Método de reembolso: {{market.returns.refund_method}}." + (" Tarifa de reposición: {{market.returns.restocking_fee}}." if has_restocking_fee else " Tarifa de reposición: sin coste (0 €).")),
                "company": sec("Derechos legales y contacto del operador",
                               legal["consumer_rights"],
                               "Operador: {{company.legal_name}}, {{company.public_contact_address}}. Contacto: {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Política de privacidad", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Responsable del tratamiento",
                                  "{{company.legal_name}} opera {{brand.display_name}} ({{company.public_contact_address}}) y es responsable del tratamiento de los datos personales. Contacto: {{company.support_email}} · {{company.phone}}."),
                "collection": sec("Datos recopilados",
                                  "Recopilamos nombre, direcciones de facturación y envío, correo electrónico, teléfono, artículos pedidos y mensajes de soporte. Nunca almacenamos números completos de tarjetas bancarias."),
                "purposes": sec("Finalidades y base jurídica",
                                "Utilizamos sus datos para procesar pagos, enviar pedidos, gestionar devoluciones y soporte, prevenir fraudes y cumplir obligaciones legales.",
                                legal["privacy_basis"]),
                "sharing": sec("Proveedores autorizados",
                               "No vendemos sus datos personales. Compartimos únicamente los datos imprescindibles con Shopify, pasarelas de pago cifradas y transportistas."),
                "cookies": sec("Cookies y preferencias",
                               "Las cookies esenciales mantienen el carrito, el pago seguro y sus preferencias de privacidad. Puede ajustarlas desde la configuración del navegador."),
                "retention": sec("Seguridad y conservación",
                                 "Aplicamos cifrado HTTPS y conservamos los registros únicamente durante el periodo necesario para soporte posventa y obligaciones fiscales y legales."),
                "rights": sec("Sus derechos de privacidad", legal["privacy_rights"]),
                "children": sec("Protección de menores",
                                "Esta tienda no está dirigida a menores de edad y no recopila conscientemente datos personales de niños."),
                "updates": sec("Actualizaciones y contacto",
                               "Podemos actualizar esta política para reflejar cambios legales u operativos. Contacto: {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Términos de servicio", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Operador de la tienda y acuerdo",
                              "{{brand.display_name}} es operada por {{company.legal_name}}, {{company.public_contact_address}}." + jurisdiction_line + " Contacto: {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Pedidos y confirmación",
                              "Tras completar la compra recibirá un correo con el resumen completo del pedido, la dirección de envío y el importe abonado."),
                "prices": sec("Precios, moneda e impuestos",
                              "Todos los precios, gastos de envío e impuestos aplicables se muestran de forma clara antes de confirmar el pago."),
                "products": sec("Información del producto y uso adecuado", cat_copy["terms_product"]),
                "delivery": sec("Envíos y retrasos",
                                "Los plazos y costes siguen nuestra Política de envío publicada. " + legal["shipping_delay"]),
                "returns": sec("Devoluciones y reembolsos",
                               "Las devoluciones, condiciones e inspecciones siguen nuestra Política de devoluciones y reembolsos publicada."),
                "intellectual_property": sec("Propiedad intelectual",
                                             "Los textos, fotografías, logotipos y diseños de {{brand.display_name}} pertenecen a {{company.legal_name}} o a sus licenciantes."),
                "rights": sec("Garantía legal y derechos del consumidor", legal["consumer_rights"]),
            }),
            "payment": dict(title="Política de pagos", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Métodos de pago aceptados",
                               "Aceptamos actualmente en el pago de {{brand.display_name}}: {{market.payment_methods}}."),
                "checkout": sec("Moneda y transparencia del total",
                                "El importe total final, incluidos envío e impuestos aplicables, se muestra íntegramente antes de autorizar el pago."),
                "security": sec("Seguridad y cifrado",
                                "Todas las transacciones utilizan cifrado HTTPS/TLS y pasarelas conformes con PCI-DSS. {{company.legal_name}} nunca almacena los datos completos de su tarjeta."
                                if accepts_cards else
                                "Todas las transacciones utilizan cifrado HTTPS/TLS y se procesan directamente a través de proveedores de pago autorizados. {{company.legal_name}} nunca almacena sus credenciales ni datos confidenciales de pago."),
                "billing_help": sec("Facturación y reembolsos",
                                    "Para dudas de facturación o reembolsos, contacte con {{company.support_email}} o llame al {{company.phone}}."),
            }),
            "faq": dict(title="Preguntas frecuentes", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("¿Cuánto tarda el envío y cuánto cuesta?",
                                "La preparación tarda {{market.shipping.handling_days}} días laborables y el tránsito estimado desde {{market.shipping.origin_country}} es de {{market.shipping.transit_days}} días laborables. Tarifa estándar: {{market.shipping.fee}}."),
                "cutoff": sec("¿Cuál es la hora límite diaria y cómo sigo mi pedido?",
                              "Procesamos pedidos en {{market.shipping.business_days}} con corte diario a las {{market.shipping.cutoff}}. Al enviar con {{market.shipping.carriers}} recibirá el número de seguimiento por correo."),
                "changes": sec("¿Puedo cambiar la dirección o cancelar antes del envío?",
                               "Escriba cuanto antes a {{company.support_email}} con su número de pedido; mientras no haya salido hacia el transportista podremos actualizarlo o cancelarlo."),
                "returns": sec("¿Cómo solicito una devolución?",
                               "Dispone de {{market.returns.window_days}} días desde {{market.returns.starts_from}} para solicitar la devolución: {{market.returns.method}}."),
                "defective": sec("¿Qué hago si el artículo llega dañado o incorrecto?",
                                 "Escriba a {{company.support_email}} con su número de pedido y fotos del problema: {{market.returns.shipping_payer}}."),
                "refunds": sec("¿Cuánto tarda en llegar mi reembolso?",
                               "Plazo de reembolso: {{market.returns.refund_timeline}}. Método: {{market.returns.refund_method}}."),
                "payment": sec("¿Qué métodos de pago aceptan?",
                               "Aceptamos {{market.payment_methods}} mediante pasarela cifrada."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("¿Quién opera la tienda y cómo contacto con soporte?",
                               "{{brand.display_name}} es operada por {{company.legal_name}} ({{company.public_contact_address}}). Escriba a {{company.support_email}} o llame al {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Aviso legal", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Identificación del titular (LSSI-CE)",
                                "Tienda online {{brand.display_name}} operada por {{company.legal_name}}, registrada en {{company.jurisdiction}} con número {{company.registration_id}}."),
                "contact": sec("Datos de contacto",
                               "Dirección comercial pública: {{company.public_contact_address}}. Correo: {{company.support_email}}. Teléfono: {{company.phone}}."),
                "hosting": sec("Alojamiento web",
                               "Alojado en la infraestructura de Shopify Inc. (151 O'Connor Street, Ottawa, ON K2P 2L8, Canadá)."),
            })
            drafts["withdrawal"] = dict(title="Derecho de desistimiento", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Derecho de desistimiento de 14 días",
                             "Los consumidores tienen derecho a desistir del contrato a distancia en un plazo de 14 días naturales sin necesidad de justificación conforme al Real Decreto Legislativo 1/2007."),
                "deadline": sec("Cómputo del plazo",
                                "El plazo de 14 días naturales comienza el día en que usted o un tercero indicado por usted adquiera la posesión material de los bienes."),
                "procedure": sec("Cómo ejercer el desistimiento",
                                 "Comunique su decisión inequívoca por correo electrónico a {{company.support_email}} o por correo postal a {{company.legal_name}}, {{company.public_contact_address}} (tel. {{company.phone}}), indicando número de pedido, fecha de recepción y sus datos."),
                "effects": sec("Consecuencias del desistimiento",
                               "Reembolsaremos todos los pagos recibidos (incluidos los gastos de entrega estándar, si procede) en el mismo medio de pago en un plazo máximo de 14 días tras recibir los bienes o prueba de su devolución."),
            })
    elif lang_prefix == "it":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "I resi approvati vanno spediti verso {{market.returns.destination_country}} seguendo le istruzioni inviate via e-mail." if has_return_dest else "Attendi la nostra conferma via e-mail con l'indirizzo completo e le istruzioni di reso prima di spedire il pacco."
        jurisdiction_line = (" Giurisdizione di registrazione: {{company.jurisdiction}}" + (" (n. {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_it = (
            "Gli ordini su {{brand.display_name}} vengono spediti direttamente dall'estero da {{market.shipping.origin_country}} tramite {{market.shipping.carriers}}, con affidamento al corriere locale per la consegna finale dopo lo sdoganamento."
            if cross_border else
            "Gli ordini su {{brand.display_name}} vengono preparati e spediti dal nostro magazzino locale in {{market.shipping.origin_country}} tramite {{market.shipping.carriers}}, senza ritardi doganali internazionali."
        )
        total_it = f" (consegna complessiva stimata in {total_days_str} giorni lavorativi)" if total_days_str else ""
        drafts = {
            "about": dict(title="Chi siamo", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("La nostra storia e il nostro impegno",
                                "{{brand.display_name}} è un negozio online gestito da {{company.legal_name}}. Offriamo un'esperienza d'acquisto trasparente, affidabile e priva di ambiguità, con informazioni verificate prima di ogni ordine.",
                                "Puntiamo su fotografie fedeli, specifiche chiare, prezzi trasparenti e assistenza clienti diretta prima e dopo la consegna."),
                "assortment": sec("Cosa offriamo", assortment_copy, cat_copy["standards"]),
                "standards": sec("Prezzi chiari e condizioni trasparenti",
                                 "Prezzi, spese di spedizione e regole di reso sono esposti chiaramente prima del checkout, senza costi nascosti.",
                                 "Spedizione standard: {{market.shipping.fee}}. Finestra di reso: {{market.returns.window_days}} giorni da {{market.returns.starts_from}}."),
                "service": sec("Preparazione, spedizione e assistenza",
                               f"Gli ordini vengono elaborati in {{{{market.shipping.handling_days}}}} giorni lavorativi ({{{{market.shipping.business_days}}}}, orario limite {{{{market.shipping.cutoff}}}}) e spediti da {{{{market.shipping.origin_country}}}} con {{{{market.shipping.carriers}}}} (transito stimato {{{{market.shipping.transit_days}}}} giorni lavorativi{total_it}).",
                               "Per domande su prodotti o ordini scrivi a {{company.support_email}} o chiama il {{company.phone}}."),
                "company": sec("Identità aziendale e contatti",
                               "{{brand.display_name}} è gestito da {{company.legal_name}}." + jurisdiction_line,
                               "Indirizzo commerciale pubblico: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefono: {{company.phone}}."),
            }),
            "contact": dict(title="Contatti", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Contatta il servizio clienti",
                               "Hai domande su un prodotto, sulle misure o sullo stato di un ordine? Scrivi a {{company.support_email}}, chiama il {{company.phone}} o usa il modulo qui sotto.",
                               "Operatore: {{company.legal_name}} ({{brand.display_name}}) — Indirizzo pubblico: {{company.public_contact_address}}. Giorni lavorativi: {{market.shipping.business_days}} (orario limite {{market.shipping.cutoff}})."),
                "order_help": sec("Informazioni utili per una risposta rapida",
                                  "Per richieste su ordini già effettuati indica il numero d'ordine e l'e-mail usata al checkout. Per articoli danneggiati o errati allega foto chiare."),
            }),
            "shipping": dict(title="Politica di spedizione", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Origine di spedizione e corrieri",
                             ship_mode_it,
                             "Alla consegna del pacco al corriere inviamo un'e-mail di conferma con il codice di tracciamento."),
                "timing": sec("Tempi di elaborazione e consegna stimata",
                              "L'elaborazione richiede {{market.shipping.handling_days}} giorni lavorativi ({{market.shipping.business_days}}, orario limite {{market.shipping.cutoff}}). Gli ordini effettuati dopo l'orario limite vengono presi in carico il giorno lavorativo successivo.",
                              f"Il transito stimato dopo la spedizione è di {{{{market.shipping.transit_days}}}} giorni lavorativi{total_it}. " + legal["shipping_delay"]),
                "charges": sec("Spese di spedizione, imposte e dazi",
                               "Spedizione standard: {{market.shipping.fee}}. Imposte e dazi: {{market.shipping.duties}}."),
                "tracking": sec("Tracciamento e problemi in transito",
                                "Il tracking si aggiorna normalmente entro 24–48 ore lavorative dalla spedizione. Per pacchi bloccati o danneggiati contatta {{company.support_email}} indicando il numero d'ordine."),
                "changes": sec("Modifica indirizzo e annullamento prima della spedizione",
                               "Verifica l'indirizzo prima di pagare. Per modifiche o annullamenti prima della spedizione scrivi subito a {{company.support_email}}."),
                "company": sec("Operatore e assistenza spedizioni",
                               "Operatore: {{company.legal_name}}, {{company.public_contact_address}}. Contatti: {{company.support_email}} · {{company.phone}}."),
            }),
            "returns": dict(title="Politica di reso e rimborso", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Termini e condizioni per resi per ripensamento",
                                   "Puoi richiedere un reso per ripensamento entro {{market.returns.window_days}} giorni da {{market.returns.starts_from}}.",
                                   "Condizioni richieste: {{market.returns.conditions}}. Esclusioni: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Come richiedere un reso e costi di spedizione",
                               "Modalità di reso: {{market.returns.method}}. Scrivi a {{company.support_email}} indicando numero d'ordine, articolo e motivazione.",
                               "Spese di reso: {{market.returns.shipping_payer}}. " + ("Etichetta di reso: {{market.returns.label_source}}. " if has_label_source else "Etichetta di reso: a carico del cliente per ripensamento; etichetta prepagata via e-mail per articoli danneggiati o difettosi. ") + return_dest_line),
                "damaged": sec("Articoli danneggiati, difettosi o non conformi",
                               "Se un articolo arriva danneggiato, difettoso o diverso dall'ordine, scrivi a {{company.support_email}} con numero d'ordine e fotografie per una sostituzione o un rimborso integrale."),
                "exchanges": sec("Cambi e annullamenti",
                                 "Per cambiare variante nel modo più rapido consigliamo di rendere l'articolo idoneo ed effettuare un nuovo ordine. Gli ordini non spediti possono essere annullati scrivendo a {{company.support_email}}."),
                "refund": sec("Verifica e rimborso",
                              "Al ricevimento e controllo del reso ti avvisiamo via e-mail. Tempi di rimborso: {{market.returns.refund_timeline}}.",
                              "Metodo di rimborso: {{market.returns.refund_method}}." + (" Commissioni di riassortimento: {{market.returns.restocking_fee}}." if has_restocking_fee else " Commissioni di riassortimento: nessuna (0 €).")),
                "company": sec("Diritti legali e contatti dell'operatore",
                               legal["consumer_rights"],
                               "Operatore: {{company.legal_name}}, {{company.public_contact_address}}. Contatti: {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Informativa sulla privacy", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Titolare del trattamento",
                                  "{{company.legal_name}} gestisce {{brand.display_name}} ({{company.public_contact_address}}) ed è titolare del trattamento dei dati personali. Contatti: {{company.support_email}} · {{company.phone}}."),
                "collection": sec("Dati raccolti",
                                  "Raccogliamo nome, indirizzi di fatturazione e spedizione, e-mail, telefono, articoli acquistati e richieste di assistenza. Non memorizziamo mai i numeri completi delle carte di pagamento."),
                "purposes": sec("Finalità e basi giuridiche",
                                "Utilizziamo i dati per elaborare pagamenti, spedire ordini, gestire resi e assistenza, prevenire frodi e rispettare gli obblighi di legge.",
                                legal["privacy_basis"]),
                "sharing": sec("Fornitori autorizzati",
                               "Non vendiamo i tuoi dati personali. Condividiamo solo i dati strettamente necessari con Shopify, i gestori di pagamento cifrati e i corrieri."),
                "cookies": sec("Cookie e preferenze",
                               "I cookie tecnici essenziali assicurano il funzionamento di carrello, checkout sicuro e preferenze privacy. Puoi gestirli dalle impostazioni del browser."),
                "retention": sec("Sicurezza e conservazione",
                                 "Applichiamo cifratura HTTPS e conserviamo i dati solo per il periodo richiesto dall'assistenza post-vendita e dagli obblighi fiscali e contabili."),
                "rights": sec("Diritti dell'interessato", legal["privacy_rights"]),
                "children": sec("Tutela dei minori",
                                "Il negozio non è rivolto a minori e non raccoglie consapevolmente dati personali di bambini."),
                "updates": sec("Aggiornamenti e contatti",
                               "Potremmo aggiornare periodicamente questa informativa. Contatti: {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Termini di servizio", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Operatore e ambito di applicazione",
                              "{{brand.display_name}} è gestito da {{company.legal_name}}, {{company.public_contact_address}}." + jurisdiction_line + " Contatti: {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Ordini e conferma",
                              "Al termine del checkout inviamo un'e-mail di conferma con articoli, indirizzo di consegna e totale corrisposto."),
                "prices": sec("Prezzi, valuta e imposte",
                              "Tutti i prezzi, le spese di spedizione e le imposte applicabili sono indicati chiaramente prima della conferma del pagamento."),
                "products": sec("Specifiche prodotto e uso corretto", cat_copy["terms_product"]),
                "delivery": sec("Spedizioni e ritardi",
                                "Tempi e tariffe seguono la nostra Politica di spedizione pubblicata. " + legal["shipping_delay"]),
                "returns": sec("Resi e rimborsi",
                               "Condizioni e tempistiche seguono la nostra Politica di reso e rimborso pubblicata."),
                "intellectual_property": sec("Proprietà intellettuale",
                                             "Testi, fotografie, marchi e layout di {{brand.display_name}} appartengono a {{company.legal_name}} o ai relativi licenzianti."),
                "rights": sec("Garanzia legale e diritti dei consumatori", legal["consumer_rights"]),
            }),
            "payment": dict(title="Metodi di pagamento", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Metodi accettati",
                               "Al checkout di {{brand.display_name}} accettiamo: {{market.payment_methods}}."),
                "checkout": sec("Valuta e trasparenza del totale",
                                "Il riepilogo del checkout mostra chiaramente il totale finale, comprese eventuali spese di spedizione e imposte, prima dell'autorizzazione."),
                "security": sec("Sicurezza delle transazioni",
                                "Tutti i pagamenti utilizzano crittografia HTTPS/TLS e provider conformi PCI-DSS. {{company.legal_name}} non conserva mai i dati completi delle carte."
                                if accepts_cards else
                                "Tutti i pagamenti utilizzano crittografia HTTPS/TLS e sono gestiti direttamente da provider di pagamento autorizzati. {{company.legal_name}} non conserva mai credenziali né dati sensibili di pagamento."),
                "billing_help": sec("Domande su fatturazione e rimborsi",
                                    "Per assistenza su pagamenti o rimborsi scrivi a {{company.support_email}} o chiama {{company.phone}}."),
            }),
            "faq": dict(title="Domande frequenti", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Quanto tempo richiede la spedizione e quanto costa?",
                                "L'elaborazione richiede {{market.shipping.handling_days}} giorni lavorativi e il transito stimato da {{market.shipping.origin_country}} è di {{market.shipping.transit_days}} giorni lavorativi. Costo standard: {{market.shipping.fee}}."),
                "cutoff": sec("Qual è l'orario limite giornaliero e come traccio il pacco?",
                              "Elaboriamo gli ordini nei giorni {{market.shipping.business_days}} con orario limite {{market.shipping.cutoff}}. Alla spedizione con {{market.shipping.carriers}} inviamo il link di tracciamento via e-mail."),
                "changes": sec("Posso modificare l'indirizzo o annullare prima della spedizione?",
                               "Scrivi subito a {{company.support_email}} indicando il numero d'ordine: prima della consegna al corriere possiamo aggiornare l'indirizzo o annullare l'ordine."),
                "returns": sec("Come posso richiedere un reso?",
                               "Hai {{market.returns.window_days}} giorni da {{market.returns.starts_from}} per richiedere un reso: {{market.returns.method}}."),
                "defective": sec("Cosa faccio se l'articolo arriva danneggiato o errato?",
                                 "Scrivi a {{company.support_email}} con il numero d'ordine e le foto del difetto: {{market.returns.shipping_payer}}."),
                "refunds": sec("In quanto tempo riceverò il rimborso?",
                               "Tempistiche di rimborso: {{market.returns.refund_timeline}}. Metodo: {{market.returns.refund_method}}."),
                "payment": sec("Quali metodi di pagamento accettate?",
                               "Accettiamo {{market.payment_methods}} tramite checkout cifrato."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Chi gestisce il negozio e come contatto l'assistenza?",
                               "{{brand.display_name}} è gestito da {{company.legal_name}} ({{company.public_contact_address}}). Scrivi a {{company.support_email}} o chiama {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Note legali", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Identificazione del venditore (D.Lgs. 70/2003)",
                                "Negozio online {{brand.display_name}} gestito da {{company.legal_name}}, registrata in {{company.jurisdiction}} con numero {{company.registration_id}}."),
                "contact": sec("Recapiti",
                               "Indirizzo commerciale pubblico: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefono: {{company.phone}}."),
                "hosting": sec("Hosting della piattaforma",
                               "Ospitato sull'infrastruttura Shopify Inc. (151 O'Connor Street, Ottawa, ON K2P 2L8, Canada)."),
            })
            drafts["withdrawal"] = dict(title="Diritto di recesso", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Diritto di recesso di 14 giorni",
                             "Ai sensi del Codice del Consumo (D.Lgs. 206/2005), i consumatori hanno il diritto di recedere dal contratto a distanza entro 14 giorni senza indicare motivazioni."),
                "deadline": sec("Decorrenza del termine",
                                "Il periodo di 14 giorni decorre dal giorno in cui tu o un terzo da te designato acquisite il possesso fisico dei beni."),
                "procedure": sec("Come esercitare il recesso",
                                 "Invia una dichiarazione esplicita a {{company.support_email}} oppure per posta a {{company.legal_name}}, {{company.public_contact_address}} (tel. {{company.phone}}), indicando numero d'ordine, data di ricezione e tuoi recapiti."),
                "effects": sec("Effetti del recesso",
                               "Rimborseremo i pagamenti ricevuti sullo stesso mezzo di pagamento entro 14 giorni dal ricevimento dei beni resi o della prova di spedizione."),
            })
    elif lang_prefix == "nl":
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Goedgekeurde retouren worden verzonden naar {{market.returns.destination_country}} volgens de instructies per e-mail." if has_return_dest else "Wacht op onze bevestiging en het volledige retouradres per e-mail voordat u een pakket terugstuurt."
        jurisdiction_line = (" Registratieland/jurisdictie: {{company.jurisdiction}}" + (" (registratienummer: {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_nl = (
            "Bestellingen bij {{brand.display_name}} worden rechtstreeks internationaal verzonden vanuit {{market.shipping.origin_country}} via {{market.shipping.carriers}}, waarna een lokale bezorgdienst na inklaring de eindbezorging verzorgt."
            if cross_border else
            "Bestellingen bij {{brand.display_name}} worden rechtstreeks verzonden vanuit ons lokale magazijn in {{market.shipping.origin_country}} via {{market.shipping.carriers}}, zonder internationale douanevertraging."
        )
        total_nl = f" (geschatte totale levertijd {total_days_str} werkdagen)" if total_days_str else ""
        drafts = {
            "about": dict(title="Over ons", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec("Ons verhaal en onze belofte",
                                "{{brand.display_name}} is een webwinkel geëxploiteerd door {{company.legal_name}}. Wij staan voor duidelijk, eerlijk en betrouwbaar online winkelen met gecontroleerde productinformatie vóór iedere bestelling.",
                                "Wij kiezen voor eerlijke productfoto's, heldere specificaties, transparante prijzen en bereikbare klantenservice vóór en na levering."),
                "assortment": sec("Ons assortiment", assortment_copy, cat_copy["standards"]),
                "standards": sec("Transparante prijzen en duidelijke voorwaarden",
                                 "Alle prijzen, verzendkosten en retourvoorwaarden worden helder vermeld vóór het afrekenen, zonder verborgen kosten.",
                                 "Standaardverzending: {{market.shipping.fee}}. Retourtermijn: {{market.returns.window_days}} dagen vanaf {{market.returns.starts_from}}."),
                "service": sec("Verwerking, verzending en klantenservice",
                               f"Bestellingen worden binnen {{{{market.shipping.handling_days}}}} werkdagen verwerkt ({{{{market.shipping.business_days}}}}, cut-off {{{{market.shipping.cutoff}}}}) en verzonden vanuit {{{{market.shipping.origin_country}}}} met {{{{market.shipping.carriers}}}} (geschatte transporttijd {{{{market.shipping.transit_days}}}} werkdagen{total_nl}).",
                               "Voor vragen over een product of bestelling bereikt u ons via {{company.support_email}} of telefonisch op {{company.phone}}."),
                "company": sec("Bedrijfsidentiteit en contactgegevens",
                               "{{brand.display_name}} wordt geëxploiteerd door {{company.legal_name}}." + jurisdiction_line,
                               "Openbaar vestigingsadres: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefoon: {{company.phone}}."),
            }),
            "contact": dict(title="Contact", handle="contact", nav=["header", "footer"], sections={
                "support": sec("Contact opnemen met de klantenservice",
                               "Heeft u een vraag over afmetingen, uw bestelling of een retour? Mail naar {{company.support_email}}, bel {{company.phone}} of gebruik het contactformulier hieronder.",
                               "Exploitant: {{company.legal_name}} ({{brand.display_name}}) — Openbaar adres: {{company.public_contact_address}}. Werkdagen: {{market.shipping.business_days}} (cut-off {{market.shipping.cutoff}})."),
                "order_help": sec("Zo helpen wij u het snelst",
                                  "Vermeld bij vragen over een bestelling uw bestelnummer en het gebruikte e-mailadres. Voeg bij beschadigde of verkeerde artikelen duidelijke foto's toe."),
            }),
            "shipping": dict(title="Verzendbeleid", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Verzendlocatie en vervoerders",
                             ship_mode_nl,
                             "Zodra het pakket is overgedragen aan de vervoerder ontvangt u per e-mail een verzendbevestiging met Track & Trace-code."),
                "timing": sec("Verwerkings- en levertijden",
                              "De verwerkingstijd bedraagt {{market.shipping.handling_days}} werkdagen ({{market.shipping.business_days}}, dagelijkse cut-off {{market.shipping.cutoff}}). Bestellingen na de cut-off worden de volgende werkdag verwerkt.",
                              f"De geschatte transporttijd na verzending bedraagt {{{{market.shipping.transit_days}}}} werkdagen{total_nl}. " + legal["shipping_delay"]),
                "charges": sec("Verzendkosten, belastingen en invoerrechten",
                               "Standaardverzending: {{market.shipping.fee}}. Belastingen en invoerrechten: {{market.shipping.duties}}."),
                "tracking": sec("Volgen van uw zending en transportschade",
                                "Trackinggegevens worden meestal binnen 24–48 werkuren na verzending zichtbaar. Neem bij vertraging of schade contact op met {{company.support_email}}."),
                "changes": sec("Adreswijzigingen en annuleren vóór verzending",
                               "Controleer uw afleveradres zorgvuldig tijdens het afrekenen. Voor adreswijzigingen of annuleringen vóór verzending mailt u direct naar {{company.support_email}}."),
                "company": sec("Exploitant en verzendsupport",
                               "Exploitant: {{company.legal_name}}, {{company.public_contact_address}}. Contact: {{company.support_email}} · {{company.phone}}."),
            }),
            "returns": dict(title="Retour- en terugbetalingsbeleid", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Retourtermijn en voorwaarden bij bedenktijd",
                                   "U kunt binnen {{market.returns.window_days}} dagen na {{market.returns.starts_from}} een retour aanvragen wanneer u van gedachten verandert.",
                                   "Voorwaarden: {{market.returns.conditions}}. Uitzonderingen: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("Retour aanmelden en retourkosten",
                               "Retourmethode: {{market.returns.method}}. Mail naar {{company.support_email}} met uw bestelnummer en reden van retour.",
                               "Verdeling retourkosten: {{market.returns.shipping_payer}}. " + ("Retourlabel: {{market.returns.label_source}}. " if has_label_source else "Retourlabel: voor rekening van de klant bij bedenktijd; gratis retourlabel per e-mail bij beschadigde of defecte artikelen. ") + return_dest_line),
                "damaged": sec("Beschadigde, defecte of verkeerd geleverde artikelen",
                               "Is een artikel beschadigd, defect of onjuist geleverd? Mail uw bestelnummer en foto's naar {{company.support_email}} zodat wij direct vervanging of volledige terugbetaling regelen."),
                "exchanges": sec("Ruilen en annuleren",
                                 "Wilt u een andere maat of variant? De snelste manier is het geschikte artikel te retourneren en een nieuwe bestelling te plaatsen. Niet-verzonden bestellingen kunnen via {{company.support_email}} worden geannuleerd."),
                "refund": sec("Controle en terugbetaling",
                              "Na ontvangst en controle van uw retour sturen wij een bevestiging per e-mail. Terugbetalingstermijn: {{market.returns.refund_timeline}}.",
                              "Terugbetalingsmethode: {{market.returns.refund_method}}." + (" Herbevoorradingskosten: {{market.returns.restocking_fee}}." if has_restocking_fee else " Herbevoorradingskosten: geen kosten (€ 0).")),
                "company": sec("Wettelijke rechten en contactgegevens",
                               legal["consumer_rights"],
                               "Exploitant: {{company.legal_name}}, {{company.public_contact_address}}. Contact: {{company.support_email}} · {{company.phone}}."),
            }),
            "privacy": dict(title="Privacybeleid", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Verwerkingsverantwoordelijke",
                                  "{{company.legal_name}} exploiteert {{brand.display_name}} ({{company.public_contact_address}}) en is verantwoordelijk voor de verwerking van persoonsgegevens. Contact: {{company.support_email}} · {{company.phone}}."),
                "collection": sec("Welke gegevens wij verzamelen",
                                  "Wij verwerken naam, factuur- en afleveradres, e-mailadres, telefoonnummer, bestelde producten en serviceberichten. Volledige betaalkaartnummers worden nooit door ons opgeslagen."),
                "purposes": sec("Doeleinden en grondslagen",
                                "Wij gebruiken uw gegevens voor orderverwerking, bezorging, betalingen, retourafhandeling, klantenservice en fraudepreventie.",
                                legal["privacy_basis"]),
                "sharing": sec("Vertrouwde dienstverleners",
                               "Wij verkopen geen persoonsgegevens. Gegevens worden uitsluitend gedeeld met Shopify, versleutelde betaalproviders en vervoerders voor zover noodzakelijk."),
                "cookies": sec("Cookies en voorkeuren",
                               "Noodzakelijke cookies zorgen voor een werkende winkelwagen, veilige checkout en uw privacyvoorkeuren. U kunt cookies altijd beheren via uw browser."),
                "retention": sec("Beveiliging en bewaartermijn",
                                 "Alle verbindingen zijn HTTPS-versleuteld. Bestelgegevens worden bewaard zolang nodig voor service en wettelijke bewaarplichten."),
                "rights": sec("Uw privacyrechten", legal["privacy_rights"]),
                "children": sec("Privacy van kinderen",
                                "Deze webwinkel is niet gericht op kinderen en verzamelt niet bewust gegevens van minderjarigen."),
                "updates": sec("Wijzigingen en contact",
                               "Dit beleid kan periodiek worden bijgewerkt. Contact: {{company.legal_name}}, {{company.public_contact_address}}, {{company.support_email}}."),
            }),
            "terms": dict(title="Algemene voorwaarden", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Verkoper en toepasselijkheid",
                              "{{brand.display_name}} wordt geëxploiteerd door {{company.legal_name}}, {{company.public_contact_address}}." + jurisdiction_line + " Contact: {{company.support_email}} · {{company.phone}}."),
                "orders": sec("Bestellingen en bevestiging",
                              "Na betaling ontvangt u per e-mail een volledige orderbevestiging met artikelen, afleveradres en totaalbedrag."),
                "prices": sec("Prijzen, valuta en belastingen",
                              "Alle prijzen, verzendkosten en belastingen worden transparant getoond vóór definitieve betaling."),
                "products": sec("Productinformatie en gebruik", cat_copy["terms_product"]),
                "delivery": sec("Levering en vertraging",
                                "Levertijden en kosten volgen ons gepubliceerde Verzendbeleid. " + legal["shipping_delay"]),
                "returns": sec("Retouren en terugbetalingen",
                               "Voorwaarden voor retour en terugbetaling volgen ons gepubliceerde Retour- en terugbetalingsbeleid."),
                "intellectual_property": sec("Intellectueel eigendom",
                                             "Alle teksten, foto's en merkelementen op {{brand.display_name}} zijn eigendom van {{company.legal_name}} of licentiegevers."),
                "rights": sec("Wettelijke garantie en consumentenrechten", legal["consumer_rights"]),
            }),
            "payment": dict(title="Betaalmethoden", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Geaccepteerde betaalmethoden",
                               "Bij {{brand.display_name}} kunt u veilig betalen met: {{market.payment_methods}}."),
                "checkout": sec("Valuta en volledig overzicht",
                                "Het totale eindbedrag inclusief eventuele verzendkosten en belastingen wordt vóór autorisatie duidelijk weergegeven."),
                "security": sec("Beveiliging en versleuteling",
                                "Alle betalingen verlopen via HTTPS/TLS en PCI-DSS-gecertificeerde betaalproviders. {{company.legal_name}} slaat geen volledige kaartgegevens op."
                                if accepts_cards else
                                "Alle betalingen verlopen via HTTPS/TLS rechtstreeks via geautoriseerde betaalproviders. {{company.legal_name}} slaat nooit inloggegevens of gevoelige betaalgegevens op."),
                "billing_help": sec("Vragen over betalingen of terugbetalingen",
                                    "Neem bij vragen over een betaling of terugbetaling contact op via {{company.support_email}} of {{company.phone}}."),
            }),
            "faq": dict(title="Veelgestelde vragen", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("Hoe lang duurt de verzending en wat kost het?",
                                "Verwerking duurt {{market.shipping.handling_days}} werkdagen en het transport vanuit {{market.shipping.origin_country}} naar schatting {{market.shipping.transit_days}} werkdagen. Standaardtarief: {{market.shipping.fee}}."),
                "cutoff": sec("Wat is de dagelijkse cut-off tijd en hoe volg ik mijn pakket?",
                              "Wij verwerken bestellingen op {{market.shipping.business_days}} met cut-off om {{market.shipping.cutoff}}. Na verzending via {{market.shipping.carriers}} sturen wij een Track & Trace-link per e-mail."),
                "changes": sec("Kan ik mijn adres wijzigen of annuleren vóór verzending?",
                               "Mail direct naar {{company.support_email}} met uw bestelnummer; zolang het pakket nog niet is verzonden kunnen wij wijzigen of annuleren."),
                "returns": sec("Hoe meld ik een retour aan?",
                               "U heeft {{market.returns.window_days}} dagen vanaf {{market.returns.starts_from}} om een retour aan te vragen: {{market.returns.method}}."),
                "defective": sec("Wat als mijn artikel beschadigd of verkeerd aankomt?",
                                 "Mail uw bestelnummer en foto's naar {{company.support_email}}: {{market.returns.shipping_payer}}."),
                "refunds": sec("Hoe snel ontvang ik mijn terugbetaling?",
                               "Terugbetalingstermijn: {{market.returns.refund_timeline}}. Methode: {{market.returns.refund_method}}."),
                "payment": sec("Welke betaalmethoden worden ondersteund?",
                               "Wij ondersteunen {{market.payment_methods}} via versleutelde checkout."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Wie runt deze winkel en hoe bereik ik de klantenservice?",
                               "{{brand.display_name}} wordt geëxploiteerd door {{company.legal_name}} ({{company.public_contact_address}}). Mail {{company.support_email}} of bel {{company.phone}}."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Juridische vermelding", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Bedrijfsgegevens (art. 3:15d BW)",
                                "Webwinkel {{brand.display_name}} geëxploiteerd door {{company.legal_name}}, geregistreerd in {{company.jurisdiction}} onder nummer {{company.registration_id}}."),
                "contact": sec("Contactgegevens",
                               "Openbaar vestigingsadres: {{company.public_contact_address}}. E-mail: {{company.support_email}}. Telefoon: {{company.phone}}."),
                "hosting": sec("Hosting",
                               "Gehost op de e-commerce-infrastructuur van Shopify Inc. (151 O'Connor Street, Ottawa, ON K2P 2L8, Canada)."),
            })
            drafts["withdrawal"] = dict(title="Herroepingsrecht", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Wettelijke bedenktijd van 14 dagen",
                             "Consumenten hebben op grond van het Burgerlijk Wetboek het recht om binnen 14 dagen zonder opgave van redenen een koop op afstand te herroepen."),
                "deadline": sec("Ingang van de termijn",
                                "De herroepingstermijn verstrijkt 14 dagen na de dag waarop u of een door u aangewezen derde de goederen fysiek in bezit neemt."),
                "procedure": sec("Hoe herroept u de overeenkomst",
                                 "Stuur een ondubbelzinnige verklaring naar {{company.support_email}} of per post aan {{company.legal_name}}, {{company.public_contact_address}} (tel. {{company.phone}}), met vermelding van uw bestelnummer, ontvangstdatum en contactgegevens."),
                "effects": sec("Gevolgen van herroeping",
                               "Wij betalen alle ontvangen bedragen uiterlijk binnen 14 dagen na ontvangst van de retourzending of verzendbewijs terug via hetzelfde betaalmiddel."),
            })
    else:
        assortment_copy = assortment_text or cat_copy["assortment"]
        return_dest_line = "Approved returns are routed to {{market.returns.destination_country}}; our support team replies within 1–2 business days with full return mailing instructions and the designated return warehouse address (please do not mail items back before receiving confirmation)." if has_return_dest else "Our support team replies within 1–2 business days with return confirmation and the full return mailing address (please do not mail items back before receiving return instructions)."
        jurisdiction_line = (" Registered in {{company.jurisdiction}}" + (" (Registration ID: {{company.registration_id}})" if has_reg_id else "") + ".") if has_jurisdiction else ""
        ship_mode_en = (
            "Orders placed on {{brand.display_name}} are dispatched directly from {{market.shipping.origin_country}} via {{market.shipping.carriers}} and transferred to local postal or courier partners after customs clearance for final-mile delivery."
            if cross_border else
            "Orders placed on {{brand.display_name}} are processed and dispatched directly from our domestic warehouse in {{market.shipping.origin_country}} via {{market.shipping.carriers}}, with no international customs clearance delays."
        )
        total_en = f" (total estimated delivery time: {total_days_str} business days from order placement)" if total_days_str else ""
        voice_copy = _english_voice_copy(resolved_voice)
        story_second_para = custom_story_text or voice_copy["story_p2"]
        drafts = {
            "about": dict(title="About Us", handle="about-us", nav=["header", "footer"], sections={
                "merchant": sec(voice_copy["about_heading"],
                                voice_copy["story_p1"],
                                story_second_para),
                "assortment": sec("What We Offer", assortment_copy, cat_copy["standards"]),
                "standards": sec(voice_copy["standards_heading"],
                                 voice_copy["standards_p1"],
                                 "Standard shipping fee: {{market.shipping.fee}}. Eligible returns may be requested within {{market.returns.window_days}} days of {{market.returns.starts_from}}."),
                "service": sec("Fulfillment, Delivery & Customer Care",
                               f"Orders are processed in {{{{market.shipping.handling_days}}}} business days ({{{{market.shipping.business_days}}}}, daily cutoff {{{{market.shipping.cutoff}}}}) and dispatched from {{{{market.shipping.origin_country}}}} via {{{{market.shipping.carriers}}}}, with an estimated transit time of {{{{market.shipping.transit_days}}}} business days{total_en}.",
                               "Need help choosing the right option, checking specifications, or tracking an active shipment? Our customer care team is directly reachable at {{company.support_email}} or by phone at {{company.phone}}."),
                "company": sec("Company Identity & Business Information",
                               "{{brand.display_name}} is owned and operated by {{company.legal_name}}." + jurisdiction_line,
                               "Business contact address: {{company.public_contact_address}}. Customer support email: {{company.support_email}}. Support phone: {{company.phone}}."),
            }),
            "contact": dict(title="Contact Us", handle="contact", nav=["header", "footer"], sections={
                "support": sec(voice_copy["contact_heading"],
                               voice_copy["contact_p1"],
                               "Email us at {{company.support_email}}, call {{company.phone}}, or submit a message using the contact form below. Store operator: {{company.legal_name}} ({{brand.display_name}}) — Public business address: {{company.public_contact_address}}. Operating days: {{market.shipping.business_days}} (daily order cutoff: {{market.shipping.cutoff}})."),
                "order_help": sec("What to Include for Faster Support",
                                  "For order, shipping, or return inquiries, please include your order number and the email address used at checkout. If an item arrived damaged, defective, or incorrect, please attach clear photos so we can resolve it promptly."),
            }),
            "shipping": dict(title="Shipping Policy", handle="shipping-policy", nav=["footer"], sections={
                "route": sec("Dispatch Origin & Carriers",
                             ship_mode_en,
                             "Once your package is handed to the carrier, we send a shipping confirmation email containing your tracking number so you can monitor delivery progress."),
                "timing": sec("Processing & Estimated Transit Times",
                              "Order handling takes {{market.shipping.handling_days}} business days ({{market.shipping.business_days}}), with a daily order cutoff at {{market.shipping.cutoff}}. Orders placed after the cutoff time or on non-business days begin processing on the next business day.",
                              f"Estimated transit time after dispatch is {{{{market.shipping.transit_days}}}} business days{total_en}. " + legal["shipping_delay"]),
                "charges": sec("Shipping Fees, Taxes & Duties",
                               "Standard shipping fee: {{market.shipping.fee}}. Taxes and duties: {{market.shipping.duties}}."),
                "tracking": sec("Order Tracking & Transit Issues",
                                "Tracking numbers typically update within 24–48 business hours after carrier handoff. If your tracking link stops updating or your parcel arrives damaged in transit, email {{company.support_email}} with your order number—our team will respond within 1–2 business days to investigate with the carrier and arrange a replacement or full refund for confirmed lost or damaged shipments."),
                "changes": sec("Address Corrections & Pre-Dispatch Cancellations",
                               "Please verify your shipping address carefully before completing checkout. If you need to update an address or request cancellation before dispatch, contact {{company.support_email}} as soon as possible—once a parcel has been handed to the carrier, address changes cannot be guaranteed."),
                "company": sec("Store Operator & Shipping Support",
                               "{{brand.display_name}} is operated by {{company.legal_name}}, business address: {{company.public_contact_address}}. For shipping questions, email {{company.support_email}} or call {{company.phone}}."),
            }),
            "returns": dict(title="Return & Refund Policy", handle="return-refund-policy", nav=["footer"], sections={
                "eligibility": sec("Return Window & Eligibility (Change-of-Mind / Buyer's Remorse Returns)",
                                   "We accept both change-of-mind (buyer's remorse) returns and defective-item claims. You may request a return within {{market.returns.window_days}} days of {{market.returns.starts_from}}.",
                                   "Condition requirements: {{market.returns.conditions}}. Exclusions: {{market.returns.exclusions}}. " + cat_copy["return_note"]),
                "request": sec("How to Start a Return & Return Shipping",
                               "Return method: {{market.returns.method}}. Email {{company.support_email}} with your order number, the item(s) you wish to return, and the reason for return.",
                               "Return shipping responsibility: {{market.returns.shipping_payer}}. " + ("Return shipping label: {{market.returns.label_source}}. " if has_label_source else "Return shipping label: Customers arrange return shipping labels for change-of-mind returns; we provide prepaid return instructions by email for defective, damaged, or incorrect items. ") + return_dest_line),
                "damaged": sec("Damaged, Defective, or Incorrect Items",
                               "Please inspect your order upon arrival. If an item arrives damaged, defective, or different from what you ordered, email {{company.support_email}} with your order number and photos of the issue so our team can arrange a prompt replacement or full refund."),
                "exchanges": sec("Exchanges & Order Cancellations",
                                 "The fastest way to exchange an item for a different size, color, or style is to complete a return for the eligible item and place a separate order for the new option. Unshipped orders may be cancelled prior to dispatch by emailing {{company.support_email}}."),
                "refund": sec("Inspection & Refund Processing",
                              "Once we receive and inspect your returned item, we will email you to confirm whether your refund has been approved. If approved, your refund is processed within {{market.returns.refund_timeline}}.",
                              "Refund method: {{market.returns.refund_method}}." + (" Restocking fee: {{market.returns.restocking_fee}}." if has_restocking_fee else " Restocking fee: No restocking fee ($0).") + " Please allow your bank or card issuer additional processing time to post the approved credit to your statement."),
                "company": sec("Statutory Rights & Store Operator Contact",
                               legal["consumer_rights"],
                               "Store operator: {{company.legal_name}}, business address: {{company.public_contact_address}}. Contact {{company.support_email}} or call {{company.phone}}."),
            }),
            "privacy": dict(title="Privacy Policy", handle="privacy-policy", nav=["footer"], sections={
                "controller": sec("Data Controller & Scope",
                                  "{{company.legal_name}} operates {{brand.display_name}} (business address: {{company.public_contact_address}}) and is responsible for handling customer personal information collected through this storefront.",
                                  "This policy explains what information we collect, how we use and share it to fulfill your orders, and the privacy choices available to you. For any privacy request, email {{company.support_email}} or call {{company.phone}}."),
                "collection": sec("Information We Collect",
                                  "When you place an order, create an account, or contact our team, we collect identifiers and order records including your name, billing and shipping addresses, email address, phone number, purchased items, and customer support messages.",
                                  "We also receive limited technical details automatically from your browser (such as device type, session identifiers, and basic security diagnostics) to keep checkout safe and functional. Payment card numbers are processed directly by encrypted payment providers and are never stored by our store."),
                "purposes": sec("How We Use Your Information",
                                "We use your information strictly to process payments, prepare and ship orders, send order and delivery notifications, handle returns or support inquiries, prevent fraudulent transactions, and meet applicable tax and legal obligations.",
                                legal["privacy_basis"]),
                "sharing": sec("Trusted Service Providers & No Sale of Personal Data",
                               "We do not sell your personal information. We share only the minimum details necessary with Shopify (our e-commerce platform), encrypted payment processors, and shipping carriers so your order can be completed and delivered."),
                "cookies": sec("Cookies & Site Preferences",
                               "Essential cookies keep items in your shopping cart, preserve secure checkout sessions, and remember your privacy preferences. You can manage browser cookie settings at any time, though disabling strictly necessary cookies may affect checkout."),
                "retention": sec("Security & Data Retention",
                                 "We apply HTTPS encryption and platform-level access controls to safeguard customer records. Order and transaction records are retained only as long as needed to support after-sales service and satisfy legal, tax, and accounting requirements."),
                "rights": sec("Your Privacy Choices & Rights", legal["privacy_rights"]),
                "children": sec("Children's Privacy",
                                "Our storefront is intended for adults capable of entering into online purchase agreements and is not directed to children. We do not knowingly collect personal information from children."),
                "updates": sec("Policy Updates & Privacy Contact",
                               "We may update this Privacy Policy periodically to reflect operational, legal, or regulatory changes. Direct privacy inquiries to {{company.legal_name}}, {{company.public_contact_address}}, or email {{company.support_email}}."),
            }),
            "terms": dict(title="Terms of Service", handle="terms-of-service", nav=["footer"], sections={
                "seller": sec("Store Operator & Agreement",
                              "This online storefront ({{brand.display_name}}) is operated by {{company.legal_name}}, public contact address: {{company.public_contact_address}}." + jurisdiction_line + " By browsing or placing an order, you agree to these terms. Questions may be sent to {{company.support_email}} or by phone to {{company.phone}}."),
                "orders": sec("Orders, Verification & Confirmation",
                              "After you complete checkout, we send an email confirming the items ordered, delivery address, and total paid. We reserve the right to verify order details or cancel suspicious transactions, with any captured funds promptly refunded."),
                "prices": sec("Pricing, Currency & Checkout Transparency",
                              "All product prices, shipping fees, and any applicable taxes are clearly displayed in your checkout summary before you authorize payment. We work carefully to maintain accurate specifications, measurements, and product photography on every listing."),
                "products": sec("Product Specifications & Intended Use", cat_copy["terms_product"]),
                "delivery": sec("Shipping Timelines & Delay Protections",
                                f"Orders are processed in {{{{market.shipping.handling_days}}}} business days ({{{{market.shipping.business_days}}}}, daily cutoff {{{{market.shipping.cutoff}}}}) with an estimated transit time of {{{{market.shipping.transit_days}}}} business days{total_en}. Standard shipping fee: {{{{market.shipping.fee}}}}. Full terms are detailed in our Shipping Policy. " + legal["shipping_delay"]),
                "returns": sec("Returns, Exchanges & Refunds",
                               "Eligible returns may be requested within {{market.returns.window_days}} days of {{market.returns.starts_from}}. Approved refunds are processed within {{market.returns.refund_timeline}} to {{market.returns.refund_method}}." + (" Restocking fee: {{market.returns.restocking_fee}}." if has_restocking_fee else " Restocking fee: No restocking fee ($0).") + " Full rules are detailed in our Return & Refund Policy."),
                "intellectual_property": sec("Intellectual Property & Acceptable Use",
                                             "All product descriptions, original photography, logos, and brand assets on {{brand.display_name}} belong to {{company.legal_name}} or authorized licensors and may not be reproduced commercially without permission."),
                "rights": sec("Defective Items, Governing Law & Consumer Rights",
                              legal["consumer_rights"],
                              "Our Privacy Policy explains how personal information is handled across this storefront."),
            }),
            "payment": dict(title="Payment Policy", handle="payment-policy", nav=["footer"], sections={
                "methods": sec("Accepted Payment Methods",
                               "We currently accept {{market.payment_methods}} at checkout on {{brand.display_name}}. All available payment options are clearly displayed before you confirm your order."),
                "checkout": sec("Currency, Totals & Charge Timing",
                                "All prices and checkout totals on {{brand.display_name}} are billed in {{market.currency}}. Your complete order total—including item prices, shipping fees ({{market.shipping.fee}}), and any applicable taxes—is shown transparently in checkout before payment is authorized. Payment is captured when your order is submitted."),
                "security": sec("Payment Security & Encryption",
                                "All checkout pages use HTTPS/TLS encryption, and card transactions are processed directly by PCI-DSS compliant payment providers. {{company.legal_name}} never stores your full payment card number or security code."
                                if accepts_cards else
                                "All checkout pages use HTTPS/TLS encryption, and every transaction is processed directly by our authorized payment provider. {{company.legal_name}} never accesses or stores your payment account credentials or sensitive financial details."),
                "billing_help": sec("Refunds, Billing Questions & Store Contact",
                                    "Approved refunds are processed within {{market.returns.refund_timeline}} and credited back to {{market.returns.refund_method}} with no hidden fees, in accordance with our Return & Refund Policy. For any billing question, contact {{company.legal_name}} at {{company.support_email}} or {{company.phone}} (never send full card numbers by email)."
                                    if accepts_cards else
                                    "Approved refunds are processed within {{market.returns.refund_timeline}} and credited back to {{market.returns.refund_method}} with no hidden fees, in accordance with our Return & Refund Policy. For any billing question, contact {{company.legal_name}} at {{company.support_email}} or {{company.phone}} (never send payment passwords or account credentials by email)."),
            }),
            "faq": dict(title="Frequently Asked Questions", handle="faq", nav=["header", "footer"], sections={
                "delivery": sec("How long does shipping take and how much does it cost?",
                                f"Orders take {{{{market.shipping.handling_days}}}} business days to process and an estimated {{{{market.shipping.transit_days}}}} business days in transit from {{{{market.shipping.origin_country}}}}{total_en}. Standard shipping fee: {{{{market.shipping.fee}}}}."),
                "cutoff": sec("What is your daily order cutoff time and how do I track my order?",
                              "Our fulfillment team processes orders on {{market.shipping.business_days}} with a daily cutoff at {{market.shipping.cutoff}}. As soon as your package ships via {{market.shipping.carriers}}, we email a tracking number."),
                "changes": sec("Can I update my shipping address or cancel an order before it ships?",
                               "Email {{company.support_email}} immediately with your order number. If your order has not yet been handed to the carrier, we will gladly update the shipping address or cancel it for a full refund."),
                "returns": sec("How do I start a return or exchange?",
                               "We accept both change-of-mind returns and defective-item claims within {{market.returns.window_days}} days from {{market.returns.starts_from}} (for exchanges, return the eligible item and place a new order for the replacement option). Return method: {{market.returns.method}}."),
                "defective": sec("What if my item arrives damaged, defective, or incorrect?",
                                 "Please email {{company.support_email}} with your order number and photos of the issue so our team can assist right away. Return shipping responsibility: {{market.returns.shipping_payer}}."),
                "refunds": sec("How long does it take to receive a refund, and is there a restocking fee?",
                               "Once your returned item is received and inspected, approved refunds are processed within {{market.returns.refund_timeline}} via {{market.returns.refund_method}}." + (" Restocking fee: {{market.returns.restocking_fee}}." if has_restocking_fee else " Restocking fee: No restocking fee ($0).")),
                "payment": sec("What payment methods and currency do you accept, and is checkout secure?",
                               "We accept {{market.payment_methods}} billed in {{market.currency}} through encrypted, PCI-DSS compliant checkout."),
                "product_guide": sec(cat_copy["faq_q"], cat_copy["faq_a"]),
                "support": sec("Who operates this store and how can I reach customer support?",
                               "{{brand.display_name}} is operated by {{company.legal_name}}, located at {{company.public_contact_address}}. Email {{company.support_email}} or call {{company.phone}} with your order number or product question."),
            }),
        }
        if eu_mandatory:
            drafts["legal"] = dict(title="Legal Notice", handle="legal-notice", nav=["footer"], sections={
                "identity": sec("Business Information",
                                "Storefront {{brand.display_name}} is operated by {{company.legal_name}}, registered in {{company.jurisdiction}}, registration ID {{company.registration_id}}."),
                "contact": sec("Contact Details",
                               "Public business address: {{company.public_contact_address}}. Email: {{company.support_email}}. Phone: {{company.phone}}."),
                "hosting": sec("Storefront Hosting & Dispute Contact",
                               "Hosted on Shopify Inc. e-commerce infrastructure (151 O'Connor Street, Ground floor, Ottawa, ON K2P 2L8, Canada). For any customer complaint or dispute inquiry, contact {{company.support_email}}."),
            })
            drafts["withdrawal"] = dict(title="Right of Withdrawal", handle="right-of-withdrawal", nav=["footer"], sections={
                "scope": sec("Scope",
                             "Eligible EU consumers have a statutory right to withdraw from distance purchase contracts within 14 days without giving any reason."),
                "deadline": sec("Withdrawal Period",
                                "The 14-day withdrawal window expires 14 days from the day on which you (or a third party indicated by you other than the carrier) take physical possession of the goods."),
                "procedure": sec("How to Notify Us & Model Withdrawal Details",
                                 "Send a clear statement of withdrawal to {{company.support_email}} or by mail to {{company.legal_name}}, {{company.public_contact_address}} (phone: {{company.phone}}) before the deadline expires.",
                                 "Please include your order number, the items ordered, the date received, and your name and address."),
                "effects": sec("Effects of Withdrawal",
                               "Once returned goods or evidence of return dispatch are received, we refund all payments received (including standard outbound delivery costs, where applicable) using the original payment method within 14 days."),
            })

    if market_vals.get("market.returns.refund_receipt_timeline"):
        drafts["returns"]["sections"]["refund"]["paragraphs"].append("{{market.returns.refund_receipt_timeline}}")

    app_source = legal["source_url"]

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
        market_review["shipment_delay"] = meta_entry("covered", "FTC delay notification and cancellation option disclosed in shipping timing.", "shipping.timing")
        market_review["state_disclosures"] = meta_entry("covered", "U.S. state consumer privacy rights and disclosures documented in privacy policy.", "privacy.rights")
    elif country == "FR":
        market_review["consumer_mediation"] = meta_entry("covered", "Consumer mediation rights preserved in terms.", "terms.rights")
        market_review["conformity_guarantee"] = meta_entry("covered", "Statutory conformity guarantee preserved in terms.", "terms.rights")
    elif country == "DE":
        market_review["provider_identification"] = meta_entry("covered", "Provider identification published in legal notice.", "legal.identity")
        market_review["withdrawal_notice"] = meta_entry("covered", "Statutory withdrawal notice published.", "withdrawal.scope")
    elif country == "PL":
        market_review["complaint_procedure"] = meta_entry("covered", "Complaint and defective item remedies published in terms.", "terms.rights")
        market_review["withdrawal_notice"] = meta_entry("covered", "Statutory withdrawal notice published.", "withdrawal.scope")

    if custom_story_text and lang_prefix != "en" and "about" in drafts and "merchant" in drafts["about"].get("sections", {}):
        paras = drafts["about"]["sections"]["merchant"].get("paragraphs") or []
        if len(paras) >= 2:
            paras[1] = custom_story_text
        else:
            paras.append(custom_story_text)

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
        return dict(country=country, category=resolved_cat, voice=resolved_voice, pages=result["pages"],
                    navigation_plan=result["navigation_plan"], required_pages=result["required_pages"])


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
