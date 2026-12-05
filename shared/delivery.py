import hashlib
import html
import re

from . import facts, qa
from .rules import require_identity_clear
from .storage import now, instant

COUNTRY_ZH = {
    "US": "美国", "GB": "英国", "UK": "英国", "CA": "加拿大", "AU": "澳大利亚",
    "DE": "德国", "FR": "法国", "PL": "波兰", "ES": "西班牙", "IT": "意大利",
    "NL": "荷兰", "BE": "比利时", "AT": "奥地利", "SE": "瑞典", "IE": "爱尔兰",
    "NZ": "新西兰", "CN": "中国", "JP": "日本", "CH": "瑞士", "DK": "丹麦",
    "NO": "挪威", "FI": "芬兰", "PT": "葡萄牙", "CZ": "捷克",
}

COUNTRY_EN = {
    "US": "United States", "GB": "United Kingdom", "UK": "United Kingdom",
    "CA": "Canada", "AU": "Australia", "DE": "Germany", "FR": "France",
    "PL": "Poland", "ES": "Spain", "IT": "Italy", "NL": "Netherlands",
    "BE": "Belgium", "AT": "Austria", "SE": "Sweden", "IE": "Ireland",
    "NZ": "New Zealand", "CN": "China",
}

TIMEZONE_ZH = {
    "America/New_York": "(GMT-05:00) 北美东部标准时间 (纽约)",
    "America/Chicago": "(GMT-06:00) 北美中部标准时间 (芝加哥)",
    "America/Denver": "(GMT-07:00) 北美山区标准时间 (丹佛)",
    "America/Los_Angeles": "(GMT-08:00) 北美太平洋标准时间 (洛杉矶)",
    "America/Toronto": "(GMT-05:00) 北美东部标准时间 (多伦多)",
    "Europe/London": "(GMT+00:00) 格林尼治标准时间 (伦敦)",
    "Europe/Berlin": "(GMT+01:00) 中欧标准时间 (柏林)",
    "Europe/Paris": "(GMT+01:00) 中欧标准时间 (巴黎)",
    "Europe/Warsaw": "(GMT+01:00) 中欧标准时间 (华沙)",
    "Europe/Madrid": "(GMT+01:00) 中欧标准时间 (马德里)",
    "Europe/Rome": "(GMT+01:00) 中欧标准时间 (罗马)",
    "Europe/Amsterdam": "(GMT+01:00) 中欧标准时间 (阿姆斯特丹)",
    "Australia/Sydney": "(GMT+10:00) 澳大利亚东部标准时间 (悉尼)",
    "Asia/Shanghai": "(GMT+08:00) 中国标准时间 (上海)",
}


def format_value(value):
    if isinstance(value, dict):
        if {"amount", "currency"} <= value.keys():
            return f"{value['amount']} {value['currency']}"
        if {"time", "timezone"} <= value.keys():
            return f"{value['time']} ({value['timezone']})"
        return " / ".join(str(item) for item in value.values())
    if isinstance(value, list):
        if len(value) == 2 and all(type(item) is int for item in value):
            return f"{value[0]}–{value[1]}" if value[0] != value[1] else str(value[0])
        return "、".join(str(x) for x in value)
    return str(value)


def _country_zh(code):
    key = str(code or "").strip().upper()
    return COUNTRY_ZH.get(key, str(code or "").strip())


def _country_en(code):
    key = str(code or "").strip().upper()
    return COUNTRY_EN.get(key, str(code or "").strip())


def _timezone_label(tz):
    raw = str(tz or "").strip()
    return TIMEZONE_ZH.get(raw, raw)


def _weekdays_zh(days):
    norm = [str(d).strip().lower()[:3] for d in (days or [])]
    if norm == ["mon", "tue", "wed", "thu", "fri"]:
        return "周一至周五"
    if norm == ["mon", "tue", "wed", "thu", "fri", "sat"]:
        return "周一至周六"
    if len(norm) == 7:
        return "周一至周日"
    return "、".join(str(d) for d in (days or [])) or "周一至周五"


def _policy_name(country):
    code = str(country or "").strip().upper()
    prefix = "USA" if code == "US" else code
    return f"{prefix} Shipping Policy"


def _split_address_hint(address):
    """Best-effort structured breakdown of a postal address (US/CA/AU/UK/EU) to help employees fill GMC address form inputs."""
    raw = " ".join(str(address or "").strip().splitlines())
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    us_state_zip_re = re.compile(r"^([A-Z]{2,3})\s+(\d{5}(?:-\d{4})?|[A-Z]\d[A-Z]\s*\d[A-Z]\d|\d{4})$", re.I)
    if len(parts) >= 5 and us_state_zip_re.match(parts[-2]):
        # e.g. "30 N Gould St, Ste R, Sheridan, WY 82801, United States"
        m = us_state_zip_re.match(parts[-2])
        return dict(
            full=raw,
            street=parts[0],
            street2=", ".join(parts[1:-3]),
            city=parts[-3],
            state=m.group(1).upper(),
            postal_code=m.group(2).upper(),
            country=parts[-1],
        )
    if len(parts) == 4:
        m = us_state_zip_re.match(parts[2])
        if m:
            return dict(full=raw, street=parts[0], street2="", city=parts[1], state=m.group(1).upper(), postal_code=m.group(2).upper(), country=parts[3])
        if us_state_zip_re.match(parts[3]):
            # e.g. "30 N Gould St, Ste R, Sheridan, WY 82801" (no country suffix)
            m3 = us_state_zip_re.match(parts[3])
            return dict(full=raw, street=parts[0], street2=parts[1], city=parts[2], state=m3.group(1).upper(), postal_code=m3.group(2).upper(), country="")
        state_zip = parts[2].split()
        state = state_zip[0] if state_zip else parts[2]
        postal = " ".join(state_zip[1:]) if len(state_zip) > 1 else ""
        return dict(full=raw, street=parts[0], street2="", city=parts[1], state=state, postal_code=postal, country=parts[-1])
    if len(parts) >= 4:
        state_zip = parts[-2].split()
        state = state_zip[0] if state_zip else parts[-2]
        postal = " ".join(state_zip[1:]) if len(state_zip) > 1 else ""
        return dict(full=raw, street=parts[0], street2=", ".join(parts[1:-3]), city=parts[-3], state=state, postal_code=postal, country=parts[-1])
    if len(parts) == 3:
        m_last = us_state_zip_re.match(parts[2])
        if m_last:
            # e.g. "1209 Orange St, Wilmington, DE 19801" (3-part US/CA/AU without trailing country)
            return dict(full=raw, street=parts[0], street2="", city=parts[1], state=m_last.group(1).upper(), postal_code=m_last.group(2).upper(), country="")
        mid = parts[1]
        eu_match = re.match(r"^(\d{2}-\d{3}|\d{4,5})\s+(.+)$", mid)
        uk_match = re.match(r"^(.+?)\s+([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})$", mid, re.I)
        if eu_match:
            return dict(full=raw, street=parts[0], street2="", city=eu_match.group(2), state="", postal_code=eu_match.group(1), country=parts[2])
        if uk_match:
            return dict(full=raw, street=parts[0], street2="", city=uk_match.group(1), state="", postal_code=uk_match.group(2).upper(), country=parts[2])
        return dict(full=raw, street=parts[0], street2="", city=mid, state="", postal_code="", country=parts[2])
    return dict(full=raw, street=raw, street2="", city="", state="", postal_code="", country="")


