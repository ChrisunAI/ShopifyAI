import hashlib
import re
from .storage import instant, now, public_url

# Each entry defines the value type and every surface that must be reread.
COMMON = {
    "company.legal_name": ("text", "admin about contact legal"),
    "company.jurisdiction": ("text", "legal"),
    "company.registration_country": ("country", "admin"),
    "company.entity_type": ("text", "admin"),
    "company.registration_id": ("text", "legal"),
    "company.registered_address": ("text", "admin legal"),
    "company.public_contact_address": ("text", "contact footer"),
    "company.phone": ("text", "admin contact footer"),
    "company.support_email": ("text", "admin contact footer"),
    "brand.display_name": ("text", "admin header footer about email_preview"),
    "shop.currency": ("currency", "admin"),
    "shop.language": ("language", "admin"),
    "brand.logo_asset": ("text", ""),
    "payment.enabled_methods": ("list", "admin"),
    "payment.live_enabled": ("bool", "admin"),
}
MARKET = {
    "language": ("language", "admin home product shipping returns faq"),
    "currency": ("currency", "admin product collection cart checkout"),
    "storefront_domain": ("domain", "admin"),
    "market_path": ("market_path", ""),
    "payment_methods": ("list", "payment checkout"),
    "shipping.origin_country": ("country", "admin shipping product"),
    "shipping.warehouse_ref": ("text", ""),
    "shipping.carriers": ("list", "admin shipping"),
    "shipping.handling_days": ("days", "admin shipping product"),
    "shipping.transit_days": ("days", "admin shipping product"),
    "shipping.business_days": ("list", "admin shipping"),
    "shipping.transit_business_days": ("list", ""),
    "shipping.cutoff": ("object", "admin shipping"),
    "shipping.fee": ("money", "admin shipping product checkout"),
    "shipping.duties": ("text", "shipping checkout"),
    "returns.destination_country": ("country", "returns"),
    "returns.window_days": ("int", "admin returns faq product"),
    "returns.starts_from": ("text", "admin returns faq"),
    "returns.method": ("text", "admin returns faq"),
    "returns.address_ref": ("text", ""),
    "returns.shipping_payer": ("text", "admin returns faq"),
    "returns.label_source": ("text", ""),
    "returns.restocking_fee": ("text", ""),
    "returns.conditions": ("text", "admin returns"),
    "returns.exclusions": ("text", "returns"),
    "returns.refund_timeline": ("text", "returns faq"),
    "returns.refund_receipt_timeline": ("text", "returns"),
    "returns.refund_method": ("text", "returns"),
}
SOURCES = {"official", "shopify", "merchant", "ai"}


def spec(key):
    if key in COMMON:
        return COMMON[key]
    parts = key.split(".", 2)
    if len(parts) == 3 and parts[0] == "market" and re.fullmatch(r"[A-Z]{2}", parts[1]) and parts[2] in MARKET:
        return MARKET[parts[2]]
    raise ValueError(f"未知商业字段 {key}")


def validate_value(key, value):
    kind, _ = spec(key)
    from .qa import normalize
    if kind == "list" and (not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value)):
        raise ValueError(f"{key} 必须是字符串列表")
    if kind == "days" and not (isinstance(value, list) and len(value) == 2 and all(type(x) is int for x in value)):
        raise ValueError(f"{key} 必须是两个整数")
    if kind == "int" and type(value) is not int:
        raise ValueError(f"{key} 必须是整数")
    if kind == "object" and (not isinstance(value, dict) or set(value) != {"time", "timezone"}):
        raise ValueError(f"{key} 需要截单时间与时区")
    if kind in {"text", "country", "currency", "language", "market_path"} and not isinstance(value, str):
        raise ValueError(f"{key} 必须是文本")
    if key.endswith((".returns.refund_timeline", ".returns.refund_receipt_timeline")):
        from .delivery import _refund_days_number, refund_timings
        if key.endswith(".refund_receipt_timeline"):
            days = _refund_days_number(value)
        else:
            timings = refund_timings({"returns.refund_timeline": value})
            days = timings["refund_issue_days"] or timings["refund_receipt_days"]
        if days is None:
            raise ValueError(f"{key} 必须包含具体退款处理天数数字及单位（如 5 business days），以便与 GMC 退货政策一致")
    normalize(key, value)


def make_record(value, source, status, evidence, confidence="high", actor=None, verified_at=None):
    if source not in SOURCES or status not in {"confirmed", "proposed", "unverified"}:
        raise ValueError("来源或确认状态无效")
    if source == "ai" and status == "confirmed":
        raise ValueError("AI 建议不能作为已确认事实")
    if not isinstance(evidence, str) or not evidence.strip() or confidence not in {"high", "medium", "low"}:
        raise ValueError("每项事实需要证据引用和可信等级")
    if status == "confirmed" and (not actor or confidence == "low"):
        raise ValueError("已确认事实需要确认人及有效证据")
    stamp = verified_at or now()
    if instant(stamp) > instant(now()):
        raise ValueError("核验时间晚于当前时间")
    return dict(value=value, source=source, status=status, evidence_ref=evidence,
                confidence=confidence, confirmed_by=actor, verified_at=stamp)


