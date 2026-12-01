"""GMC rejection diagnosis, site-first auto-remediation planning, and verified appeal pack exporter.

Designed to minimize employee homework: prioritize finding and auto-fixing every
on-site/Shopify compliance issue first, re-verify the public storefront until P0/P1
blockers are cleared, and only surface strictly unavoidable GMC-account checks plus
a clear submission wait window (typically 1-2 business days).
"""
import json
import re
from pathlib import Path

from . import facts, qa
from .rules import GOOGLE
from .storage import instant, now

VIOLATION_TYPES = {
    "misrepresentation": {
        "label_zh": "虚假陈述（Misrepresentation / 账号暂停）",
        "policy_url": GOOGLE["misrepresentation"],
        "keywords": (
            "misrepresentation", "虚假陈述", "误导", "账号暂停", "account suspended",
            "suspicious", "trust", "untrustworthy", "假冒", "不实", "business identity",
            "merchant center account", "违反购物广告政策",
        ),
        "focus_areas": (
            "主体信息7处逐字一致", "后台注册主体防泄露", "免费邮箱/PO Box拦截",
            "独立政策页与结账原生政策一致", "页脚支付图标与结账一致", "免注册访客结账",
            "虚假折扣/紧迫感/夸大话术", "社媒空链接与品牌真实存在感", "全站Logo与Favicon",
        ),
    },
    "website_needs_improvement": {
        "label_zh": "网站需要改进（Website needs improvement）",
        "policy_url": GOOGLE["website"],
        "keywords": (
            "website needs improvement", "网站需要改进", "网站不可用", "broken link",
            "404", "landing page", "着陆页", "under construction", "placeholder",
            "占位符", "无法访问", "noindex", "canonical", "抓取", "crawl",
        ),
        "focus_areas": (
            "死链/404/破图", "占位符与未解析Liquid", "非中文站中文残留",
            "多市场跳回默认站", "390px手机端排版与加购", "robots noindex 与 canonical",
        ),
    },
    "shipping_or_returns_mismatch": {
        "label_zh": "运费或退货政策不符（Shipping / Returns mismatch）",
        "policy_url": GOOGLE["shipping_settings"],
        "keywords": (
            "shipping", "delivery", "return", "refund", "运费", "配送", "物流", "退货", "退款",
            "inaccurate shipping", "missing shipping", "return policy", "运费不符", "退货政策",
        ),
        "focus_areas": (
            "Shipping/Returns政策与结账实测一致", "处理与运输工作日区间",
            "免邮门槛与公告栏一致", "退货窗口/退货运费承担/退货地址", "GMC后台运输与退货对齐",
        ),
    },
    "price_or_availability_mismatch": {
        "label_zh": "价格、库存或币种不匹配（Price / Availability / Currency）",
        "policy_url": GOOGLE["product_data"],
        "keywords": (
            "price", "availability", "currency", "out of stock", "in stock",
            "mismatched value", "page crawl", "价格不符", "价格不匹配", "库存不符", "币种",
        ),
        "focus_areas": (
            "Schema.org Product/Offer JSON-LD 售价与库存", "变体价与结账价一致",
            "多市场IP强制跳转导致币种错位", "缺货变体禁加购", "Automatic Item Updates",
        ),
    },
    "image_policy": {
        "label_zh": "商品图片违规（水印 / 文字 / Logo 叠加 / 低清晰度）",
        "policy_url": GOOGLE["product_data"],
        "keywords": (
            "image", "promotional overlay", "watermark", "logo overlay", "generic image",
            "图片", "水印", "促销文字", "图片叠加", "破图", "低分辨率",
        ),
        "focus_areas": (
            "商品主副图去中文/去水印/去Logo叠加", "破图与清晰度", "ImageGen纯净图替换",
        ),
    },
    "product_data_or_restricted": {
        "label_zh": "商品数据缺失或受限词（Brand / SKU / GTIN / 禁用词）",
        "policy_url": GOOGLE["product_data"],
        "keywords": (
            "gtin", "mpn", "brand", "sku", "identifier_exists", "restricted",
            "healthcare", "medical", "counterfeit", "商品数据", "属性缺失", "受限", "医疗", "侵权",
        ),
        "focus_areas": (
            "Vendor/Brand去竞品残留", "唯一SKU与重量尺寸", "无条码identifier_exists=no",
            "禁用医疗/绝对化宣称词清洗", "类目与规格参数补齐",
        ),
    },
}

FREE_EMAIL_RE = re.compile(r"@(?:gmail|yahoo|hotmail|outlook|qq|163|126|sina|icloud|aol|protonmail)\.", re.I)
PO_BOX_RE = re.compile(r"\b(?:p\.?\s*o\.?\s*box|post\s+office\s+box|postal\s+box)\b", re.I)


