import copy
import hashlib
from html import unescape
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from urllib.parse import urlunsplit
from .storage import instant, now, public_url, dump

PLACEHOLDERS = re.compile(r"lorem ipsum|talk about your brand|example product title|"
    r"share information about your brand|your store name|pair text with an image to focus on your chosen", re.I)
POLICIES = {"about", "contact", "shipping", "returns", "privacy", "terms", "payment", "faq"}
FUNCTIONAL = {
    "identity": "商家主体与域名授权", "https": "HTTPS 与主域名跳转",
    "navigation": "导航、链接、政策入口与 404", "claims": "产品声明、旧品牌与社交标识",
    "local_law": "当地法律页面与类别要求", "mobile_menu": "移动菜单",
    "mobile_buy": "移动购买操作", "layout": "响应布局、图片、文字及对比度",
    "cart": "购物车变体及数量", "checkout": "结账至付款前的物流、税费及付款",
    "payment": "实际启用的收款方式", "seo": "Canonical、Sitemap 和索引",
    "collection": "分类入口、商品归属和实际在售商品卡片",
    "search": "按商品名称搜索并打开正确商品，检查无结果状态",
    "product_images": "实际变体图库、主图、清晰度及素材来源",
    "transaction_terms": "购买前可见的总价、税费、配送地、时效及跨境退货费用",
    "product_support": "商品页变体图片、关键信息和配送退货入口",
}
LIVE_STOREFRONT = {
    "homepage": "首页首屏、购物入口和真实选购内容",
    "footer": "页脚直接可见的客服联系方式与可打开的政策入口",
}
COUNTRIES = {
    "usa": "US", "united states of america": "US", "united states": "US", "états-unis": "US",
    "vereinigte staaten": "US", "stany zjednoczone": "US", "美国": "US",
    "china": "CN", "chine": "CN", "chiny": "CN", "中国": "CN",
    "france": "FR", "frankreich": "FR", "francja": "FR", "法国": "FR",
    "germany": "DE", "deutschland": "DE", "allemagne": "DE", "niemcy": "DE", "德国": "DE",
    "poland": "PL", "polen": "PL", "pologne": "PL", "polska": "PL", "波兰": "PL",
    "uk": "GB", "united kingdom": "GB", "great britain": "GB", "britain": "GB", "royaume-uni": "GB",
    "vereinigtes königreich": "GB", "wielka brytania": "GB", "英国": "GB",
    "canada": "CA", "kanada": "CA", "加拿大": "CA",
    "australia": "AU", "australie": "AU", "australien": "AU", "澳大利亚": "AU", "澳洲": "AU",
    "new zealand": "NZ", "nouvelle-zélande": "NZ", "neuseeland": "NZ", "新西兰": "NZ",
    "ireland": "IE", "irlande": "IE", "irland": "IE", "爱尔兰": "IE",
    "italy": "IT", "italia": "IT", "italie": "IT", "italien": "IT", "włochy": "IT", "意大利": "IT",
    "spain": "ES", "españa": "ES", "espagne": "ES", "spanien": "ES", "hiszpania": "ES", "西班牙": "ES",
    "netherlands": "NL", "holland": "NL", "pays-bas": "NL", "niederlande": "NL", "holandia": "NL", "荷兰": "NL",
    "belgium": "BE", "belgique": "BE", "belgien": "BE", "belgia": "BE", "比利时": "BE",
    "austria": "AT", "österreich": "AT", "autriche": "AT", "奥地利": "AT",
    "switzerland": "CH", "schweiz": "CH", "suisse": "CH", "szwajcaria": "CH", "瑞士": "CH",
    "sweden": "SE", "sverige": "SE", "suède": "SE", "schweden": "SE", "szwecja": "SE", "瑞典": "SE",
    "denmark": "DK", "danmark": "DK", "danemark": "DK", "dänemark": "DK", "丹麦": "DK",
    "norway": "NO", "norge": "NO", "norvège": "NO", "norwegen": "NO", "挪威": "NO",
    "japan": "JP", "japon": "JP", "japonia": "JP", "日本": "JP",
    "singapore": "SG", "singapour": "SG", "singapur": "SG", "新加坡": "SG",
    "hong kong": "HK", "hong kong sar": "HK", "香港": "HK",
    "mexico": "MX", "méxico": "MX", "mexique": "MX", "mexiko": "MX", "墨西哥": "MX",
}
AVAILABILITY = {"in stock": "in_stock", "instock": "in_stock", "en stock": "in_stock",
                "out of stock": "out_of_stock", "outofstock": "out_of_stock", "épuisé": "out_of_stock",
                "preorder": "preorder", "précommande": "preorder", "backorder": "backorder"}