def _days_range(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return int(value[0]), int(value[1])
    nums = [int(n) for n in re.findall(r"\d+", str(value or ""))]
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], nums[0]
    return None, None


_DAY_RANGE = re.compile(
    r"(?<![\d.,])(?P<first>\d{1,3})(?:\s*(?:[-–—]|to|à|a|bis|tot|do)\s*(?P<last>\d{1,3}))?\s*"
    r"(?:business\s+|working\s+|calendar\s+)?"
    r"(?:(?:days?|jours?(?:\s+ouvr[ée]s)?|tage[n]?|werktage[n]?|dni(?:\s+roboczych)?|dzień|"
    r"d[íi]as?(?:\s+laborables)?|giorni(?:\s+lavorativi)?|giorno|werkdagen|dagen|dag)\b|个工作日|工作日|个自然日|自然日|天)",
    re.I,
)
_REFUND_RECEIPT = re.compile(
    r"\b(?:receiv(?:e|es|ed|ing) (?:an? |the |your |their )?refund|"
    r"refund .{0,36}(?:reach(?:es)?|arrive[sd]?)|refund .{0,30}in your account|"
    r"re(?:cev|çoi)\w+.{0,20}remboursement|rückerstattung.{0,35}erhalten|"
    r"otrzym\w+.{0,20}zwrot|recib\w+.{0,20}reembolso|ricev\w+.{0,25}rimborso|"
    r"terugbetaling.{0,30}bijgeschreven)\b|到账",
    re.I,
)
_REFUND_ISSUE = re.compile(
    r"\b(?:issue|issued|process|processed|processing|send|sent)\b.{0,75}\brefunds?\b|"
    r"\brefunds?\b.{0,60}\b(?:issued|processed|processing|sent)\b|"
    r"d[ée]lai de (?:traitement|remboursement)|bearbeitungsdauer der erstattung|termin realizacji zwrotu|"
    r"plazo de reembolso|tempi di rimborso|terugbetalingstermijn|发起退款|退款处理", re.I,
)


def _refund_days_number(timeline):
    matches = list(_DAY_RANGE.finditer(str(timeline or "")))
    if len(matches) != 1:
        return None
    match = matches[0]
    return str(max(int(match["first"]), int(match["last"] or match["first"])))


def refund_timings(fields):
    published = str(fields.get("returns.refund_timeline") or "")
    issued = re.split(r"[.!?。；;]\s*", published, maxsplit=1)[0]
    # Approval/merchant action and funds reaching the buyer are different events.
    receipt = str(fields.get("returns.refund_receipt_timeline") or "")
    if not _REFUND_RECEIPT.search(receipt):
        receipt = next((sentence.strip() for sentence in re.split(r"[.!?。；;]\s*", published)
                        if _REFUND_RECEIPT.search(sentence) and _refund_days_number(sentence) is not None), "")
    return dict(
        refund_processing_time=published,
        refund_issue_days=(None if _REFUND_RECEIPT.search(issued) else
                           _refund_days_number(issued) or _refund_days_number(published)),
        refund_receipt_time=receipt,
        refund_receipt_days=_refund_days_number(receipt),
    )


def policy_refund_matches(text, expected, *, receipt=False):
    pattern = _REFUND_RECEIPT if receipt else _REFUND_ISSUE
    if pattern.search(expected) and qa.words(expected).strip(" .。") in qa.words(text):
        return True
    # The source can phrase a confirmed claim differently in the native checkout policy.
    # Match only a day range in an explicit refund clause, never the separate return window.
    expected_matches = list(_DAY_RANGE.finditer(qa.words(expected)))
    if len(expected_matches) != 1:
        return False
    found = set()
    for clause in re.split(r"[.!?。；;]", qa.words(text)):
        for anchor in pattern.finditer(clause):
            after = _DAY_RANGE.search(clause[anchor.end():anchor.end() + 120])
            before = list(_DAY_RANGE.finditer(clause[max(0, anchor.start() - 45):anchor.start()]))
            match = after or (before[-1] if before else None)
            if match:
                found.add(match[0])
    return found == {qa.words(expected_matches[0][0])}


def _shipping_fee_choice(fee_val):
    if isinstance(fee_val, dict) and {"amount", "currency"} <= fee_val.keys():
        amt = str(fee_val["amount"]).strip().replace(",", ".")
        cur = str(fee_val["currency"]).upper()
        try:
            if float(amt) == 0.0:
                return dict(is_free=True, option="免运费（所有订单均免运费）", amount="0", currency=cur)
        except ValueError:
            pass
        return dict(is_free=False, option=f"固定费率（填入 {amt} {cur}）", amount=amt, currency=cur)
    return dict(is_free=False, option=format_value(fee_val), amount="", currency="")