def classify_violations(raw_notice="", explicit_types=None):
    """Classify a Chinese/English GMC rejection notice into canonical violation IDs."""
    selected = []
    for item in explicit_types or []:
        key = str(item or "").strip().lower()
        if key in VIOLATION_TYPES and key not in selected:
            selected.append(key)
    text = str(raw_notice or "").lower()
    if text:
        for key, spec in VIOLATION_TYPES.items():
            if key in selected:
                continue
            if any(kw.lower() in text for kw in spec["keywords"]):
                selected.append(key)
    fallback = False
    if not selected:
        selected = ["misrepresentation"]
        fallback = True
    return {"violation_types": selected, "fallback": fallback}


def _route_owner_skill(area, reason):
    low_area = str(area or "").lower()
    low_reason = str(reason or "").lower()
    if any(k in low_area for k in ("policy", "pages/", "about", "contact", "shipping", "return", "privacy", "terms", "faq", "blog")):
        return "sf-pages"
    if any(k in low_reason for k in ("政策", "about us", "faq", "博文", "博客", "原生政策", "邮箱", "p.o. box", "主体名称")):
        return "sf-pages"
    if any(k in low_area for k in ("product", "json-ld", "image", "catalog")) or any(
        k in low_reason for k in ("商品", "变体", "sku", "json-ld", "品牌名", "水印", "划线价", "打折")
    ):
        return "sf-goods"
    if any(k in low_area for k in ("seo", "canonical", "robots", "checkout", "payment", "domain")) or any(
        k in low_reason for k in ("primary domain", "guest checkout", "访客结账", "canonical", "运费设置", "ip 跳转")
    ):
        return "sf-setup"
    return "sf-design"


def _suggest_fix_action(area, reason, owner_skill):
    low = str(reason or "").lower()
    if "原生政策" in reason or "/policies/" in low:
        return "通过 sf-pages 将独立政策页最新正文完整同步写入 Shopify 后台 Settings → Policies 原生政策页"
    if "免费个人邮箱" in reason:
        return "更换为官网主域名企业客服邮箱，并同步更新后台设置、页脚与全部政策页"
    if "p.o. box" in low:
        return "将商业地址与退货地址更换为真实街道地址，并全站同步更新"
    if "后台注册主体" in reason or "敏感词" in reason:
        return "全站排查并清理后台注册主体/竞品品牌残留，统一为对外经营主体名称"
    if "noindex" in low:
        return "清理主题 theme.liquid 中的 noindex 元标签并重新发布，恢复 Google 正常抓取"
    if "canonical" in low:
        return "在 Shopify 后台 Domains 确认主域名为 Primary Domain 并核对 canonical 输出"
    if "powered by shopify" in low:
        return "清理页脚 Powered by Shopify 默认标识并统一页脚 4 列排版与联系方式"
    if "支付方式图标" in reason or "支付图标" in reason:
        return "开启页脚支付图标并与结账页实际启用的收款方式保持 100% 一致"
    if "中文残留" in reason:
        return "清洗目标外语站页面/商品/导航中的中文字符残留并重新发布"
    if "占位" in reason or "liquid" in low:
        return "替换页面/主题中的模板占位符或未解析 Liquid 标签"
    if "社媒" in reason or "空链接" in reason or "(#)" in reason:
        return "移除无效空链接（#）或指向默认占位页的社媒图标，仅保留真实可用链接"
    if "虚假紧迫" in reason or "倒计时" in reason or "夸大" in reason or "医疗" in reason:
        return "删除易触发 GMC 虚假陈述的夸大/医疗/绝对承诺话术或虚假紧迫感组件"
    if "划线" in reason or "打折" in reason:
        return "清理全店无真实促销依据的高比例划线原价（compare_at_price），恢复真实日常标价"
    if "访客结账" in reason or "guest checkout" in low:
        return "在 Shopify 后台 Checkout 设置开启免注册访客结账（Guest Checkout）"
    if "favicon" in low or "logo" in low:
        return "在主题与结账设置统一上传品牌 Logo 与 Favicon，保证首页/购物车/结账一致"
    if "博客" in reason or "博文" in reason or "ai" in low:
        return "将博客 URL 规范为 /blogs/blog，并按 sf-pages 高价值长文标准（1,000–2,000 词/篇、经 blog-check 校验）重写或补齐 3–5 篇目标语种深度实用博文"
    if "json-ld" in low or "$0.00" in low:
        return "核对商品售价、币种、库存状态与 Brand/SKU 字段，确保页面与 JSON-LD 一致"
    mapping = {
        "sf-pages": "按 GMC 规范重新生成并同步独立页面、政策页及原生 /policies/* 内容",
        "sf-goods": "清洗商品图文、去水印/去竞品名，并补齐 SKU/Brand/重量与规范详情",
        "sf-setup": "在 Shopify 后台核对并修正域名、运费/退货、结账与收款基础配置",
        "sf-design": "修复主题布局、页脚合规、移动端展示或破图/死链问题",
    }
    return mapping.get(owner_skill, "按排查定位执行对应站内整改并重新复验")


