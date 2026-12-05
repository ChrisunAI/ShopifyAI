import re
import socket
import ssl
from .storage import domain, now, public_url

GOOGLE = {
    "misrepresentation": "https://support.google.com/merchants/answer/6150127",
    "website": "https://support.google.com/merchants/answer/13693195",
    "shipping_settings": "https://support.google.com/merchants/answer/14949917",
    "returns": "https://support.google.com/merchants/answer/14011730",
    "product_data": "https://support.google.com/merchants/answer/7052112",
    "verification": "https://support.google.com/merchants/answer/11586344",
}


LOCAL_CARRIERS = {
    "US": ["FedEx", "USPS"],
    "DE": ["DHL", "DPD"],
    "FR": ["Colissimo", "Chronopost"],
    "PL": ["InPost", "DPD"],
    "IT": ["Poste Italiane", "BRT"],
    "ES": ["Correos", "SEUR"],
    "NL": ["PostNL", "DHL"],
    "BE": ["bpost", "DHL"],
    "AT": ["Österreichische Post", "DPD"],
    "SE": ["PostNord", "DHL"],
    "DK": ["PostNord", "GLS"],
    "IE": ["An Post", "DPD"],
    "GB": ["Royal Mail", "Evri"],
    "CA": ["Canada Post", "UPS"],
    "AU": ["Australia Post"],
    "NZ": ["NZ Post"],
    "JP": ["Yamato Transport", "Sagawa"],
}

MARKET_TIMEZONES = {
    "US": "America/New_York",
    "CA": "America/Toronto",
    "GB": "Europe/London",
    "IE": "Europe/Dublin",
    "DE": "Europe/Berlin",
    "FR": "Europe/Paris",
    "PL": "Europe/Warsaw",
    "IT": "Europe/Rome",
    "ES": "Europe/Madrid",
    "NL": "Europe/Amsterdam",
    "BE": "Europe/Brussels",
    "AT": "Europe/Vienna",
    "SE": "Europe/Stockholm",
    "DK": "Europe/Copenhagen",
    "AU": "Australia/Sydney",
    "NZ": "Pacific/Auckland",
    "JP": "Asia/Tokyo",
}

MARKET_CURRENCIES = {
    "US": {"USD"}, "CA": {"CAD"}, "GB": {"GBP"}, "AU": {"AUD"}, "NZ": {"NZD"}, "JP": {"JPY"},
    "PL": {"PLN"}, "SE": {"SEK"}, "DK": {"DKK"}, "CH": {"CHF"}, "NO": {"NOK"},
    "DE": {"EUR"}, "FR": {"EUR"}, "IT": {"EUR"}, "ES": {"EUR"}, "NL": {"EUR"},
    "BE": {"EUR"}, "AT": {"EUR"}, "IE": {"EUR"}, "PT": {"EUR"}, "FI": {"EUR"},
}

EU_VAT_MARKETS = {"DE", "FR", "PL", "IT", "ES", "NL", "BE", "AT", "SE", "DK", "IE", "PT", "FI", "GB", "AU", "NZ"}


def recommended_origin(entity_country, market):
    """Determine standard dispatch origin from operating entity jurisdiction vs target market:
    - Chinese entity -> China direct dispatch ('CN', YunExpress, 1-2d handling + 7-14d transit)
    - Local entity matching target market -> local warehouse (market, local carriers, 1-2d handling + 4-7d transit)
    - Other combinations -> None (must be explicitly confirmed with the merchant)."""
    ent = "GB" if str(entity_country or "").upper() == "UK" else str(entity_country or "").upper()
    mkt = "GB" if str(market or "").upper() == "UK" else str(market or "").upper()
    if ent == "CN":
        return "CN"
    if ent and ent == mkt:
        return mkt
    return None