def shipping_time_matches(text, field, expected):
    labels = {
        "handling_days": r"handling|processing|préparation|bearbeitung|przygotowa\w*|realizacj\w*|preparaci[oó]n|preparazione|verwerking",
        "transit_days": r"transit|acheminement|lieferzeit|transport\w*|doręczenia|dostawy|tr[aá]nsito|transito|bezorgtijd|vervoerstijd",
    }
    target = qa.normalize(f"market.US.shipping.{field}", expected)
    other = next(pattern for name, pattern in labels.items() if name != field)
    for segment in re.split(r"[.!?。；;]", qa.words(text)):
        for field_word in re.finditer(rf"\b(?:{labels[field]})\b", segment):
            tail = re.split(rf"\b(?:{other})\b", segment[field_word.end():field_word.end() + 105], maxsplit=1)[0]
            matched = _DAY_RANGE.search(tail)
            if matched and (int(matched["first"]), int(matched["last"] or matched["first"])) == target:
                return True
    return False


def _restocking_choice(restocking_fee):
    text = str(restocking_fee or "").strip().lower()
    if (re.fullmatch(r"(?:[$€£]\s*)?0(?:[.,]0+)?(?:\s*(?:%|[a-z]{3}|\([^)]*\)))?", text)
            or text in {"no restocking fee", "none", "free", "没有费用"}):
        return "没有费用"
    return str(restocking_fee).strip() if text else "按公开退货政策核对重新上架费"


def _return_label_choice(label_source, shipping_payer):
    label = str(label_source or "").strip()
    payer = str(shipping_payer or "").strip()
    combined = f"{label} {payer}".casefold()
    customer = any(tok in combined for tok in ("customer", "buyer", "acheteur", "顾客", "客户"))
    merchant = any(tok in combined for tok in ("prepaid", "free", "merchant", "免费", "商家"))
    if customer and merchant:
        return f"按退货原因分别核对标签和费用：{label} {payer}".strip()
    if customer:
        return "由客户负责"
    if merchant and label:
        return f"按政策选择标签来源及费用：{label}"
    return f"按公开退货政策核对标签来源和费用 {label} {payer}".strip()


def _return_setup_choices(fields):
    method = str(fields.get("returns.method") or "").strip()
    condition = str(fields.get("returns.conditions") or "").strip()
    return dict(
        returns="核对公开退货政策是否同时接受有缺陷商品和无缺陷商品",
        exchanges="核对公开政策是否提供直接换货。退款后重新下单按退货处理",
        method={"by mail": "邮寄", "in store": "到店"}.get(method.casefold(), f"按公开政策选择 {method}".strip()),
        condition={"new only": "仅限新商品"}.get(condition.casefold(), f"按公开政策选择 {condition}".strip()),
    )


def report_markdown(report):
    lines = ["# GMC 预审报告", "",
             f"店铺 {report['shop_domain']} · 事实版本 {report['facts_version']}",
             f"复查时间 {report['completed_at']} · {'本地演练' if report['mode'] == 'demo' else '真实店铺'}",
             f"P0 {report['counts']['P0']} · P1 {report['counts']['P1']} · P2 {report['counts']['P2']}", ""]
    if report["mode"] == "live" and report["passed"]:
        lines += ["各市场购买路径已走到付款前，未提交交易。", ""]
    for item in report["issues"]:
        lines += [f"## {item['severity']} · {item['issue_id']} · {item['status']}", "",
                  f"- 位置及区域：{item['location']} · {item['area']}",
                  f"- 实际内容：{item['current']}", f"- 原因：{item['reason']}",
                  f"- 事实来源：{item['fact_source']}", f"- 目标：{format_value(item['desired'])}",
                  f"- 已执行：{format_value(item['actions'])}", f"- 复查：{item['rechecked_at'] or '待复查'} · {item['evidence'] or '待采集'}", ""]
    return "\n".join(lines) + "\n"


def _render_copy_row(label, value, *, hint="", warn=False):
    val = "" if value is None else str(value).strip()
    esc_label = html.escape(label)
    esc_val = html.escape(val)
    hint_html = f'<div class="hint{" warn-text" if warn else ""}">{html.escape(hint)}</div>' if hint else ""
    if val:
        btn = f'<button type="button" class="copy-btn" data-copy="{esc_val}">复制</button>'
        val_html = f'<code class="val-code">{esc_val}</code>'
    else:
        btn = '<span class="skip-pill">待核对</span>' if warn else '<span class="skip-pill">留空 / 跳过</span>'
        val_html = '<span class="empty-val">（待补齐）</span>' if warn else '<span class="empty-val">（留空）</span>'
    return f'<div class="field-row"><div class="field-label">{esc_label}</div><div class="field-main"><div class="field-val">{val_html}{btn}</div>{hint_html}</div></div>'


def _render_choice_row(label, choice, *, hint=""):
    esc_label = html.escape(label)
    esc_choice = html.escape(str(choice))
    hint_html = f'<div class="hint">{html.escape(hint)}</div>' if hint else ""
    return f'<div class="field-row"><div class="field-label">{esc_label}</div><div class="field-main"><div class="field-val"><span class="choice-pill">{esc_choice}</span></div>{hint_html}</div></div>'