def _next_case_id(store):
    appeals_dir = store.path / "appeals"
    if not appeals_dir.is_dir():
        return "appeal-001"
    nums = []
    for child in appeals_dir.iterdir():
        m = re.fullmatch(r"appeal-(\d+)", child.name)
        if m:
            nums.append(int(m.group(1)))
    return f"appeal-{(max(nums) + 1) if nums else 1:03d}"


def _update_index(store, entry):
    index_rel = "appeals/index.json"
    if store.file(index_rel).exists():
        index = store.read(index_rel)
    else:
        index = {"shop_domain": store.shop, "cases": []}
    cases = [c for c in index.get("cases", []) if c.get("case_id") != entry["case_id"]]
    cases.append(entry)
    cases.sort(key=lambda x: x.get("case_id", ""))
    index["cases"] = cases
    index["updated_at"] = now()
    store.write(index_rel, index)


def create_case(store, intake):
    """Create a new GMC appeal case from employee rejection screenshot/text."""
    if not isinstance(intake, dict):
        raise ValueError("请提供申诉录入信息对象")
    raw_notice = str(intake.get("raw_notice") or "").strip()
    explicit_types = intake.get("violation_types") or []
    if not raw_notice and not explicit_types:
        raise ValueError("请提供 GMC 拒审截图文字或选择至少一种违规类型")
    classified = classify_violations(raw_notice, explicit_types)
    evidence_refs = []
    for ref in intake.get("evidence_refs") or []:
        store.evidence(ref)
        evidence_refs.append(ref)
    attempt = int(intake.get("appeal_attempt") or 1)
    if attempt < 1:
        raise ValueError("申诉次数必须为正整数")
    markets = [str(m).upper() for m in (intake.get("affected_markets") or []) if str(m).strip()]

    with store.locked():
        case_id = _next_case_id(store)
        record = {
            "case_id": case_id,
            "shop_domain": store.shop,
            "created_at": now(),
            "status": "intake_recorded",
            "violation_types": classified["violation_types"],
            "classification_fallback": classified["fallback"],
            "raw_notice": raw_notice,
            "evidence_refs": evidence_refs,
            "affected_markets": markets,
            "appeal_attempt": attempt,
            "gmc_snapshot": dict(intake.get("gmc_snapshot") or {}),
            "notes": str(intake.get("notes") or "").strip(),
        }
        store.write(f"appeals/{case_id}/intake.json", record)
        _update_index(
            store,
            {
                "case_id": case_id,
                "created_at": record["created_at"],
                "status": record["status"],
                "violation_types": record["violation_types"],
                "appeal_attempt": attempt,
            },
        )
        return record


def _load_audit_reports(store, audit_summary=None):
    summary = audit_summary
    if summary is None:
        if not store.file("evidence/audit/audit-summary.json").exists():
            raise ValueError("尚未运行全市场自动巡检，请先运行 factory.py audit SHOP 后再执行申诉诊断")
        summary = store.read("evidence/audit/audit-summary.json")
    market_reports = {}
    for item in summary.get("markets", []):
        rel = item.get("report_json")
        if rel and store.file(rel).exists():
            market_reports[item["market"]] = store.read(rel)
    return summary, market_reports


def _recommended_wait_window(attempt, has_account_risk):
    if attempt >= 2 or has_account_risk:
        return (
            "建议等待 GMC 冷却期完全结束，并在全部站内修复与 Feed 同步完成后至少静置 2 个工作日（48 小时以上），"
            "确认极简核对项全部对齐后再点击「申请复审」"
        )
    return (
        "建议在全部站内修改生效后等待 1–2 个工作日（24–48 小时），"
        "让 Google 爬虫重新抓取更新页面并完成商品 Feed 同步后再点击「申请复审」"
    )