def shipping_proposal(origin, market, currency):
    """Return standardized shipping & returns proposal aligned with real-world entity fulfillment:
    - Local warehouse (origin == market): 1-2 business days handling + 4-7 business days transit (local carriers)
    - China cross-border dispatch (origin == 'CN'): 1-2 business days handling + 7-14 business days transit (YunExpress)."""
    business_days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    transit_business_days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    origin = "GB" if str(origin or "").upper() == "UK" else str(origin or "").upper()
    market = "GB" if str(market or "").upper() == "UK" else str(market or "").upper()
    currency = str(currency or "").upper()
    currency_valid = currency in MARKET_CURRENCIES.get(market, {currency}) if market in MARKET_CURRENCIES else bool(currency)

    fulfillment_mode = "custom"
    duties_proposal = ""
    if origin == "CN" and market in MARKET_TIMEZONES and currency_valid:
        fulfillment_mode = "cross_border_cn"
        handling, transit, carriers, fee = [1, 2], [7, 14], ["YunExpress"], "0"
        cutoff = {"time": "14:00", "timezone": MARKET_TIMEZONES[market]}
        if market in EU_VAT_MARKETS:
            duties_proposal = "Displayed prices include applicable VAT/GST; orders ship DDP from China via YunExpress with no additional customs charges upon delivery."
        elif market == "US":
            duties_proposal = "Applicable state sales tax (if any) is calculated at checkout. Standard orders ship from China via YunExpress with standard customs clearance handled in transit."
        else:
            duties_proposal = "Applicable taxes are shown at checkout. International orders ship from China via YunExpress; please confirm DDP/customs terms before publishing."
    elif origin == market and market in LOCAL_CARRIERS and currency_valid:
        fulfillment_mode = "domestic_local"
        handling, transit, carriers, fee = [1, 2], [4, 7], list(LOCAL_CARRIERS[market]), "0"
        cutoff = {"time": "14:00", "timezone": MARKET_TIMEZONES.get(market, "UTC")}
        if market in EU_VAT_MARKETS:
            duties_proposal = "All displayed product prices include applicable VAT/GST. Domestic shipments require no international customs clearance."
        else:
            duties_proposal = "Applicable sales tax is calculated transparently at checkout. Domestic shipments require no customs duties."
    else:
        handling, transit, carriers, fee = None, None, [], None
        cutoff = None
    return dict(
        status="proposed",
        fulfillment_mode=fulfillment_mode,
        rate_name="Standard Shipping",
        single_rate_only=True,
        shopify_rate_spec=dict(
            name="Standard Shipping",
            amount="0",
            currency=currency,
            cleanup_extra_rates=True,
        ),
        ship_from_country=origin,
        market=market,
        handling_days=handling,
        transit_days=transit,
        total_estimated_days=[handling[0] + transit[0], handling[1] + transit[1]] if handling and transit else None,
        carriers=carriers,
        business_days=business_days,
        transit_business_days=transit_business_days,
        cutoff=cutoff,
        fee_amount=fee,
        currency=currency,
        duties_proposal=duties_proposal,
        returns_window_days=30,
        starts_from="Delivery",
        returns_method="By mail",
        restocking_fee="0 (No restocking fee)",
        return_shipping_payer="Seller covers return shipping for defective, damaged, or incorrect items; customer covers return shipping for change-of-mind returns.",
        return_label_source="Customer provides return shipping label for change-of-mind returns; seller emails a prepaid return label for defective, damaged, or incorrect items.",
        refund_timeline="5–7 business days after receipt and inspection of the returned item.",
        refund_method="Original payment method",
    )


def research_queries(country, region, entity_type, markets, origin, category, legal_name=None, registration_id=None, primary_domain=None, brand_name=None):
    context = " ".join(x for x in (country, region, entity_type) if x)
    search = [dict(scope="registry", query=f"{context} official government business register entity search"),
              dict(scope="domain", query="核对授权后台绑定的主域名、域名控制权、HTTPS/www 跳转规范")]
    name = legal_name or "企业完整法定名"
    number = registration_id or "登记号（如公开）"
    host = domain(primary_domain) if primary_domain else "目标域名"
    search.extend([
        dict(scope="operator_sites", query=f'"{name}" 店铺条款、隐私政策、联系页；另查 "{number}"、原名和已公开客服联系方式；查出其他站时一并核查是否在线及与新站品类/模板重合度'),
        dict(scope="domain_safety", query=f"在 Google Safe Browsing 网站状态查询 {host}；记录实际返回及日期"),
        dict(scope="domain_history", query=f"核实 {host} 的公开注册、Wayback 历史快照、Google site:{host} 索引残留及现有跳转"),
        dict(scope="gmc_history", query=f'查询 "{host}" 与 Merchant Center suspension、misrepresentation、拒审或处罚有关的可核实公开记录；结果缺失时标为无法公开核实'),
        dict(scope="brand_trademark", query=f"检索品牌名 {brand_name or host.split('.')[0]} 在目标市场官方商标库（如 USPTO/EUIPO）及公开商用的初步冲突"),
    ])
    for market in markets:
        search += [
            dict(scope=f"{market}.consumer", query=f"{market} government online retail consumer cancellation withdrawal legal warranty official"),
            dict(scope=f"{market}.trade", query=f"{market} {origin} customs imports duties online retail official authority"),
            dict(scope=f"{market}.products", query=f"{market} {category} product safety labeling regulator official"),
        ]
    return search