def render_gmc_card_html(output):
    """Render a zero-dependency, one-click-copy HTML registration guide aligned 1:1 with the 4-step GMC UI."""
    brand = output["brand"]
    company = output["company"]
    addr = output["business_address_parsed"]
    cs = output["customer_service"]
    reg_country_code = company.get("registration_country") or next(iter(output["markets"]), "US")
    reg_country_display = f"{_country_en(reg_country_code)}（{_country_zh(reg_country_code)}）"
    warnings = output.get("policy_consistency_warnings") or []

    warn_banner = ""
    if warnings:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in warnings)
        warn_banner = f'<div class="alert-box"><strong>填写卡待核对 · 网站政策一致性提醒</strong><ul>{items}</ul></div>'

    ship_cards = []
    for country, ship in output["gmc_shipping_setup"].items():
        fee = _shipping_fee_choice(ship["shipping_fee"])
        total = ship["total_estimated_days"]
        total_str = f"{total[0]}–{total[1]} 个工作日" if total else "按最短/最长自动合计"
        ship_cards.append(f"""
        <div class="sub-block">
          <div class="sub-title">目标国家：{_country_zh(country)}（{html.escape(country)} · 币种 {html.escape(str(ship['currency']))}）</div>
          <div class="mini-step">① 国家/地区</div>
          {_render_copy_row("政策名称", ship["policy_name"], hint="仅在 GMC 后台内部识别用，不会展示给顾客")}
          {_render_choice_row("国家/地区", f"勾选「{_country_zh(country)}」")}
          <div class="mini-step">② 商品</div>
          {_render_choice_row("适用商品", "所有商品（默认直接点继续）")}
          <div class="mini-step">③ 送货时长</div>
          {_render_choice_row("如何确定送货时长?", "手动输入具体送货时长")}
          {_render_copy_row("订单截止时间", ship["order_cutoff_time"], hint=f"时区选择：{_timezone_label(ship['order_cutoff_timezone'])}")}
          {_render_copy_row("订单处理时间 — 最短（天）", ship["min_handling_days"], hint=f"最长填 {ship['max_handling_days']}，履单时间选「{_weekdays_zh(ship['handling_business_days'])}」")}
          {_render_copy_row("订单处理时间 — 最长（天）", ship["max_handling_days"])}
          {_render_copy_row("运送时间 — 最短（天）", ship["min_transit_days"], hint=f"运送时间选「所有目的地」，最长填 {ship['max_transit_days']}")}
          {_render_copy_row("运送时间 — 最长（天）", ship["max_transit_days"], hint=f"GMC 自动计算总送货时长应显示：{total_str}（与网站配送政策一致）")}
          {_render_choice_row("送货工作日", _weekdays_zh(ship["transit_business_days"]) if ship["transit_business_days"] else "按承运商在此市场实际送货日核对")}
          <div class="mini-step">④ 运费</div>
          {_render_choice_row("货币", ship["currency"])}
          {_render_choice_row("订单金额条件", "按此市场已核对的全单运费设置，金额条件留空")}
          {_render_choice_row("运费类型", fee["option"], hint="与网站结账页实测运费完全一致")}
          {"" if fee["is_free"] else _render_copy_row("固定运费金额", fee["amount"])}
          {_render_copy_row("网站配送政策网址（核对用）", ship.get("shipping_policy_url"))}
        </div>""")

    ret_cards = []
    for country, ret in output["gmc_return_setup"].items():
        choices = ret.get("choices", {})
        refund_days = ret.get("refund_receipt_days")
        refund_hint = (
            f"公开政策中的到账说明：{ret['refund_receipt_time']}"
            if refund_days is not None
            else "Google 要填买家收到退款的天数。请先核实收款渠道到账时限，并更新公开退货政策。"
        )
        ret_cards.append(f"""
        <div class="sub-block">
          <div class="sub-title">目标国家：{_country_zh(country)}（{html.escape(country)}）</div>
          <div class="mini-step">① 国家/地区和政策</div>
          {_render_copy_row("退货政策的网址*", ret["return_policy_url"], hint="Google 会自动抓取此网址核对一致性")}
          {_render_choice_row("国家/地区", _country_zh(country))}
          {_render_choice_row("退货", choices.get("returns", "按公开退货政策选择"))}
          {_render_choice_row("换货", choices.get("exchanges", "按公开退货政策选择"))}
          <div class="mini-step">② 商品使用情况和退货期限</div>
          {_render_choice_row("商品状况", choices.get("condition", "按公开退货政策选择"))}
          {_render_copy_row("退货期限 — 在特定天数内", ret["return_window_days"], hint="延长退货期限留空跳过")}
          {_render_choice_row("退货期限起算点（政策核对）", ret.get("return_window_starts_from") or "按公开政策核对")}
          <div class="mini-step">③ 退货方式和费用</div>
          {_render_choice_row("退货方式", choices.get("method", "按公开退货政策选择"))}
          {_render_choice_row("适用于此政策的币种*", output["gmc_shipping_setup"][country]["currency"])}
          {_render_choice_row("退货单（标签）", _return_label_choice(ret.get("return_label_source"), ret.get("return_shipping_cost")))}
          {_render_choice_row("退货运费承担方（政策原文）", ret.get("return_shipping_cost") or "待核对")}
          {_render_choice_row("重新上架费", _restocking_choice(ret.get("restocking_fee")))}
          {_render_choice_row("网站退款时限（政策原文）", ret.get("refund_processing_time") or "待补齐公开政策")}
          {_render_copy_row("退款处理时间（天数）", refund_days, hint=refund_hint, warn=refund_days is None)}
        </div>""")

    phone_country = _country_zh(reg_country_code)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(brand)} — GMC 注册一键复制填写卡</title>