def words(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).strip().casefold().split())


def money(value):
    if not isinstance(value, dict) or not {"amount", "currency"} <= value.keys():
        raise ValueError("金额需有数值与币种")
    amount = str(value["amount"]).strip().replace(",", ".")
    currency = str(value["currency"]).upper()
    if not re.fullmatch(r"\d+(?:\.\d+)?", amount) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("无效金额或币种")
    try:
        return format(Decimal(amount).normalize(), "f"), currency
    except InvalidOperation as error:
        raise ValueError("无效金额") from error


def normalize(key, value):
    from .facts import spec
    kind, _ = spec(key)
    if kind == "bool":
        if type(value) is not bool:
            raise ValueError("需要已核对的布尔状态")
        return value
    if kind == "domain":
        from .storage import domain
        return domain(value)
    if kind == "money":
        return money(value)
    if kind == "days":
        values = value if isinstance(value, (tuple, list)) else [int(i) for i in re.findall(r"\d+", str(value))]
        if len(values) == 1:
            values = values * 2
        if len(values) != 2 or not all(type(item) is int and 0 <= item <= 365 for item in values) or values[0] > values[1]:
            raise ValueError("不能解析有效的日期范围")
        return tuple(values)
    if kind == "int":
        values = re.findall(r"\d+", str(value))
        if len(values) != 1 or int(values[0]) > 3650 or str(value).strip().startswith("-"):
            raise ValueError("无法确认天数")
        return int(values[0])
    if kind == "country":
        result = COUNTRIES.get(words(value), str(value).upper())
        if not re.fullmatch(r"[A-Z]{2}", result):
            raise ValueError("无法确认国家，请记录 ISO 国家代码及现场原文")
        return result
    if kind == "currency":
        if not re.fullmatch(r"[A-Z]{3}", str(value).upper()):
            raise ValueError("无法确认币种")
        return str(value).upper()
    if kind == "language":
        if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", str(value)):
            raise ValueError("语言需要有效的 BCP 47 标签")
        return str(value).lower()
    if kind == "market_path":
        cleaned = str(value).strip()
        if cleaned in {"", "/"}:
            return ""
        cleaned = cleaned.rstrip("/")
        if not re.fullmatch(r"/[a-zA-Z]{2}(?:-[a-zA-Z]{2,4})?", cleaned):
            raise ValueError("市场子目录需为空字符串或类似 /fr-fr、/de-de 的前缀")
        return cleaned.lower()
    if kind == "object":
        if not isinstance(value, dict) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value.get("time", "")):
            raise ValueError("截单时间需使用 HH:MM")
        try:
            ZoneInfo(value["timezone"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("截单时区需要 IANA 时区") from error
        return value
    if kind == "list":
        if not isinstance(value, list):
            raise ValueError("值应该按列表记录")
        return tuple(sorted({words(item) for item in value}))
    if key.endswith(".phone"):
        digits = re.sub(r"[^0-9]", "", str(value))
        if not 6 <= len(digits) <= 15:
            raise ValueError("电话格式无效")
        return digits
    if key.endswith(".support_email") and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", str(value)):
        raise ValueError("公开客服邮箱无效")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("需要可核验的文本")
    return words(value)


def proof(store, item, capture, revision, hosts):
    if item.get("status") != "checked" or not item.get("raw") or not item.get("area"):
        return False
    if item.get("shop_domain") != store.shop or item.get("facts_version") != revision:
        return False
    if not (item.get("location", "").startswith("Shopify 后台 / ") or item.get("location", "").startswith("https://")):
        return False
    try:
        if item["location"].startswith("https://"):
            url = public_url(item["location"])
            if url.hostname not in hosts:
                return False
        stamp = instant(item["checked_at"])
        if not (instant(capture["started_at"]) <= stamp <= instant(capture["completed_at"])):
            return False
        store.evidence(item["evidence"])
        return True
    except (ValueError, KeyError, TypeError):
        return False


def issue(key, severity, item, reason, expected, source=""):
    return {
        "issue_id": hashlib.sha256(key.encode()).hexdigest()[:12], "severity": severity,
        "location": item.get("location", "待打开相应页面或后台控件"),
        "area": item.get("area", key), "current": item.get("raw", "未采集"),
        "reason": reason, "fact_source": source, "desired": expected,
        "actions": [], "rechecked_at": None, "evidence": item.get("evidence"),
        "status": "open" if item.get("status") == "checked" else "not_checked",
    }


def index_rows(rows, keys):
    result = {}
    for row in rows:
        key = tuple(row.get(field) for field in keys)
        if key in result:
            raise ValueError(f"同一检查位置有重复记录 {key}")
        result[key] = row
    return result


def storefront_checks(checks, market, allowed_hosts, variants, expected_market_path=""):
    widths = {390, 1440}
    home = checks.get(("homepage", market), {})
    footer = checks.get(("footer", market), {})
    shopping_url = home.get("shopping_url", "")
    try:
        parsed = public_url(shopping_url)
        prefix = str(expected_market_path or "").rstrip("/")
        prefix_ok = not prefix or parsed.path.lower().startswith(prefix.lower() + "/")
        shopping_link = parsed.hostname in allowed_hosts and prefix_ok and bool(
            re.fullmatch(r"/(?:[a-z]{2,3}(?:-[a-zA-Z0-9]+)*/)?(?:collections|products)/[\w-]+/?", parsed.path))
    except ValueError:
        shopping_link = False
    yield "homepage", home, (widths <= set(home.get("viewports", [])) and shopping_link
                             and home.get("destination_status") == 200 and home.get("product_opened") is True
                             and home.get("result_variant_id") in variants
                             and all(isinstance(home.get(key), str) and home[key].strip() and not PLACEHOLDERS.search(home[key])
                                     for key in ("hero_text", "shopping_label", "buying_guide_text")))
    yield "footer", footer, (widths <= set(footer.get("viewports", []))
                             and footer.get("email_link_ok") is True and footer.get("phone_link_ok") is True
                             and {"about", "contact", "shipping", "returns", "privacy", "terms"}
                             <= set(footer.get("opened_links", [])))


def compare(store, capture, previous=None):
    from .facts import confirmed, market_countries, missing, private_reference, spec
    from .rules import require_identity_clear
    data = store.read("store-facts.json")
    run = store.read("run-state.json")
    revision = data["version"]
    if (capture["shop_domain"], capture["facts_version"], capture["mode"]) != (store.shop, revision, run["mode"]):
        raise ValueError("采集版本或店铺不匹配，需重新读取")
    started = instant(capture["started_at"])
    completed = instant(capture["completed_at"])
    if not (started <= completed <= instant(now())):
        raise ValueError("采集时间无效")
    for item in capture["observations"] + capture["checks"] + capture["pages"] + capture["offers"]:
        if item.get("checked_at") and instant(item["checked_at"]) > completed:
            raise ValueError("证据取自采集结束之后")
    values = confirmed(data)
    markets = market_countries(values)

    def hosts(market):
        eligible = {run["primary_domain"]}
        if market and values.get(f"market.{market}.storefront_domain"):
            eligible.add(normalize(f"market.{market}.storefront_domain", values[f"market.{market}.storefront_domain"]))
        if capture["scope"] == "draft":
            eligible.add(store.shop)
        return eligible

    verified = lambda item: proof(store, item, capture, revision, hosts(item.get("market")))
    issues = [issue(key, "P1", {}, "商业事实待确认", "取得实际经营数据和可追溯证据") for key in missing(data, live=run["mode"] == "live")]
    for field in values:
        if field.endswith((".address_ref", ".warehouse_ref")):
            try:
                private_reference(store, data, field)
            except (ValueError, OSError):
                issues.append(issue(f"private/{field}", "P1", {}, "仓库或退货地址资料需要重新确认",
                                    "在私有事实库重新核对地址和来源"))
    try:
        require_identity_clear(store)
    except ValueError as problem:
        issues.append(issue("company/identity-review", "P0", {}, str(problem), "重新核验企业和域名"))
    passed = {}

    def record(key, level, row, valid, reason, expected, source=""):
        if valid:
            passed[hashlib.sha256(key.encode()).hexdigest()[:12]] = row
        else:
            issues.append(issue(key, level, row, reason, expected, source))

    if run["mode"] == "live":
        rows_needed = {
            "theme_id": bool(capture.get("theme_id")),
            "theme_snapshot": bool(capture.get("theme_snapshot")),
            "content_generation": capture.get("content_generation") == run.get("content_generation", 0),
            "unauthenticated_public": capture["scope"] == "draft" or capture.get("unauthenticated_public") is True,
            "enabled_markets": sorted(set(capture.get("enabled_markets", []))) == markets,
            "payment.live_enabled": (values.get("payment.live_enabled") is True if capture["scope"] == "public"
                                     else type(values.get("payment.live_enabled")) is bool),
        }
        for field, passed_check in rows_needed.items():
            if not passed_check:
                issues.append(issue(f"capture/{field}", "P0", {}, "线上验收缺少当前主题、市场或真实收款状态",
                                    f"打开当前后台与页面重新核对 {field}"))
    rows = index_rows(capture["observations"], ("field", "surface", "market"))
    for field, expected in values.items():
        for surface in spec(field)[1].split():
            scopes = [None] if surface in {"admin", "email_preview"} else [field.split(".")[1]] if field.startswith("market.") else markets
            for market in scopes:
                row = rows.get((field, surface, market), {})
                available = verified(row)
                if available:
                    try:
                        available = normalize(field, row["value"]) == normalize(field, expected)
                    except (ValueError, KeyError, TypeError):
                        available = False
                record(f"{field}/{surface}/{market or 'shop'}", "P0" if field == "payment.enabled_methods" and not expected else "P1",
                       row, available and (field != "payment.enabled_methods" or bool(expected)),
                       "与当前已确认事实不符或缺少现场证据", expected, data["fields"][field]["evidence_ref"])

    checks = index_rows(capture["checks"], ("check", "market"))
    for market in markets:
        for name, label in FUNCTIONAL.items():
            row = checks.get((name, market), {})
            observed = True
            if name == "search":
                observed = (bool(row.get("query")) and row.get("result_variant_id") in
                            capture.get("catalog", {}).get(market, {}).get("variants", [])
                            and row.get("opened_product") is True and row.get("empty_state_checked") is True)
            elif name == "collection":
                observed = (bool(row.get("collection_handle")) and row.get("opened_product") is True
                            and row.get("result_variant_id") in capture.get("catalog", {}).get(market, {}).get("variants", []))
            elif name == "checkout" and run["mode"] == "live":
                observed = (
                    row.get("payment_step_reached") is True
                    and row.get("blocking_errors") == []
                    and row.get("checkout_logo_ok") is not False
                    and row.get("checkout_policies_verified") is not False
                )
            record(f"{market}/{name}", "P0" if name in {"identity", "checkout", "payment"} else "P2" if name == "seo" else "P1",
                   row, verified(row) and observed and row.get("passed") is True,
                   f"{label}未通过或缺少证据", row.get("desired") or f"打开真实页面并验证{label}")
        if run["mode"] == "live":
            from .state import current as phase_current
            variants = capture.get("catalog", {}).get(market, {}).get("variants", [])
            market_prefix = str(values.get(f"market.{market}.market_path") or "").rstrip("/")
            if not market_prefix and store.file(f"pages/{market}.json").exists():
                draft_meta = store.read(f"pages/{market}.json")
                if phase_current(data, "build", draft_meta.get("facts_version")):
                    market_prefix = str(draft_meta.get("market_path") or "").rstrip("/")
            for name, row, observed in storefront_checks(checks, market, hosts(market), variants, market_prefix):
                label = LIVE_STOREFRONT[name]
                record(f"{market}/{name}", "P1", row, verified(row) and observed and row.get("passed") is True,
                       f"{label}未通过或缺少证据", f"在 1440px 和 390px 实测{label}")

    from .state import current as phase_current
    pages = index_rows(capture["pages"], ("page", "market"))
    links = {}
    verified_markets = {}
    for market in markets:
        links[market] = {}
        extras = set(capture.get("required_pages_by_market", {}).get(market, []))
        approved_pages = {}
        expected_market_path = str(values.get(f"market.{market}.market_path") or "").rstrip("/")
        private_draft = f"pages/{market}.json"
        if store.file(private_draft).exists():
            generated = store.read(private_draft)
            if phase_current(data, "build", generated.get("facts_version")):
                extras.update(generated.get("required_pages", []))
                if generated.get("market_path"):
                    expected_market_path = str(generated.get("market_path") or "").rstrip("/")
                if run["mode"] == "live" and run["menu"] == "1":
                    approved_pages = generated.get("pages", {})
        verified_markets[market] = {
            "expected_market_path": expected_market_path or "default",
            "policy_urls": links[market],
        }
        for page in sorted(POLICIES | extras):
            row = pages.get((page, market), {})
            url = row.get("url", "")
            try:
                parsed = public_url(url)
                market_prefix_ok = (
                    not expected_market_path
                    or parsed.path.lower() == expected_market_path.lower()
                    or parsed.path.lower().startswith(expected_market_path.lower() + "/")
                )
                url_ok = (
                    parsed.hostname in hosts(market)
                    and market_prefix_ok
                    and parsed.path not in {"", "/"}
                    and parsed.path.rstrip("/").rsplit("/", 1)[-1] not in {"password", "404", "challenge"}
                )
            except ValueError:
                url_ok = False
            valid = verified(row) and url_ok and row.get("http_status") == 200 and row.get("reachable_from_navigation") is True
            record(f"{market}/{page}/page", "P1", row, valid, "关键页面缺失、非当前市场路径、非当前店铺、不可访问或没有导航入口", "发布正确市场路径页面并添加导航入口")
            if page in approved_pages:
                approved = approved_pages[page]
                visible = words(row.get("raw", ""))
                # The renderer escapes customer text inside flat h2 and p elements.
                sections = re.findall(r"<(?:h2|p)>([^<]+)</(?:h2|p)>", approved["body_html"])
                record(f"{market}/{page}/policy-copy", "P1", row,
                       valid and bool(sections) and all(words(unescape(line)) in visible for line in sections),
                       "现场正文与当前市场已核准的政策章节不符", "刷新本市场页面，核对并同步完整条款")
            if valid:
                canonical = f"{parsed.hostname}{parsed.path.rstrip('/')}"
                unique = canonical not in {f"{public_url(item).hostname}{public_url(item).path.rstrip('/')}" for item in links[market].values()}
                record(f"{market}/{page}/duplicate_url", "P1", row, unique,
                       "不同政策复用了同一个地址", "对应政策各自使用可访问的页面地址")
                links[market][page] = url
    for row in capture["pages"]:
        if verified(row):
            matches = list(PLACEHOLDERS.finditer(row["raw"]))
            if matches:
                item = dict(row, raw=", ".join(match.group() for match in matches))
                issues.append(issue(f"placeholder/{row['market']}/{row['page']}", "P1", item,
                                    "发现公开模板文字", "清理占位内容并复查移动和桌面页面"))
            lang = str(values.get(f"market.{row.get('market')}.language", "")).lower()
            if run["mode"] == "live" and lang and not lang.startswith("zh") and re.search(r"[\u4e00-\u9fff\u3400-\u4dbf]", row["raw"]):
                issues.append(issue(f"cjk-leak/{row['market']}/{row['page']}", "P1", row,
                                    "非中文市场页面发现中文残留文字或未本地化内容", "清理中文文字并复查页面"))
            for forbidden in capture.get("forbidden_registration_terms", []):
                if isinstance(forbidden, str) and forbidden.strip() and forbidden.strip().casefold() in row["raw"].casefold():
                    issues.append(issue(f"account-entity-leak/{row['market']}/{row['page']}", "P0", row,
                                        "前台页面意外泄露了 Shopify 后台注册主体或私人资料",
                                        "替换为已确认的对外经营主体与公开客服资料"))

    offers = index_rows(capture["offers"], ("market", "variant_id", "surface"))
    planned_variants = None
    if run["mode"] == "live" and run["menu"] == "1" and store.file("goods-plan.json").exists():
        planned_variants = {v for product in store.read("goods-plan.json")["products"] for v in product["variant_ids"]}
    for market in markets:
        inventory = capture.get("catalog", {}).get(market, {})
        record(f"{market}/catalog", "P1", inventory, verified(inventory) and bool(inventory.get("variants"))
               and inventory.get("total") == len(set(inventory.get("variants", []))),
               "尚无完整在售商品变体清单", "重新盘点此市场的 Shopify 在售变体")
        if planned_variants is not None:
            record(f"{market}/optimized-products", "P1", inventory,
                   set(inventory.get("variants", [])) <= planned_variants,
                   "Shopify 上架变体未全部登记到商品优化清单", "补登记新增商品并完成对应图文")
        for variant in inventory.get("variants", []):
            baseline = offers.get((market, variant, "admin"), {})
            expected = offer_value(baseline, values.get(f"market.{market}.currency"))
            for surface in ("admin", "product", "collection", "cart", "checkout"):
                row = offers.get((market, variant, surface), {})
                unavailable = (surface in {"cart", "checkout"} and expected and expected[2] == "out_of_stock"
                               and row.get("not_purchasable") is True)
                record(f"{market}/{variant}/{surface}", "P1", row, verified(baseline) and verified(row) and expected is not None
                       and (unavailable or expected == offer_value(row, values.get(f"market.{market}.currency"))),
                       "变体价格、币种、库存可售状态缺少证据或不一致",
                       {"variant": variant, "verified_market_price_and_availability": expected}, baseline.get("evidence", ""))
    for row in capture.get("manual_issues", []):
        if row["severity"] not in {"P0", "P1", "P2"}:
            raise ValueError("严重程度应是 P0、P1 或 P2")
        if not all(row.get(token) for token in ("key", "reason", "desired")):
            raise ValueError("人工问题缺少稳定编号")
        record(f"manual/{row['key']}", row["severity"], row, verified(row) and row.get("passed") is True,
               row["reason"], row["desired"], row.get("fact_source", ""))
    resolved = []
    repairs = capture.get("repairs", {})
    current = {row["issue_id"] for row in issues}
    if previous and previous.get("review_scope") != "storefront" and store.file(f"capture-{capture['scope']}.json").exists():
        # Old releases treated Feed as a website surface. Retire only those known issue IDs.
        old_capture = store.read(f"capture-{capture['scope']}.json")
        retired = set()
        for country, inventory in old_capture.get("catalog", {}).items():
            keys = [f"{country}/feed_images", f"market.{country}.currency/feed/{country}"]
            keys.extend(f"{country}/{variant}/feed" for variant in inventory.get("variants", []))
            retired.update(hashlib.sha256(key.encode()).hexdigest()[:12] for key in keys)
        previous = dict(previous, issues=[item for item in previous["issues"] if item["issue_id"] not in retired])
    if previous and previous["shop_domain"] == store.shop and previous.get("theme_id") == capture.get("theme_id"):
        for old in previous["issues"]:
            key = old["issue_id"]
            followup = passed.get(key)
            if old["status"] == "verified_fixed":
                if key not in current:
                    resolved.append(old)
                continue
            if followup is None and key not in current:
                matching = [row for row in capture["pages"] if row.get("location") == old["location"] and verified(row)]
                if old["reason"] == "发现公开模板文字" and len(matching) == 1 and not PLACEHOLDERS.search(matching[0]["raw"]):
                    followup = matching[0]
            actions = repairs.get(key, [])
            if followup and old["status"] == "not_checked" and not actions:
                actions = ["补采实际页面或后台证据并校对"]
            if followup and actions and instant(followup["checked_at"]) >= instant(previous["completed_at"]):
                resolved.append(dict(old, status="verified_fixed", actions=actions,
                                     rechecked_at=followup["checked_at"], evidence=followup["evidence"]))
            elif key not in current and key != hashlib.sha256(b"company/identity-review").hexdigest()[:12] and old["reason"] not in {
                    "仓库或退货地址资料需要重新确认", "企业授权或身份核验仍有阻断问题，请核对后重跑企业检查"}:
                issues.append(dict(old, status="not_checked", reason=old["reason"], actions=actions))
    counts = {level: sum(row["severity"] == level for row in issues) for level in ("P0", "P1", "P2")}
    return dict(shop_domain=store.shop, facts_version=revision, mode=run["mode"], scope=capture["scope"],
                theme_id=capture.get("theme_id"), theme_snapshot=capture.get("theme_snapshot"),
                content_generation=capture.get("content_generation"),
                started_at=capture["started_at"], completed_at=capture["completed_at"], issues=issues + resolved,
                counts=counts, passed=counts["P0"] == counts["P1"] == 0, policy_urls=links,
                verified_markets=verified_markets,
                review_scope="storefront", capture_hash=hashlib.sha256(dump(capture).encode()).hexdigest())


def offer_value(row, currency):
    try:
        price = money(row["price"])
        if price[1] != str(currency).upper():
            return None
        available = words(row["availability"]).rsplit("/", 1)[-1]
        available = AVAILABILITY.get(available, available)
        if available in {"in_stock", "out_of_stock", "preorder", "backorder"}:
            return (*price, available)
    except (ValueError, KeyError, TypeError):
        pass
    return None


def redact_capture(capture):
    result = copy.deepcopy(capture)
    for row in [*result["observations"], *result["checks"], *result["pages"], *result["offers"],
                *result.get("catalog", {}).values(), *result.get("manual_issues", [])]:
        for field in ("url", "location", "shopping_url"):
            value = row.get(field)
            if isinstance(value, str) and value.startswith("https://"):
                try:
                    parsed = public_url(value)
                except ValueError:
                    row[field] = ""
                    continue
                path = parsed.path
                if any(part in {"checkouts", "checkout"} for part in path.lower().split("/")):
                    path = "/checkout"
                row[field] = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    return result


def scan_and_save(store, capture):
    capture = redact_capture(capture)
    if capture["scope"] not in {"draft", "public"}:
        raise ValueError("必须区分草稿和公开复查")
    with store.locked():
        report_path = f"qa-{capture['scope']}.json"
        previous = store.read(report_path) if store.file(report_path).exists() else None
        result = compare(store, capture, previous)
        store.write(f"capture-{capture['scope']}.json", capture)
        store.write(report_path, result)
        if result["passed"] and capture["scope"] == "public":
            data = store.read("store-facts.json")
            data["pending_sync"] = {}
            store.write("store-facts.json", data)
        return result


def fresh(reference, limit=timedelta(hours=24)):
    age = instant(now()) - instant(reference)
    return timedelta() <= age <= limit