def _render_diagnosis_md(diag):
    v_labels = "、".join(VIOLATION_TYPES[v]["label_zh"] for v in diag["violation_types"])
    lines = [
        f"# {diag['shop_domain']} GMC 拒审根因诊断与整改方案",
        "",
        f"- **申诉工单**：`{diag['case_id']}`（第 {diag['appeal_attempt']} 次申诉）",
        f"- **诊断时间**：{diag['diagnosed_at']}",
        f"- **触发违规类型**：{v_labels}",
        f"- **已核验市场**：{', '.join(diag['audited_markets']) or '默认市场'}",
        f"- **站内可自动修复项**：P0 {diag['counts']['site_p0']} 项 / P1 {diag['counts']['site_p1']} 项 / P2 {diag['counts']['site_p2']} 项",
        f"- **GMC 后台极简核对项**：{len(diag['gmc_manual_checks'])} 项（仅列绕不开的站外必核项，不给员工添额外资料负担）",
        "",
    ]
    if diag["account_risk_warnings"]:
        lines.extend(["## ⚠️ 高危风险与冷却期提醒", ""])
        for warn in diag["account_risk_warnings"]:
            lines.append(f"- {warn}")
        lines.append("")

    lines.extend(["## 一、站内根因定位与拟自动修复清单（员工回复「确认修改」后工具自动执行）", ""])
    if diag["site_auto_fixes"]:
        lines.append("| 编号 | 级别 | 市场 | 问题位置 | 发现的问题 | 拟自动修复动作 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for item in diag["site_auto_fixes"]:
            lines.append(
                f"| `{item['id']}` | **{item['severity']}** | `{item['market']}` | `{item['area']}` | "
                f"{item['finding']} | {item['fix_action']} |"
            )
    else:
        lines.append("- 本次公开站自动巡检未发现站内 P0/P1/P2 阻断项，请重点排查下方 GMC 后台核对项。")
    lines.append("")

    lines.extend(["## 二、GMC 后台极简核对项（仅在必要时由员工对照检查）", ""])
    if diag["gmc_manual_checks"]:
        for idx, chk in enumerate(diag["gmc_manual_checks"], 1):
            lines.append(f"{idx}. **{chk['title']}**：{chk['detail']}")
    else:
        lines.append("- 暂无额外站外人工项，站内修完复验后按建议时间点提交复审即可。")
    lines.append("")

    lines.extend(
        [
            "## 三、下一步与申诉提交时间建议",
            "",
            "1. 请确认以上「站内拟自动修复清单」：回复 **「确认修改」**，工具将按「先备份 → 自动修改 → 刷新回读 → 公开复验清零」全程自动完成；",
            f"2. **建议提交时间**：{diag['recommended_wait_window']}。",
            "",
        ]
    )
    return "\n".join(lines)


def diagnose(store, case_id, *, audit_summary=None, extra_signals=None, gmc_snapshot=None):
    """Cross-check live storefront audit, store facts, research report, and GMC snapshot to locate root causes."""
    intake_rel = f"appeals/{case_id}/intake.json"
    if not store.file(intake_rel).exists():
        raise ValueError(f"未找到申诉工单：{case_id}")
    intake = store.read(intake_rel)
    summary, market_reports = _load_audit_reports(store, audit_summary)

    fact_data = store.read("store-facts.json") if store.file("store-facts.json").exists() else {"fields": {}, "version": 0}
    confirmed = facts.confirmed(fact_data) if fact_data.get("fields") else {}
    research = store.read("research-report.json") if store.file("research-report.json").exists() else {}
    merged_gmc = dict(intake.get("gmc_snapshot") or {})
    if gmc_snapshot:
        merged_gmc.update(gmc_snapshot)
    signals = dict(extra_signals or {})
    v_types = list(intake.get("violation_types") or ["misrepresentation"])

    site_fixes = []
    seen_keys = set()

    def add_fix(severity, market, area, finding, fix_action=None, owner_skill=None, source="audit"):
        dedup = (severity, str(market), str(area), str(finding))
        if dedup in seen_keys:
            return
        seen_keys.add(dedup)
        skill = owner_skill or _route_owner_skill(area, finding)
        action = fix_action or _suggest_fix_action(area, finding, skill)
        site_fixes.append(
            {
                "id": f"FIX-{len(site_fixes) + 1:02d}",
                "severity": severity,
                "market": str(market or "ALL"),
                "area": str(area),
                "finding": str(finding),
                "fix_action": action,
                "owner_skill": skill,
                "source": source,
                "status": "open",
            }
        )

    # 1. Ingest all issues from live multi-market storefront audit + auto cross-page email consistency check
    for iss in summary.get("blocking_issues", []):
        add_fix(iss.get("severity", "P1"), iss.get("market", "DEFAULT"), iss.get("area", "site"), iss.get("reason", ""))
    for mkt, rep in market_reports.items():
        for iss in rep.get("issues", []):
            add_fix(iss.get("severity", "P2"), mkt, iss.get("area", "site"), iss.get("reason", ""))
        seen_emails = {}
        vp1440 = (rep.get("viewports") or {}).get("1440") or (rep.get("viewports") or {}).get(1440) or {}
        for em in vp1440.get("footer_emails") or []:
            seen_emails.setdefault(str(em).lower(), set()).add("footer")
        for pg in rep.get("pages") or []:
            p_path = str(pg.get("path") or "")
            if any(k in p_path.lower() for k in ("about", "contact", "shipping", "return", "refund", "privacy", "terms", "policy", "policies")):
                for em in pg.get("emails") or []:
                    seen_emails.setdefault(str(em).lower(), set()).add(p_path)
        if len(seen_emails) > 1:
            detail = " vs ".join(f"{em}（{', '.join(sorted(locs)[:2])}）" for em, locs in sorted(seen_emails.items()))
            add_fix(
                "P0", mkt, "entity-consistency",
                f"页脚与各政策/联系页面出现多个不一致的客服邮箱：{detail}，请全站统一为同一官网企业邮箱",
                owner_skill="sf-pages", source="audit_crosscheck",
            )

    # 2. Cross-check confirmed store facts (email domain, P.O. Box, missing core entity/contact)
    primary_domain = ""
    if store.file("run-state.json").exists():
        primary_domain = str(store.read("run-state.json").get("primary_domain") or "").strip().lower()
    email = str(confirmed.get("company.support_email") or "").strip()
    if email:
        if FREE_EMAIL_RE.search(email):
            add_fix("P0", "ALL", "company.support_email", f"公开客服邮箱为免费个人邮箱（{email}），极易触发 GMC 虚假陈述拒审", owner_skill="sf-pages", source="facts")
        elif primary_domain and "@" in email:
            email_host = email.split("@", 1)[1].lower()
            root_host = primary_domain.removeprefix("www.")
            if email_host != root_host and not email_host.endswith("." + root_host):
                add_fix(
                    "P1", "ALL", "company.support_email",
                    f"客服邮箱域名（{email_host}）与官网主域名（{root_host}）不一致，建议统一为官网企业域名邮箱",
                    owner_skill="sf-pages", source="facts",
                )
    address = str(confirmed.get("company.public_contact_address") or confirmed.get("company.registered_address") or "").strip()
    if address and PO_BOX_RE.search(address):
        add_fix("P0", "ALL", "company.address", f"公开商业地址含 P.O. Box（{address}），易触发 GMC 实体地址核验失败", owner_skill="sf-pages", source="facts")

    # 3. Hidden-trap signals (from interactive checkout/product checks or store scan)
    if signals.get("guest_checkout_enabled") is False:
        add_fix("P0", "ALL", "checkout", "结账页未开启免注册访客结账（Guest Checkout），违反 GMC 结账透明要求", owner_skill="sf-setup", source="signals")
    if signals.get("checkout_shipping_matches_policy") is False:
        add_fix("P0", "ALL", "shipping", "结账页实测运费或免邮门槛与 Shipping Policy 页面披露不一致", owner_skill="sf-setup", source="signals")
    if signals.get("checkout_payment_matches_footer") is False:
        add_fix("P1", "ALL", "footer-payment", "页脚展示的支付方式图标与结账页实际可用收款方式不一致", owner_skill="sf-design", source="signals")
    if signals.get("ip_auto_redirect_detected") is True:
        add_fix("P0", "ALL", "multi-market-redirect", "检测到按 IP 强制跳转市场/币种，可能导致 Googlebot 抓取与 Feed 币种/着陆页不匹配", owner_skill="sf-setup", source="signals")
    if signals.get("fake_urgency_detected") is True:
        add_fix("P1", "ALL", "conversion-widget", "检测到疑似虚假紧迫感组件（倒计时抢购/假实时购买弹窗），易触发 GMC 虚假陈述", owner_skill="sf-design", source="signals")
    discount_ratio = signals.get("storewide_discount_ratio")
    if isinstance(discount_ratio, (int, float)) and discount_ratio >= 0.7:
        add_fix(
            "P1", "ALL", "pricing",
            f"全店高达 {int(round(discount_ratio * 100))}% 的商品长期挂划线原价（compare_at_price），易被 GMC 判为虚假促销",
            owner_skill="sf-goods", source="signals",
        )
    for bad_social in signals.get("social_placeholder_links") or []:
        add_fix("P1", "ALL", "footer-social", f"页脚/页面社媒图标指向空链接或默认占位页：{bad_social}", owner_skill="sf-design", source="signals")
    for mismatch in signals.get("contact_consistency_issues") or []:
        add_fix("P0", "ALL", "entity-consistency", f"全站 7 处经营主体/联系信息存在不一致：{mismatch}", owner_skill="sf-pages", source="signals")

    # Sort site fixes by severity P0 -> P1 -> P2
    rank = {"P0": 0, "P1": 1, "P2": 2}
    site_fixes.sort(key=lambda x: (rank.get(x["severity"], 9), x["id"]))
    for idx, item in enumerate(site_fixes, 1):
        item["id"] = f"FIX-{idx:02d}"

    # 4. Strictly minimal GMC-side checks (only what the website tool cannot change itself)
    gmc_checks = []
    if "misrepresentation" in v_types:
        entity_name = str(confirmed.get("company.legal_name") or "").strip()
        if merged_gmc.get("business_name") and entity_name and qa.words(merged_gmc["business_name"]) != qa.words(entity_name):
            gmc_checks.append(
                {
                    "id": "GMC-01",
                    "title": "GMC 商家名称与网站法定主体逐字对齐",
                    "detail": f"GMC 后台填写的「{merged_gmc['business_name']}」与网站对外主体「{entity_name}」不一致，请在 GMC Business info 中改一致。",
                }
            )
        else:
            gmc_checks.append(
                {
                    "id": "GMC-01",
                    "title": "核对 GMC Business info 与网站页脚 100% 一致",
                    "detail": "确认 GMC 后台的商家名称、街道地址、客服电话与网站页脚/Contact 页面逐字一致，且电话已完成验证码校验。",
                }
            )
        if merged_gmc.get("phone_verified") is False:
            gmc_checks.append(
                {
                    "id": "GMC-02",
                    "title": "完成 GMC 电话号码验证",
                    "detail": "GMC 后台电话尚未验证，请用网站公示的可接听号码完成短信/语音验证。",
                }
            )
    if "shipping_or_returns_mismatch" in v_types or "misrepresentation" in v_types:
        gmc_checks.append(
            {
                "id": f"GMC-{len(gmc_checks) + 1:02d}",
                "title": "核对 GMC 后台 Shipping & Return policies 参数",
                "detail": "确认 GMC 后台填写的截单时间、处理+运输工作日、运费金额、退货天数、退货政策 URL 与退货仓库地址与网站最新政策页一致。",
            }
        )
    if "price_or_availability_mismatch" in v_types:
        gmc_checks.append(
            {
                "id": f"GMC-{len(gmc_checks) + 1:02d}",
                "title": "开启 Automatic Item Updates 并重同步商品 Feed",
                "detail": "在 GMC 开启自动商品更新（价格与库存），并在店铺与 GMC 关联工具中手动触发一次商品同步。",
            }
        )
    if "image_policy" in v_types or "product_data_or_restricted" in v_types:
        gmc_checks.append(
            {
                "id": f"GMC-{len(gmc_checks) + 1:02d}",
                "title": "站内修改完成后触发商品 Feed 重新抓取",
                "detail": "商品图与属性修复后，在店铺与 GMC 关联同步工具中确认新图/新属性已推送到 GMC Needs attention。",
            }
        )

    # 5. Account-level risk & cooldown warnings
    warnings = []
    attempt = int(intake.get("appeal_attempt") or 1)
    if attempt >= 2:
        warnings.append(f"当前已是第 {attempt} 次申诉：切勿急于点击「申请复审」，必须等站内全部清零且确认 GMC 冷却期结束后再提交。")
    if research.get("other_sites", {}).get("overlap_risk") in {"high", "medium"}:
        warnings.append("企业核验记录显示同主体名下存在其他在线独立站，请确认不同站点在商品/视觉/模板上已有明显差异，避免关联误判。")
    if research.get("domain_risk") in {"high", "warning"}:
        warnings.append("目标域名历史核验存在风险提示，请确认 DNS/SSL 与品牌独立性无异常。")

    counts = {
        "site_p0": sum(1 for x in site_fixes if x["severity"] == "P0"),
        "site_p1": sum(1 for x in site_fixes if x["severity"] == "P1"),
        "site_p2": sum(1 for x in site_fixes if x["severity"] == "P2"),
    }
    wait_window = _recommended_wait_window(attempt, bool(warnings))
    diag = {
        "case_id": case_id,
        "shop_domain": store.shop,
        "diagnosed_at": now(),
        "violation_types": v_types,
        "appeal_attempt": attempt,
        "audited_markets": [m["market"] for m in summary.get("markets", [])],
        "audit_checked_at": summary.get("checked_at", ""),
        "counts": counts,
        "site_auto_fixes": site_fixes,
        "gmc_manual_checks": gmc_checks,
        "account_risk_warnings": warnings,
        "recommended_wait_window": wait_window,
        "diagnosis_md": f"appeals/{case_id}/GMC_拒审诊断与整改方案.md",
    }

    with store.locked():
        store.write(f"appeals/{case_id}/diagnosis.json", diag)
        store.text(diag["diagnosis_md"], _render_diagnosis_md(diag))
        intake["status"] = "diagnosed_awaiting_confirmation"
        intake["diagnosed_at"] = diag["diagnosed_at"]
        store.write(intake_rel, intake)
        _update_index(
            store,
            {
                "case_id": case_id,
                "created_at": intake["created_at"],
                "status": intake["status"],
                "violation_types": v_types,
                "appeal_attempt": attempt,
                "site_p0": counts["site_p0"],
                "site_p1": counts["site_p1"],
            },
        )
    return diag


def _render_fix_report_md(diag, fix_log, post_summary, confirmed_by):
    lines = [
        f"# {diag['shop_domain']} GMC 拒审诊断与站内整改报告",
        "",
        f"- **申诉工单**：`{diag['case_id']}`（第 {diag['appeal_attempt']} 次申诉）",
        f"- **确认授权人**：{confirmed_by}",
        f"- **复验通过时间**：{post_summary.get('checked_at', now())}",
        f"- **公开站全市场复验结论**：✅ 全部通过（P0/P1 阻断项 0 个，已核验市场：{', '.join(m['market'] for m in post_summary.get('markets', [])) or '默认市场'}）",
        "",
        "## 已完成的站内整改记录（修改前 → 修改后）",
        "",
    ]
    if fix_log:
        lines.append("| 编号 | 修改区域 | 原问题 | 实际整改动作 | 复验状态 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in fix_log:
            lines.append(
                f"| `{item.get('id', '-')}` | `{item.get('area', '-')}` | {item.get('before', item.get('finding', '-'))} | "
                f"{item.get('action', '-')} | ✅ 已回读复验 |"
            )
    else:
        lines.append("- 本次公开站复验已全部达标，无站内遗留阻断项。")
    lines.append("")
    return "\n".join(lines)


def _render_pre_submit_checklist_md(diag, post_summary):
    lines = [
        f"# {diag['shop_domain']} GMC 复审前最终核对清单",
        "",
        f"> **⏰ 建议提交复审时间**：{diag['recommended_wait_window']}",
        "",
        "网站侧问题已由系统全部自动修复并通过未登录公开复验。点「申请复审 / Request review」前，仅需花 2 分钟确认以下必要项：",
        "",
    ]
    for idx, chk in enumerate(diag.get("gmc_manual_checks") or [], 1):
        lines.append(f"- [ ] **{idx}. {chk['title']}**：{chk['detail']}")
    if not diag.get("gmc_manual_checks"):
        lines.append("- [ ] 确认 GMC 后台商品状态已同步最新页面内容。")
    lines.extend(
        [
            "- [ ] 确认站内修改已静置 **1–2 个工作日（24–48 小时）**，确保 Google 爬虫已抓取最新页面与政策。",
            "",
            "## 已通过复验的公开站点入口",
            "",
        ]
    )
    for m in post_summary.get("markets", []):
        lines.append(f"- `{m['market']}`：{m.get('actual_home_url', m.get('entry_url', ''))}（✅ 已验证）")
    lines.append("")
    return "\n".join(lines)


def _render_bilingual_appeal_md(store, diag, fix_log, post_summary):
    fact_data = store.read("store-facts.json") if store.file("store-facts.json").exists() else {"fields": {}}
    confirmed = facts.confirmed(fact_data) if fact_data.get("fields") else {}
    brand = confirmed.get("brand.display_name") or store.shop
    legal = confirmed.get("company.legal_name") or brand
    email = confirmed.get("company.support_email") or ""
    phone = confirmed.get("company.phone") or ""
    address = confirmed.get("company.public_contact_address") or confirmed.get("company.registered_address") or ""
    primary_url = ""
    if post_summary.get("markets"):
        primary_url = post_summary["markets"][0].get("actual_home_url", "")
    elif store.file("run-state.json").exists():
        primary_url = f"https://{store.read('run-state.json').get('primary_domain', store.shop)}"

    en_bullets = []
    zh_bullets = []
    for item in fix_log:
        action = str(item.get("action") or "").strip()
        area = str(item.get("area") or "storefront").strip()
        if action:
            en_bullets.append(f"- [{area}] {item.get('action_en') or action}")
            zh_bullets.append(f"- 【{area}】{action}")
    if not en_bullets:
        en_bullets.append("- Completed a full public storefront, policy, checkout, and structured product data verification across all active markets.")
        zh_bullets.append("- 已完成全市场公开站点、全部政策页、结账流程与商品结构化数据的全面复核与对齐。")

    v_names_en = ", ".join(v.replace("_", " ") for v in diag["violation_types"])
    v_names_zh = "、".join(VIOLATION_TYPES[v]["label_zh"] for v in diag["violation_types"])

    lines = [
        f"# {brand} GMC 申诉说明（中英对照）",
        "",
        "> 说明：若 GMC 界面仅提供一键「Request review / 申请复审」按钮而无申诉输入框，请直接按《GMC_复审前核对清单.md》等待 1–2 个工作日后点击复审；若需填写申诉表单或回复审核邮件，可直接复制下方英文正文。",
        "",
        "---",
        "",
        "## English Appeal Statement (Ready to Submit)",
        "",
        "Hello Google Merchant Center Review Team,",
        "",
        f"We are writing to request a review of our Merchant Center account for **{brand}** ({primary_url}), which was recently flagged for **{v_names_en}**.",
        "",
        "We have conducted a thorough audit of our live storefront, policies, checkout flow, and product data against Google Merchant Center policies and completed the following concrete improvements:",
        "",
        *en_bullets,
        "",
        "Our verified business details displayed consistently across our storefront footer, Contact Us, About Us, and policy pages are:",
        f"- **Legal Business Entity**: {legal}",
    ]
    if address:
        lines.append(f"- **Business Address**: {address}")
    if email:
        lines.append(f"- **Customer Support Email**: {email}")
    if phone:
        lines.append(f"- **Customer Support Phone**: {phone}")
    lines.extend(
        [
            f"- **Storefront URL**: {primary_url}",
            "",
            "All policy pages, shipping and return terms, checkout pricing, and product landing pages are now publicly accessible, accurate, and aligned with our Merchant Center settings. We kindly ask you to re-review our account and let us know if any additional verification is needed.",
            "",
            "Thank you for your time and assistance.",
            "",
            f"Best regards,\n{brand} Operations Team",
            "",
            "---",
            "",
            "## 中文对照版（供员工核对）",
            "",
            f"本次针对 **{brand}**（{primary_url}）触发的 **{v_names_zh}** 审核，我们已对照 Google Merchant Center 政策对全站公开页面、政策披露、结账流程及商品数据进行了逐项排查并完成以下真实整改：",
            "",
            *zh_bullets,
            "",
            f"目前网站页脚、联系我们、关于我们及全部政策页已统一展示对外经营主体 **{legal}** 及真实可核验的联系方式与透明物流退货条款，并已通过公开站点复验。恳请审核团队重新复查我们的账户。",
            "",
        ]
    )
    return "\n".join(lines)


def export_pack(store, case_id, payload):
    """Verify post-fix public storefront re-audit is P0/P1 clean, then export the 3 appeal deliverables."""
    intake_rel = f"appeals/{case_id}/intake.json"
    diag_rel = f"appeals/{case_id}/diagnosis.json"
    if not store.file(intake_rel).exists() or not store.file(diag_rel).exists():
        raise ValueError(f"申诉工单 {case_id} 尚未完成诊断，请先运行 appeal-diagnose")
    if not isinstance(payload, dict):
        raise ValueError("请提供复验导出参数对象")

    confirmed_by = str(payload.get("confirmed_by") or "").strip()
    if not confirmed_by:
        raise ValueError("导出申诉资料前需记录员工确认授权人（confirmed_by）")
    if payload.get("confirmation_evidence"):
        store.evidence(payload["confirmation_evidence"])

    intake = store.read(intake_rel)
    diag = store.read(diag_rel)
    fix_log = list(payload.get("fix_log") or [])

    had_site_blockers = (diag["counts"]["site_p0"] + diag["counts"]["site_p1"]) > 0
    if had_site_blockers and not fix_log:
        raise ValueError("诊断发现站内 P0/P1 问题，导出申诉资料前必须记录实际已完成的站内修复清单（fix_log）")

    post_summary = payload.get("post_audit_summary")
    if post_summary is None:
        if not store.file("evidence/audit/audit-summary.json").exists():
            raise ValueError("尚未找到整改后的最新公开站巡检报告，请先重跑 factory.py audit SHOP")
        post_summary = store.read("evidence/audit/audit-summary.json")

    post_checked = post_summary.get("checked_at")
    if not post_checked:
        raise ValueError("当前巡检报告缺少复验时间戳，请重新运行公开站全市场巡检")
    if had_site_blockers and instant(post_checked) < instant(diag["diagnosed_at"]):
        raise ValueError("当前巡检报告早于本次诊断时间，请在站内整改完成后重新运行公开站全市场巡检再导出申诉资料")

    remaining_blockers = [
        b for b in (post_summary.get("blocking_issues") or [])
        if b.get("severity") in {"P0", "P1"}
    ]
    if not post_summary.get("passed") or remaining_blockers:
        sample = "；".join(f"[{b.get('severity')}] {b.get('reason')}" for b in remaining_blockers[:3])
        raise ValueError(
            f"站内整改复验尚未清零（仍有 {len(remaining_blockers)} 个 P0/P1 阻断项），严禁提前提交 GMC 复审：{sample}"
        )

    out_dir = f"appeals/{case_id}"
    report_path = f"{out_dir}/GMC_拒审诊断与整改报告.md"
    checklist_path = f"{out_dir}/GMC_复审前核对清单.md"
    statement_path = f"{out_dir}/GMC_申诉说明_中英对照.md"

    with store.locked():
        store.text(report_path, _render_fix_report_md(diag, fix_log, post_summary, confirmed_by))
        store.text(checklist_path, _render_pre_submit_checklist_md(diag, post_summary))
        store.text(statement_path, _render_bilingual_appeal_md(store, diag, fix_log, post_summary))
        result = {
            "case_id": case_id,
            "shop_domain": store.shop,
            "status": "ready_to_submit",
            "exported_at": now(),
            "confirmed_by": confirmed_by,
            "post_audit_checked_at": post_checked,
            "fixes_completed": len(fix_log),
            "recommended_wait_window": diag["recommended_wait_window"],
            "deliverables": {
                "report": report_path,
                "checklist": checklist_path,
                "statement": statement_path,
            },
        }
        store.write(f"{out_dir}/export-summary.json", result)
        intake["status"] = "ready_to_submit"
        intake["exported_at"] = result["exported_at"]
        store.write(intake_rel, intake)
        _update_index(
            store,
            {
                "case_id": case_id,
                "created_at": intake["created_at"],
                "status": "ready_to_submit",
                "violation_types": diag["violation_types"],
                "appeal_attempt": diag["appeal_attempt"],
                "fixes_completed": len(fix_log),
            },
        )
        return result