INFO_ONLY_SCOPES = {"shop_entity", "shopify_account_entity", "brand_trademark", "gmc_history"}


def source_report(queries, findings, linked_domains=(), identity=None):
    if not queries or not any(query.get("scope") == "registry" for query in queries):
        raise ValueError("企业核验至少需要一个登记法域查询")
    scopes = {query["scope"] for query in queries} | INFO_ONLY_SCOPES
    for finding in findings:
        if finding["scope"] not in scopes:
            raise ValueError("发现需要关联到实际查询范围")
        public_url(finding["url"])
        required = ("authority", "checked_at", "confidence", "finding", "action", "gmc_impact")
        if any(not finding.get(key) for key in required):
            raise ValueError("来源不完整，需记录权威机构、日期、结论和下一步")
        if finding.get("result") not in {"verified", "unknown", "conflict", "stop", "info"}:
            raise ValueError("核验结果无效")
        from .storage import instant
        instant(finding["checked_at"])
    verified = {item["scope"] for item in findings if item["result"] == "verified"}
    expected = ({query["scope"] for query in queries} | {"operator_sites", "domain_safety", "domain_history"}) - INFO_ONLY_SCOPES
    unknown = sorted(expected - verified)
    # Shopify 账号注册主体与对外经营主体不一致属于常见合规运营模式，仅作前台防泄露提醒，不阻断建站或 GMC。
    blocking_findings = [item for item in findings if item["scope"] not in {"shop_entity", "shopify_account_entity", "gmc_history"}]
    outcomes = {item["result"] for item in blocking_findings}
    result = "stop" if "stop" in outcomes else "fix" if "conflict" in outcomes else "review" if unknown else "pass"
    target = domain(identity["primary_domain"]).removeprefix("www.") if identity and identity.get("primary_domain") else None
    confirmed, possible, online = set(), set(), set()
    for entry in linked_domains:
        host = domain(entry["domain"]).removeprefix("www.")
        public_url(entry["url"])
        if host == target:
            continue
        match = entry.get("matched_fields", [])
        strong = "registration_id" in match or {"legal_name", "registered_address"} <= set(match)
        if entry.get("status") == "confirmed" and not (strong and entry.get("basis")):
            raise ValueError("确认同主体网站需要登记号或完整法定名与注册地址，以及页面证据摘录")
        if entry.get("status") == "confirmed":
            confirmed.add(host)
            if entry.get("online") is True:
                online.add(host)
        else:
            possible.add(host)
    searched = "operator_sites" in verified
    # Old records may have no target. An 'other sites' count would include the shop itself.
    count = len(confirmed) if target and (searched or confirmed) else None
    account_notes = [row for row in findings if row["scope"] in {"shop_entity", "shopify_account_entity"}]
    return dict(result=result, checked_at=now(), queries=queries, findings=findings, unresolved=unknown,
                related_domains=list(linked_domains), identity=identity,
                account_entity_notes=account_notes,
                other_sites=dict(confirmed_count=count, confirmed=sorted(confirmed), candidates=sorted(possible-confirmed),
                                 online_verified=sorted(online), search_completed=searched),
                gmc_history_status=("public_evidence_found" if any(
                    row["scope"] == "gmc_history" and row["result"] in {"verified", "conflict", "stop"}
                    for row in findings) else "not_publicly_verifiable"),
                domain_checks={scope: [row for row in findings if row["scope"] == scope]
                               for scope in ("domain", "domain_safety", "domain_history", "gmc_history", "brand_trademark")})


def _is_fake_ip_proxy(addr):
    """Detect Clash/Surge/Shadowrocket TUN Fake-IP benchmark range 198.18.0.0/15."""
    try:
        parts = [int(p) for p in str(addr).split(".")]
        return len(parts) == 4 and parts[0] == 198 and parts[1] in (18, 19)
    except ValueError:
        return False