def update(store, changes, revision):
    if not isinstance(changes, dict) or not changes:
        raise ValueError("没有待更新的事实")
    checked = {}
    for key, record in changes.items():
        validate_value(key, record["value"])
        args = dict(record)
        args.pop("referenced_sha256", None)
        args["evidence"] = args.pop("evidence_ref")
        args["actor"] = args.pop("confirmed_by", None)
        checked[key] = make_record(**args)
        ref = checked[key]["evidence_ref"]
        if ref.startswith("https://"):
            public_url(ref)
        else:
            store.evidence(ref)
        if checked[key]["status"] == "confirmed" and key.endswith((".address_ref", ".warehouse_ref")):
            path = store.file(store.evidence(checked[key]["value"]))
            checked[key]["referenced_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with store.locked():
        data = store.read("store-facts.json")
        if data["version"] != revision:
            raise ValueError("事实库有新版本，请重新读取后合并")
        changed = {key for key, record in checked.items()
                   if key not in data["fields"] or any(data["fields"][key].get(member) != record.get(member)
                   for member in ("value", "status", "referenced_sha256"))}
        # 区分「已有已确认核心字段被修改」与「首次补充空字段」，避免补录单个细项导致已确认审批大面积作废
        modified = {key for key in changed
                    if key in data["fields"] and data["fields"][key].get("status") == "confirmed"}
        data["fields"].update(checked)
        if changed:
            data["version"] += 1
        # Keep all unresolved locations. A later edit must never clear an earlier task.
        for key in changed:
            data["pending_sync"][key] = spec(key)[1].split()
            data.setdefault("last_changed", {})[key] = data["version"]
        data.setdefault("modified_fields", {})
        for key in modified:
            data["modified_fields"][key] = data["version"]
        store.write("store-facts.json", data)
        return data


def confirmed(data):
    return {key: rec["value"] for key, rec in data["fields"].items() if rec["status"] == "confirmed"}


OPTIONAL_GMC_EXTRA_FIELDS = {
    "shipping.transit_business_days",
    "returns.label_source",
    "returns.restocking_fee",
    "returns.refund_receipt_timeline",
}

BUILD_OPTIONAL_MARKET_FIELDS = {
    "storefront_domain", "market_path", "returns.destination_country", "payment_methods",
    "shipping.carriers", "shipping.business_days", "shipping.cutoff",
    "shipping.warehouse_ref", "returns.address_ref",
} | OPTIONAL_GMC_EXTRA_FIELDS


def missing(data, live=False, for_build=False):
    values = confirmed(data)
    markets = market_countries(values)
    required = set(COMMON) - {"brand.logo_asset", "shop.currency", "shop.language"}
    if not live or for_build:
        required.discard("payment.live_enabled")
    if for_build:
        required.discard("payment.enabled_methods")
        optional = BUILD_OPTIONAL_MARKET_FIELDS
    else:
        optional = {"storefront_domain", "market_path", "returns.destination_country"} | OPTIONAL_GMC_EXTRA_FIELDS | (set() if live else {"payment_methods"})
    required.update(f"market.{country}.{field}" for country in markets for field in MARKET.keys() - optional)
    return sorted(required - values.keys()) + ([] if markets else ["销售市场"])


def market_countries(values):
    return sorted({key.split(".")[1] for key in values if key.startswith("market.")})


def private_reference(store, data, key):
    record = data["fields"][key]
    filename = record["value"]
    content = store.file(store.evidence(filename)).read_bytes()
    if record.get("referenced_sha256") != hashlib.sha256(content).hexdigest():
        raise ValueError("私有地址/仓库资料已修改，请重新确认：" + key)
    return content


FREE_WEBMAIL_RE = re.compile(r"@(?:gmail|yahoo|hotmail|outlook|live|qq|163|126|icloud|foxmail|sina|sohu)\.com\b", re.I)
PO_BOX_RE = re.compile(r"\bP\.?\s*O\.?\s*Box\b", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def audit_fact_risks(data):
    """Detect common employee input GMC traps EARLY (at Step 2 before generating pages/footer)."""
    values = confirmed(data) if isinstance(data, dict) and "fields" in data else dict(data or {})
    warnings = []
    email = str(values.get("company.support_email") or "").strip()
    if email and FREE_WEBMAIL_RE.search(email):
        warnings.append(f"客服邮箱 {email} 为免费个人邮箱，极易触发 GMC 虚假陈述拒审，建议改用主域名企业邮箱（如 support@主域名）")
    addr = str(values.get("company.public_contact_address") or "").strip()
    if addr and PO_BOX_RE.search(addr):
        warnings.append("公开商业地址包含 P.O. Box（邮政信箱），易触发 GMC 实体地址核验失败，请填写真实街道地址")
    brand = str(values.get("brand.display_name") or "").strip()
    markets = market_countries(values)
    non_zh = any(not str(values.get(f"market.{m}.language") or "").lower().startswith("zh") for m in markets)
    if non_zh and brand and CJK_RE.search(brand):
        warnings.append(f"非中文市场品牌名（{brand}）含中文字符，请改为目标市场英文/本地化品牌名")
    return warnings