<style>
  :root {{ --bg:#f8f9fa; --card:#ffffff; --ink:#202124; --muted:#5f6368; --line:#dadce0; --blue:#1a73e8; --blue-bg:#e8f0fe; --green:#137333; --green-bg:#e6f4ea; --warn:#b06000; --warn-bg:#fef7e0; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif; line-height:1.55; }}
  .wrap {{ max-width:920px; margin:0 auto; padding:28px 18px 64px; }}
  .hero {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:22px 24px; margin-bottom:18px; }}
  .hero h1 {{ margin:0 0 6px; font-size:22px; }}
  .hero p {{ margin:0; color:var(--muted); font-size:14px; }}
  .progress-bar {{ display:flex; gap:10px; margin-top:16px; flex-wrap:wrap; }}
  .p-chip {{ font-size:13px; padding:6px 12px; border-radius:999px; background:#f1f3f4; color:var(--muted); border:1px solid var(--line); }}
  .p-chip.done {{ background:var(--green-bg); color:var(--green); border-color:#ceead6; font-weight:600; }}
  .alert-box {{ background:var(--warn-bg); border:1px solid #fbbc04; color:#5c3400; border-radius:12px; padding:14px 18px; margin-bottom:18px; font-size:14px; }}
  .alert-box ul {{ margin:6px 0 0; padding-left:20px; }}
  .step-card {{ background:var(--card); border:1px solid var(--line); border-radius:14px; margin-bottom:18px; overflow:hidden; }}
  .step-head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; padding:16px 22px; background:#f8fafd; border-bottom:1px solid var(--line); flex-wrap:wrap; }}
  .step-title {{ font-size:17px; font-weight:700; display:flex; align-items:center; gap:10px; }}
  .step-num {{ width:26px; height:26px; border-radius:50%; background:var(--blue); color:#fff; display:inline-flex; align-items:center; justify-content:center; font-size:13px; flex-shrink:0; }}
  .step-path {{ font-size:12px; color:var(--muted); margin-top:2px; font-weight:400; }}
  .done-toggle {{ display:inline-flex; align-items:center; gap:6px; font-size:13px; color:var(--muted); cursor:pointer; user-select:none; }}
  .step-body {{ padding:14px 22px 20px; }}
  .sub-block {{ border:1px solid #eceff1; border-radius:10px; padding:12px 16px; margin-top:12px; background:#fcfdff; }}
  .sub-title {{ font-weight:700; font-size:15px; margin-bottom:8px; color:var(--blue); }}
  .mini-step {{ font-size:13px; font-weight:700; color:var(--ink); margin:12px 0 6px; padding-top:8px; border-top:1px dashed var(--line); }}
  .mini-step:first-of-type {{ border-top:none; padding-top:0; margin-top:4px; }}
  .field-row {{ display:grid; grid-template-columns:210px 1fr; gap:12px; align-items:start; padding:8px 0; border-bottom:1px solid #f1f3f4; }}
  .field-row:last-child {{ border-bottom:none; }}
  .field-label {{ font-size:13px; color:var(--muted); padding-top:4px; font-weight:500; }}
  .field-val {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; }}
  .val-code {{ background:#f1f3f4; padding:5px 10px; border-radius:6px; font-size:14px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; color:var(--ink); word-break:break-all; }}
  .copy-btn {{ border:none; background:var(--blue); color:#fff; padding:5px 12px; border-radius:6px; font-size:12px; font-weight:600; cursor:pointer; }}
  .copy-btn:hover {{ filter:brightness(0.95); }}
  .copy-btn.copied {{ background:var(--green); }}
  .choice-pill {{ display:inline-block; background:var(--blue-bg); color:var(--blue); padding:4px 11px; border-radius:999px; font-size:13px; font-weight:600; }}
  .skip-pill {{ display:inline-block; background:#f1f3f4; color:var(--muted); padding:3px 9px; border-radius:999px; font-size:12px; }}
  .empty-val {{ color:var(--muted); font-size:13px; }}
  .hint {{ font-size:12px; color:var(--muted); margin-top:4px; }}
  .warn-text {{ color:var(--warn); font-weight:600; }}
  .note-skip {{ margin-top:10px; font-size:13px; color:var(--muted); background:#f8f9fa; padding:8px 12px; border-radius:8px; }}
  .final-remind {{ background:#e8f0fe; border:2px solid var(--blue); border-radius:14px; padding:18px 22px; margin-top:22px; }}
  .final-remind h2 {{ margin:0 0 6px; font-size:17px; color:#174ea6; }}
  .final-remind p {{ margin:0; font-size:15px; font-weight:600; color:var(--ink); }}
  @media (max-width:680px) {{ .field-row {{ grid-template-columns:1fr; gap:4px; }} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1>{html.escape(brand)} — GMC 注册一键复制填写卡</h1>
    <p>按 4 步复制已核对的字段。遇到「按公开政策选择」或「待核对」时，请查看对应市场的公开政策。</p>
    <div class="progress-bar" id="progressBar">
      <span class="p-chip" data-step="1">1. 注册开户</span>
      <span class="p-chip" data-step="2">2. 商家信息</span>
      <span class="p-chip" data-step="3">3. 配送政策</span>
      <span class="p-chip" data-step="4">4. 退货政策</span>
    </div>
  </div>
  {warn_banner}

  <section class="step-card" data-step="1">
    <div class="step-head">
      <div><div class="step-title"><span class="step-num">1</span>注册开户（前 2 屏）</div><div class="step-path">打开 merchants.google.com 注册，填完后跳过引导直接进入 GMC 后台</div></div>
      <label class="done-toggle"><input type="checkbox" class="step-check" data-step="1"> 本步已完成</label>
    </div>
    <div class="step-body">
      {_render_choice_row("Do you sell products online?", "Yes")}
      {_render_copy_row("Your store's website", output["website"])}
      {_render_choice_row("Do you have a physical store?", "按实际是否有顾客可到访的门店选择")}
      {_render_copy_row("Business name*", brand)}
      {_render_choice_row("Registered country", reg_country_display, hint="点 Continue to Merchant Center，然后跳过初始化引导直接进 GMC 后台")}
    </div>
  </section>

  <section class="step-card" data-step="2">
    <div class="step-head">
      <div><div class="step-title"><span class="step-num">2</span>完善商家信息</div><div class="step-path">GMC 后台 → 设置 → 商家信息 → 您的商家详细信息</div></div>
      <label class="done-toggle"><input type="checkbox" class="step-check" data-step="2"> 本步已完成</label>
    </div>
    <div class="step-body">
      {_render_copy_row("商家名称", brand, hint=f"对外法定经营主体：{company['legal_name']}（备查）")}
      {_render_copy_row("地址（第 1 行）*", addr.get("street") or company.get("public_contact_address"))}
      {_render_copy_row("地址（第 2 行）", addr.get("street2", ""))}
      {_render_copy_row("城市*", addr.get("city", ""))}
      {_render_copy_row("州/省/自治区/直辖市", addr.get("state", ""))}
      {_render_copy_row("邮编*", addr.get("postal_code", ""))}
      {_render_choice_row("国家/地区", _country_zh(reg_country_code))}
      {_render_copy_row("客户服务 — 网站网址", cs["url"])}
      {_render_copy_row("客户服务 — 电子邮件", cs["email"])}
      {_render_copy_row("客户服务 — 电话号码", cs["phone"], hint=f"国家/地区代码选「{phone_country}」，按提示完成短信或语音验证")}
      {_render_choice_row("首选联系方式", "网站", hint="「实时聊天 / 聊天机器人」保持不勾选")}
      <div class="note-skip">其余项（商家身份属性、社交媒体信息、韩国企业注册号、成人内容）全部保持默认不填，直接点保存。</div>
    </div>
  </section>

  <section class="step-card" data-step="3">
    <div class="step-head">
      <div><div class="step-title"><span class="step-num">3</span>配置配送政策（4 步）</div><div class="step-path">GMC 后台 → 商品和商店 → 配送和退货 → 配送政策 → 添加配送信息</div></div>
      <label class="done-toggle"><input type="checkbox" class="step-check" data-step="3"> 本步已完成</label>
    </div>
    <div class="step-body">
      {"".join(ship_cards)}
    </div>
  </section>

  <section class="step-card" data-step="4">
    <div class="step-head">
      <div><div class="step-title"><span class="step-num">4</span>配置退货政策（3 步）</div><div class="step-path">GMC 后台 → 商品和商店 → 配送和退货 → 退货政策 → 添加退货政策</div></div>
      <label class="done-toggle"><input type="checkbox" class="step-check" data-step="4"> 本步已完成</label>
    </div>
    <div class="step-body">
      {"".join(ret_cards)}
    </div>
  </section>

  <div class="final-remind">
    <h2>最后一步提醒（千万别忘）</h2>
    <p>以上 GMC 注册与配送/退货政策全部设置完成后，请记得将 Shopify 店铺与 GMC 关联并同步产品。</p>
  </div>
</div>
<script>
document.querySelectorAll('.copy-btn').forEach((btn) => {{
  btn.addEventListener('click', async () => {{
    const text = btn.getAttribute('data-copy') || '';
    let copied = false;
    try {{
      await navigator.clipboard.writeText(text);
      copied = true;
    }} catch {{
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try {{ copied = document.execCommand('copy'); }} catch {{ /* clipboard disabled */ }}
      finally {{ ta.remove(); }}
    }}
    if (!copied) {{
      const range = document.createRange();
      range.selectNodeContents(btn.previousElementSibling);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }}
    btn.textContent = copied ? '✓ 已复制' : '请手动复制';
    btn.classList.toggle('copied', copied);
    setTimeout(() => {{ btn.textContent = '复制'; btn.classList.remove('copied'); }}, 1600);
  }});
}});
document.querySelectorAll('.step-check').forEach((cb) => {{
  cb.addEventListener('change', () => {{
    const chip = document.querySelector(`.p-chip[data-step="${{cb.dataset.step}}"]`);
    if (chip) chip.classList.toggle('done', cb.checked);
  }});
}});
</script>
</body>
</html>
"""


def export(store, read_public_policies=None):
    # Fetch before taking the shop lock, then verify the report still refers to the same content inside it.
    refreshed = None
    if read_public_policies and store.read("run-state.json")["mode"] == "live" and store.file("qa-public.json").is_file():
        readbacks = store.read("qa-public.json").get("policy_readbacks", {})
        urls = sorted({page["url"] for market in readbacks.values() for page in market.values()})
        if urls:
            refreshed = read_public_policies(urls)
    with store.locked():
        run, data = store.read("run-state.json"), store.read("store-facts.json")
        from .state import _menu_sequence, completed_phases, prepared_actions
        if run["mode"] == "live" and prepared_actions(store):
            raise ValueError("有 Shopify 写入待刷新读回，核对后再生成 GMC 资料")
        require_identity_clear(store)
        report = store.read("qa-public.json")
        capture = store.read("capture-public.json")
        current = qa.compare(store, capture)
        if (not report["passed"] or not current["passed"] or report["capture_hash"] != current["capture_hash"]
                or not qa.fresh(current["completed_at"]) or data["pending_sync"]):
            blocked = "；".join(item["reason"] for item in current["issues"]
                               if item["severity"] in {"P0", "P1"} and item["status"] != "verified_fixed")
            raise ValueError("公开复查过期、存在阻断或经营资料有未同步变更" + (f"。{blocked[:240]}" if blocked else ""))
        if read_public_policies and run["mode"] == "live":
            for market, readbacks in current["policy_readbacks"].items():
                if any(not refreshed or qa.words(refreshed.get(page["url"], "")) != qa.words(page["text"])
                       for page in readbacks.values()):
                    raise ValueError(f"{market} 的公开配送或退货政策在上次复查后有变化，请重新巡检并核对条款")
        approval = run["approvals"].get("D", {})
        public = run["phases"].get("public", {})
        direct_live_new = run["mode"] == "live" and run.get("shop_use") == "new_store" and run["menu"] == "1"
        if direct_live_new:
            sequence = _menu_sequence(run)[:-1]
            if completed_phases(store, run, data, sequence) != sequence:
                raise ValueError("新建站导出 GMC 前需完成 A、C、B、全店落地和当前版本的公开复查")
            expected_theme_id = run["approvals"]["B"]["target"]
            if capture.get("unauthenticated_public") is not True or expected_theme_id != report.get("theme_id"):
                raise ValueError("请在未登录访问中验证同一公开主题及站点")
        else:
            if (approval.get("facts_version") != data["version"] or public.get("facts_version") != data["version"]
                    or public.get("status") not in {"done_verified", "done_with_warning"}
                    or instant(capture["started_at"]) < instant(approval["at"])):
                raise ValueError("需要当前版本的最终确认与确认后公开浏览器复查")
            store.evidence(approval["evidence"])
            if run["mode"] == "live" and (capture.get("unauthenticated_public") is not True
                                          or approval["target"] != report.get("theme_id")):
                raise ValueError("请在未登录访问中验证同一公开主题及站点")
            if run["mode"] == "live" and approval.get("purpose") == "publish":
                published = run["phases"].get("publish", {})
                if published.get("status") not in {"done_verified", "done_with_warning"} or published.get("facts_version") != data["version"]:
                    raise ValueError("请先核对实际发布动作并完成发布阶段")
        values = facts.confirmed(data)
        markets = {country: {key.split(".", 2)[2]: val for key, val in values.items()
                             if key.startswith(f"market.{country}.")} for country in facts.market_countries(values)}
        gmc_shipping_setup = {}
        gmc_return_setup = {}
        policy_consistency_warnings = []
        for country, fields in markets.items():
            fields.pop("shipping.warehouse_ref")
            fields.pop("returns.address_ref")
            warehouse_text = facts.private_reference(store, data, f"market.{country}.shipping.warehouse_ref").decode("utf-8").strip()
            return_addr_text = facts.private_reference(store, data, f"market.{country}.returns.address_ref").decode("utf-8").strip()
            fields["returns.address"] = return_addr_text
            min_h, max_h = _days_range(fields.get("shipping.handling_days"))
            min_t, max_t = _days_range(fields.get("shipping.transit_days"))
            cutoff = fields.get("shipping.cutoff") if isinstance(fields.get("shipping.cutoff"), dict) else {}
            policy_map = report["policy_urls"].get(country, {})
            origin_norm = qa.normalize(f"market.{country}.shipping.origin_country", fields.get("shipping.origin_country", country))
            mode_label = (
                "中国直发（跨境 · 云途国际物流 YunExpress）"
                if origin_norm == "CN" and origin_norm != country
                else "当地主体仓本土直发"
                if origin_norm == country
                else f"跨境直发（{origin_norm} → {country}）"
            )
            gmc_shipping_setup[country] = dict(
                target_country=country,
                policy_name=_policy_name(country),
                currency=fields.get("currency"),
                service_name="Standard Shipping",
                fulfillment_mode=mode_label,
                origin_country=fields.get("shipping.origin_country"),
                origin_warehouse_note=warehouse_text,
                carriers=fields.get("shipping.carriers", []),
                order_cutoff_time=cutoff.get("time", ""),
                order_cutoff_timezone=cutoff.get("timezone", ""),
                min_handling_days=min_h,
                max_handling_days=max_h,
                handling_business_days=fields.get("shipping.business_days", ["Mon", "Tue", "Wed", "Thu", "Fri"]),
                min_transit_days=min_t,
                max_transit_days=max_t,
                transit_business_days=fields.get("shipping.transit_business_days"),
                total_estimated_days=[min_h + min_t, max_h + max_t] if None not in (min_h, max_h, min_t, max_t) else None,
                shipping_fee=fields.get("shipping.fee"),
                duties=fields.get("shipping.duties"),
                shipping_policy_url=policy_map.get("shipping", ""),
            )
            timing = refund_timings(fields)
            if timing["refund_receipt_days"] is None:
                policy_consistency_warnings.append(
                    f"{_country_zh(country)}（{country}）尚未确认买家收到退款所需天数。填写卡已保留网站退款条款，请先核实到账时限。"
                )
            gmc_return_setup[country] = dict(
                target_country=country,
                choices=_return_setup_choices(fields),
                return_policy_url=policy_map.get("returns", ""),
                return_window_days=fields.get("returns.window_days"),
                return_window_starts_from=fields.get("returns.starts_from"),
                return_method=fields.get("returns.method"),
                accepted_condition=fields.get("returns.conditions"),
                exclusions=fields.get("returns.exclusions"),
                return_shipping_cost=fields.get("returns.shipping_payer"),
                return_label_source=fields.get("returns.label_source", ""),
                restocking_fee=fields.get("returns.restocking_fee"),
                return_destination_country=fields.get("returns.destination_country") or country,
                return_address=return_addr_text,
                return_address_parsed=_split_address_hint(return_addr_text),
                refund_processing_days=timing["refund_receipt_days"],
                refund_method=fields.get("returns.refund_method"),
                **timing,
            )

        company = {key.removeprefix("company."): val for key, val in values.items() if key.startswith("company.")}
        website_url = f"https://{run['primary_domain']}"
        first_market = next(iter(markets), "")
        contact_url = report["policy_urls"].get(first_market, {}).get("contact", f"{website_url}/pages/contact")
        business_addr_parsed = _split_address_hint(company.get("public_contact_address") or company.get("registered_address", ""))
        reg_country_code = company.get("registration_country") or first_market or "US"

        output = dict(
            mode=run["mode"],
            status=("demo_only" if run["mode"] == "demo" else
                    "gmc_fields_pending" if policy_consistency_warnings else "internal_review_passed"),
            shop_domain=store.shop,
            website=website_url,
            facts_version=data["version"],
            checked_at=report["completed_at"],
            generated_at=now(),
            brand=values["brand.display_name"],
            company=company,
            business_address_parsed=business_addr_parsed,
            customer_service=dict(url=contact_url, email=company.get("support_email", ""), phone=company.get("phone", "")),
            handoff_stage="registration_materials",
            feed_sync_owner="employee",
            payment_methods=values["payment.enabled_methods"],
            markets=markets,
            gmc_shipping_setup=gmc_shipping_setup,
            gmc_return_setup=gmc_return_setup,
            policy_consistency_warnings=policy_consistency_warnings,
            policies=report["policy_urls"],
            sources={key: dict(source=entry["source"], verified_at=entry["verified_at"], evidence_ref=entry["evidence_ref"])
                     for key, entry in data["fields"].items() if entry["status"] == "confirmed"},
            evidence={"review": "qa-public.json", "capture": "capture-public.json", "capture_hash": report["capture_hash"]},
        )

        # 生成员工可直接 4 步照抄的极简 GMC 填写指引（与 GMC 真实界面 1:1 对齐）
        lines = [
            f"# {output['brand']} — GMC 4 步极简填写指引",
            "",
            "> 打开同目录下的《GMC 一键复制填写卡》可复制已核对字段。标有「核对」的选项请根据当前公开政策选择。商家信息使用已确认的对外经营主体。",
            "",
        ]
        if policy_consistency_warnings:
            lines += ["## ⚠️ 网站政策一致性提醒", ""]
            lines += [f"- {w}" for w in policy_consistency_warnings]
            lines += [""]

        lines += [
            "## 第 1 步：GMC 注册开户（注册前 2 屏）",
            "",
            "打开 [Google Merchant Center](https://merchants.google.com/)，填完下面 2 屏后跳过引导直接进入 GMC 后台：",
            "",
            "| 界面选项 | 填写 / 选择 |",
            "| --- | --- |",
            "| Do you sell products online? | 选 `Yes` |",
            f"| Your store's website | `{website_url}` |",
            "| Do you have a physical store? | 按实际是否有顾客可到访的门店选择 |",
            f"| Business name* | `{output['brand']}` |",
            f"| Registered country | 选 `{_country_en(reg_country_code)}`（{_country_zh(reg_country_code)}） |",
            "",
            "## 第 2 步：完善商家信息（设置 → 商家信息 → 您的商家详细信息）",
            "",
            "| 界面字段 | 填写 / 选择 |",
            "| --- | --- |",
            f"| 商家名称 | `{output['brand']}` |",
            f"| 地址（第 1 行）* | `{business_addr_parsed.get('street') or company['public_contact_address']}` |",
            f"| 地址（第 2 行） | `{business_addr_parsed.get('street2') or '留空'}` |",
            f"| 城市* | `{business_addr_parsed.get('city', '')}` |",
            f"| 州/省/自治区/直辖市 | `{business_addr_parsed.get('state', '')}` |",
            f"| 邮编* | `{business_addr_parsed.get('postal_code', '')}` |",
            f"| 国家/地区 | 选 `{_country_zh(reg_country_code)}` |",
            f"| 客户服务 — 网站网址 | `{contact_url}` |",
            f"| 客户服务 — 电子邮件 | `{company['support_email']}` |",
            f"| 客户服务 — 电话号码 | 国家代码选 `{_country_zh(reg_country_code)}`，填 `{company['phone']}` |",
            "| 首选联系方式 | 选 `网站`（聊天支持保持不勾选） |",
            "",
            "> 其余选项（商家身份属性、社交媒体、韩国企业注册号、成人内容）保持默认不填，直接保存。",
            "",
            "## 第 3 步：配置配送政策（商品和商店 → 配送和退货 → 配送政策，共 4 步）",
            "",
        ]

        for country, ship in gmc_shipping_setup.items():
            fee = _shipping_fee_choice(ship["shipping_fee"])
            total_str = f"{ship['total_estimated_days'][0]}–{ship['total_estimated_days'][1]} 个工作日" if ship["total_estimated_days"] else "按最短/最长合计"
            lines += [
                f"### 目标国家：{_country_zh(country)}（{country} · {ship['currency']}）",
                "",
                "| 步骤与字段 | 填写 / 选择 |",
                "| --- | --- |",
                f"| ① 政策名称 | `{ship['policy_name']}` |",
                f"| ① 国家/地区 | 勾选 `{_country_zh(country)}` |",
                "| ② 商品 | 默认 `所有商品` |",
                "| ③ 如何确定送货时长? | 选 `手动输入具体送货时长` |",
                f"| ③ 订单截止时间 | 时间 `{ship['order_cutoff_time']}` · 时区 `{_timezone_label(ship['order_cutoff_timezone'])}` |",
                f"| ③ 订单处理时间（天） | 最短 `{ship['min_handling_days']}` · 最长 `{ship['max_handling_days']}` · 履单时间 `{_weekdays_zh(ship['handling_business_days'])}` |",
                f"| ③ 运送时间（天） | 所有目的地 · 最短 `{ship['min_transit_days']}` · 最长 `{ship['max_transit_days']}`（合计 `{total_str}`） |",
                f"| ③ 送货工作日 | {_weekdays_zh(ship['transit_business_days']) if ship['transit_business_days'] else '按承运商在此市场实际送货日核对'} |",
                f"| ④ 货币 | `{ship['currency']}` |",
                f"| ④ 运费类型 | 选 `{fee['option']}` |",
                "",
            ]

        lines += [
            "## 第 4 步：配置退货政策（商品和商店 → 配送和退货 → 退货政策，共 3 步）",
            "",
        ]
        for country, ret in gmc_return_setup.items():
            choices = ret["choices"]
            refund_val = (f"`{ret['refund_receipt_days']}` 天 · {ret['refund_receipt_time']}"
                          if ret["refund_receipt_days"] is not None else "待核对买家到账时限")
            lines += [
                f"### 目标国家：{_country_zh(country)}（{country}）",
                "",
                "| 步骤与字段 | 填写 / 选择 |",
                "| --- | --- |",
                f"| ① 退货政策的网址* | `{ret['return_policy_url']}` |",
                f"| ① 国家/地区 | `{_country_zh(country)}` |",
                f"| ① 退货 | {choices['returns']} |",
                f"| ① 换货 | {choices['exchanges']} |",
                f"| ② 商品状况 | {choices['condition']} |",
                f"| ② 退货期限 | 选 `在特定天数内`，填 `{ret['return_window_days']}`（延长退货期限跳过） |",
                f"| ③ 退货方式 | {choices['method']} |",
                f"| ③ 适用于此政策的币种* | `{gmc_shipping_setup[country]['currency']}` |",
                f"| ③ 退货单（标签） | 选 `{_return_label_choice(ret.get('return_label_source'), ret.get('return_shipping_cost'))}` |",
                f"| ③ 重新上架费 | 选 `{_restocking_choice(ret.get('restocking_fee'))}` |",
                f"| ③ 网站退款时限 | {ret['refund_processing_time']} |",
                f"| ③ 退款处理时间（天数） | {refund_val}（买家到账） |",
                "",
            ]

        lines += [
            "---",
            "",
            "## 最后一步提醒",
            "",
            "> **以上 GMC 注册与配送/退货政策全部设置完成后，请记得将 Shopify 店铺与 GMC 关联并同步产品。**",
            "",
        ]

        revision_dir = f"delivery/v{data['version']}"
        card = render_gmc_card_html(output)
        output["evidence"]["card_sha256"] = hashlib.sha256(card.encode("utf-8")).hexdigest()
        store.text(f"{revision_dir}/GMC_一键复制填写卡.html", card)
        store.text(f"{revision_dir}/GMC_填写指引.md", "\n".join(lines) + "\n")
        store.write(f"{revision_dir}/GMC_商家资料.json", output)
        issues = {issue["issue_id"]: issue for issue in report["issues"]}
        if store.file("qa-draft.json").exists():
            draft = store.read("qa-draft.json")
            if draft["facts_version"] == data["version"] and draft.get("theme_id") == report.get("theme_id"):
                for item in draft["issues"]:
                    if item["status"] == "verified_fixed":
                        issues.setdefault(item["issue_id"], item)
        store.text(f"{revision_dir}/GMC_预审报告.md", report_markdown(dict(report, issues=list(issues.values()))))
        return store.file(revision_dir)