def domain_probe(hostname):
    import json
    from ipaddress import ip_address
    from urllib.error import HTTPError
    from urllib.parse import urljoin, urlsplit
    from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    host = domain(hostname)
    dns_error = ""
    try:
        addresses = sorted({row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    except OSError as error:
        addresses = []
        dns_error = str(error)
    via_proxy = bool(addresses) and all(_is_fake_ip_proxy(addr) for addr in addresses)
    if addresses and not via_proxy and any(not ip_address(addr).is_global for addr in addresses):
        raise ValueError("域名必须解析到公开可访问地址")
    tls_version = None
    tls_error = dns_error
    try:
        if addresses and not via_proxy:
            with socket.create_connection((addresses[0], 443), timeout=8) as connection:
                with ssl.create_default_context().wrap_socket(connection, server_hostname=host) as secured:
                    tls_version = secured.version()
    except (OSError, ssl.SSLError) as err:
        # Never block Step 1 when a newly purchased domain hasn't finished SSL issuance or raw TCP needs system HTTP proxy
        tls_error = str(err)
    # Best-effort automated HTTP status & RDAP registration probe (honors macOS/Windows system proxy, never blocks)
    http_status = None
    final_url = ""
    try:
        req = Request(f"https://{host}/", headers={"User-Agent": "ShopifyAI-DomainProbe/1.0"}, method="HEAD")
        if addresses:
            with build_opener(NoRedirect).open(req, timeout=8) as resp:
                http_status = getattr(resp, "status", None)
                final_url = resp.geturl() or ""
                if tls_version is None:
                    tls_version = "HTTPS-via-proxy"
                    tls_error = ""
    except HTTPError as error:
        http_status = error.code
        final_url = req.full_url
        redirect = error.headers.get("Location")
        if redirect:
            target = urlsplit(urljoin(final_url, redirect))
            if target.scheme in {"http", "https"} and target.hostname and not target.username:
                final_url = target._replace(query="", fragment="").geturl()
        if tls_version is None:
            tls_version = "HTTPS-response"
            tls_error = ""
        error.close()
    except OSError:
        pass
    rdap = {}
    try:
        rdap_req = Request(f"https://rdap.org/domain/{host.removeprefix('www.')}", headers={"Accept": "application/rdap+json"})
        with urlopen(rdap_req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            events = {ev.get("eventAction"): ev.get("eventDate") for ev in payload.get("events", []) if isinstance(ev, dict)}
            rdap = dict(
                status=payload.get("status", []),
                registered=events.get("registration", ""),
                expires=events.get("expiration", ""),
            )
    except Exception:
        rdap = {}
    return dict(
        host=host,
        addresses=addresses,
        dns_status="resolved" if addresses else "unresolved",
        via_proxy=via_proxy,
        tls=tls_version,
        tls_error=tls_error,
        http_status=http_status,
        final_url=final_url,
        rdap=rdap,
        checked_at=now(),
    )


def require_identity_clear(store):
    live = store.read("run-state.json")["mode"] == "live"
    if live and not store.file("research-report.json").exists():
        raise ValueError("发布受限：需补充主体和域名核验报告")
    if store.file("research-report.json").exists():
        report = store.read("research-report.json")
        # 兼容旧报告：若仅因 shop_entity / shopify_account_entity 标为 fix，不阻断对外经营主体发布；
        # 政府查询网站反爬/验证码导致 registry 或 domain 为 unknown/info 同样绝不阻断后续建站与交付！
        findings = report.get("findings", [])
        blocking = [row for row in findings if row.get("scope") not in {"shop_entity", "shopify_account_entity"}
                    and row.get("result") in {"stop", "conflict"}]
        if report.get("result") == "stop" or blocking or (report.get("result") == "fix" and not any(
                row.get("scope") in {"shop_entity", "shopify_account_entity"} for row in findings)):
            raise ValueError("企业授权或身份核验仍有阻断问题，请核对后重跑企业检查")
        if live:
            from .facts import confirmed
            attempted = {row["scope"] for row in findings if row.get("result") in {"verified", "unknown", "info"}}
            values = confirmed(store.read("store-facts.json"))
            identity = report.get("identity") or {}
            if (not ({"registry", "domain"} & attempted)
                    or identity.get("primary_domain") != store.read("run-state.json")["primary_domain"]
                    or not identity.get("legal_name") or identity["legal_name"] != values.get("company.legal_name")):
                raise ValueError("发布受限：请核对当前经营主体及绑定域名的证据")
