import re

from . import facts, qa
from .rules import GOOGLE, require_identity_clear
from .storage import now, instant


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


def _split_address_hint(address):
    """Best-effort structured breakdown of a postal address (US/CA/AU/UK/EU) to help employees fill GMC address form inputs."""
    raw = " ".join(str(address or "").strip().splitlines())
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) >= 4:
        # e.g. "1901 Mallard Dr, London, KY 40741, United States" or "10 Queen St, Toronto, ON M5H 2N2, Canada"
        state_zip = parts[2].split()
        state = state_zip[0] if state_zip else parts[2]
        postal = " ".join(state_zip[1:]) if len(state_zip) > 1 else ""
        return dict(full=raw, street=parts[0], city=parts[1], state=state, postal_code=postal, country=parts[-1])
    if len(parts) == 3:
        # e.g. "10 Downing St, London SW1A 2AA, United Kingdom" or "Friedrichstr. 10, 10117 Berlin, Germany"
        mid = parts[1]
        eu_match = re.match(r"^(\d{4,5})\s+(.+)$", mid)
        uk_match = re.match(r"^(.+?)\s+([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})$", mid, re.I)
        if eu_match:
            return dict(full=raw, street=parts[0], city=eu_match.group(2), state="", postal_code=eu_match.group(1), country=parts[2])
        if uk_match:
            return dict(full=raw, street=parts[0], city=uk_match.group(1), state="", postal_code=uk_match.group(2).upper(), country=parts[2])
        return dict(full=raw, street=parts[0], city=mid, state="", postal_code="", country=parts[2])
    return dict(full=raw)


def _days_range(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return int(value[0]), int(value[1])
    nums = [int(n) for n in re.findall(r"\d+", str(value or ""))]
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], nums[0]
    return None, None


def _fee_description(fee_val):
    if isinstance(fee_val, dict) and {"amount", "currency"} <= fee_val.keys():
        amt = str(fee_val["amount"]).strip().replace(",", ".")
        cur = str(fee_val["currency"]).upper()
        try:
            if float(amt) == 0.0:
                return f"0 {cur}（在 GMC 选择「Free shipping / 免运费（所有订单免费）」）"
        except ValueError:
            pass
        return f"{amt} {cur}（在 GMC 选择「Flat rate / 固定运费」填入 {amt} {cur}）"
    return format_value(fee_val)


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


def export(store):
    with store.locked():
        run, data = store.read("run-state.json"), store.read("store-facts.json")
        require_identity_clear(store)
        report = store.read("qa-public.json")
        capture = store.read("capture-public.json")
        current = qa.compare(store, capture)
        if (not report["passed"] or not current["passed"] or report["capture_hash"] != current["capture_hash"]
                or not qa.fresh(current["completed_at"]) or data["pending_sync"]):
            raise ValueError("公开复查过期、存在阻断或经营资料有未同步变更")
        approval = run["approvals"].get("D", {})
        public = run["phases"].get("public", {})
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
                transit_business_days=fields.get("shipping.transit_business_days", ["Mon", "Tue", "Wed", "Thu", "Fri"]),
                total_estimated_days=[min_h + min_t, max_h + max_t] if None not in (min_h, max_h, min_t, max_t) else None,
                shipping_fee=fields.get("shipping.fee"),
                duties=fields.get("shipping.duties"),
                shipping_policy_url=policy_map.get("shipping", ""),
            )
            gmc_return_setup[country] = dict(
                target_country=country,
                accept_returns=True,
                return_policy_url=policy_map.get("returns", ""),
                return_window_days=fields.get("returns.window_days"),
                return_window_starts_from=fields.get("returns.starts_from"),
                return_method=fields.get("returns.method"),
                accepted_condition=fields.get("returns.conditions"),
                exclusions=fields.get("returns.exclusions"),
                return_shipping_cost=fields.get("returns.shipping_payer"),
                return_label_source=fields.get("returns.label_source", ""),
                restocking_fee=fields.get("returns.restocking_fee", "0 (No restocking fee)"),
                return_destination_country=fields.get("returns.destination_country") or country,
                return_address=return_addr_text,
                return_address_parsed=_split_address_hint(return_addr_text),
                refund_processing_time=fields.get("returns.refund_timeline"),
                refund_method=fields.get("returns.refund_method"),
            )

        company = {key.removeprefix("company."): val for key, val in values.items() if key.startswith("company.")}
        website_url = f"https://{run['primary_domain']}"
        first_market = next(iter(markets), "")
        contact_url = report["policy_urls"].get(first_market, {}).get("contact", f"{website_url}/pages/contact")
        business_addr_parsed = _split_address_hint(company.get("public_contact_address") or company.get("registered_address", ""))

        output = dict(
            mode=run["mode"],
            status="demo_only" if run["mode"] == "demo" else "internal_review_passed",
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
            policies=report["policy_urls"],
            sources={key: dict(source=entry["source"], verified_at=entry["verified_at"], evidence_ref=entry["evidence_ref"])
                     for key, entry in data["fields"].items() if entry["status"] == "confirmed"},
            evidence={"review": "qa-public.json", "capture": "capture-public.json"},
        )

        # 生成员工可直接逐格照抄的 GMC Next 全流程注册 + 运输 + 退货操作手册
        lines = [
            f"# {output['brand']} — GMC 注册、运输与退货逐字段填写指引",
            "",
            "> **提示**：" + ("仅供虚构演练。" if run["mode"] == "demo" else "本站已通过内部 GMC 虚假陈述预审与公开站复查（最终审核结果由 Google 官方决定）。请严格按以下 5 步逐字段录入 Google Merchant Center，**切勿填写 Shopify 后台的国内/私人注册主体**。"),
            "",
            "---",
            "",
            "## 第一步：GMC 账号注册与商家基础信息（Settings → Business info）",
            "",
            "登录 [Google Merchant Center](https://merchants.google.com/)，进入 **Settings → Business info（商家信息）** 按下表逐格填写：",
            "",
            "| GMC 界面字段 | 请照抄填写的内容 | 填写说明 |",
            "| --- | --- | --- |",
            f"| **Business display name（商家显示名）** | `{output['brand']}` | 必须与网站顶部 Logo 及页脚品牌名完全一致 |",
            f"| **Legal business name（法律经营主体）** | `{company['legal_name']}` | 注册法域：{company['jurisdiction']} · 登记号：{company['registration_id']} |",
            f"| **Business address（商家地址）** | `{company['public_contact_address']}` | 与网站页脚和 Contact Us 完全一致 |",
        ]
        if business_addr_parsed.get("street"):
            lines += [
                f"| ↳ 拆解参考（Street / City / State / ZIP / Country） | Street: `{business_addr_parsed['street']}` · City: `{business_addr_parsed['city']}` · State: `{business_addr_parsed['state']}` · Postal: `{business_addr_parsed['postal_code']}` · Country: `{business_addr_parsed['country']}` | 供按格录入 GMC 地址表单 |",
            ]
        lines += [
            f"| **Registered address（注册地址，KYC 备查）** | `{company['registered_address']}` | 如 Google 要求主体核验时核对 |",
            f"| **Online store URL（商店网址）** | `{website_url}` | 录入后点击 **Verify & Claim（验证并认领）**，推荐用 Shopify Google 渠道或 `<meta>` HTML 标签验证 |",
            f"| **Customer service URL（客服页链接）** | `{contact_url}` | 顾客联系入口 |",
            f"| **Customer service email（客服邮箱）** | `{company['support_email']}` | 域名邮箱，勿填个人 Gmail/QQ 邮箱 |",
            f"| **Phone number（电话验证）** | `{company['phone']}` | 在 GMC 选择短信（SMS）或语音（Voice call）接收验证码完成验证 |",
            f"| **Accepted payment methods（结账支付方式）** | `{format_value(output['payment_methods'])}` | 需与结账页实际可选通道 100% 一致 |",
            "",
            "---",
            "",
            "## 第二步：设置各目标国家运输信息（Products & store → Shipping and returns → Shipping policies）",
            "",
            "账号信息保存后，进入 **Products & store → Shipping and returns → Shipping policies → Add shipping policy**，按销售国家逐项录入：",
            "",
        ]

        for country, ship in gmc_shipping_setup.items():
            total_str = f"{ship['total_estimated_days'][0]}–{ship['total_estimated_days'][1]} 个工作日" if ship["total_estimated_days"] else "按处理 + 运输合计"
            lines += [
                f"### 运输配置 — 目标国家：{country}（币种：{ship['currency']}）",
                "",
                "| GMC Shipping 界面字段 | 请照抄填写的内容 | 说明 |",
                "| --- | --- | --- |",
                f"| **Country / Region（目标国家）** | `{country}` | 语言：`{markets[country].get('language', '')}` · 币种：`{ship['currency']}` |",
                f"| **Delivery service name（配送服务名）** | `{ship['service_name']}` | 与 Shopify 结账页运费名称保持一致 |",
                f"| **Fulfillment mode（履约模式）** | `{ship['fulfillment_mode']}` | 必须与网站 Shipping Policy & About Us 披露完全一致，切勿伪装本地仓 |",
                f"| **Origin country / Dispatch（实际发货地）** | `{ship['origin_country']}` | 发货仓备注：{ship['origin_warehouse_note']} |",
                f"| **Carriers（承运商）** | `{format_value(ship['carriers'])}` | 与网站 Shipping Policy 一致 |",
                f"| **Order cutoff time（每日截单时间与时区）** | `{ship['order_cutoff_time']}` · 时区 `{ship['order_cutoff_timezone']}` | 截单前下单当天开始处理 |",
                f"| **Handling time（处理时间 Min–Max）** | `{ship['min_handling_days']}` – `{ship['max_handling_days']}` 个工作日 | 拆填 Min=`{ship['min_handling_days']}`，Max=`{ship['max_handling_days']}` |",
                f"| **Handling business days（处理工作日）** | `{', '.join(ship['handling_business_days'])}` | 仓库实际履行订单的工作日 |",
                f"| **Transit time（运输时间 Min–Max）** | `{ship['min_transit_days']}` – `{ship['max_transit_days']}` 个工作日 | 拆填 Min=`{ship['min_transit_days']}`，Max=`{ship['max_transit_days']}` |",
                f"| **Transit business days（承运工作日）** | `{', '.join(ship['transit_business_days'])}` | 承运商运输派送工作日 |",
                f"| **Total estimated delivery（预计总时效核对）** | `{total_str}` | 必须与网站配送页和商品页一致 |",
                f"| **Shipping cost（运费规则）** | {_fee_description(ship['shipping_fee'])} | 必须与 Shopify 结账页实测完全一致 |",
                f"| **Taxes & duties（税费/关税说明）** | {ship['duties']} | 跨境/本土税费披露 |",
                f"| **Shipping policy URL（配送政策链接）** | `{ship['shipping_policy_url']}` | 公开免登录 HTTP 200 |",
                "",
            ]

        lines += [
            "---",
            "",
            "## 第三步：设置各目标国家退货与退款政策（Products & store → Shipping and returns → Return policies）",
            "",
            "进入 **Products & store → Shipping and returns → Return policies → Add return policy**，按下表逐项填写（Google 会抓取你填写的退货政策 URL 并逐条核对一致性）：",
            "",
        ]

        for country, ret in gmc_return_setup.items():
            ret_parsed = ret["return_address_parsed"]
            label_note = ret["return_label_source"] or "改变主意退货由顾客自行准备退货面单；商品质量/破损/错发由客服邮件提供预付退货面单"
            lines += [
                f"### 退货与退款配置 — 目标国家：{country}",
                "",
                "| GMC Return policy 界面字段 | 请照抄填写的内容 | 说明 |",
                "| --- | --- | --- |",
                f"| **Target country（适用国家）** | `{country}` | 可按国家单独建退货政策 |",
                "| **Accept returns（是否接受退货）** | `Yes`（接受退货） | 与网站政策一致 |",
                f"| **Return policy URL（网站退货政策链接）** | `{ret['return_policy_url']}` | **必填**，Google 自动抓取校验，须公开免登录访问 |",
                f"| **Return window（退货天数与起算）** | `{ret['return_window_days']} days`（自 `{ret['return_window_starts_from']}` 起算） | 在 GMC 填 `{ret['return_window_days']}` 天 |",
                f"| **Return method（退货方式）** | `By mail`（邮寄退回） | 完整说明：{ret['return_method']} |",
                f"| **Product condition（接受的商品状态）** | `New / Unused` | 网站条件：{ret['accepted_condition']}（排除项：{ret['exclusions']}） |",
                f"| **Return shipping cost（退货运费承担）** | {ret['return_shipping_cost']} | 改变主意选 Customer responsibility / 质量问题选 Free |",
                f"| **Return shipping label（退货标签方式）** | {label_note} | GMC 勾选「Customer responsibility / 邮件指引」并保证与政策一致 |",
                f"| **Restocking fee（补货费/手续费）** | `{ret['restocking_fee']}` | 若不收补货费，GMC 填 `0` |",
                f"| **Return address（退货仓库地址）** | `{ret['return_address']}` | 退回国家：`{ret['return_destination_country']}` |",
            ]
            if ret_parsed.get("street"):
                lines += [
                    f"| ↳ 退货地址拆解（Street / City / State / ZIP / Country） | Street: `{ret_parsed['street']}` · City: `{ret_parsed['city']}` · State: `{ret_parsed['state']}` · Postal: `{ret_parsed['postal_code']}` · Country: `{ret_parsed['country']}` | 供逐格填入 GMC 退货地址表单 |",
                ]
            lines += [
                f"| **Refund processing time（处理退款时间）** | {ret['refund_processing_time']} | 收到退货验货后的退款处理天数 |",
                f"| **Refund method（退款方式）** | {ret['refund_method']} | 原支付方式原路退回 |",
                "",
            ]

        lines += [
            "---",
            "",
            "## 第四步：税费提示与全站公开政策 URL 清单",
            "",
        ]
        if "US" in markets:
            lines += [
                "- **美国站 Sales tax 设置**：如目标市场包含美国，请在 GMC 的 **Settings → Sales tax** 中按公司实际注册州及经济关联（Economic Nexus）配置税率，确保与 Shopify 后台 **Settings → Taxes and duties** 一致。",
                "",
            ]
        if any(c in markets for c in ("DE", "FR", "PL", "IT", "ES", "NL", "BE", "AT", "SE", "IE")):
            lines += [
                "- **欧盟站合规提示（DE/FR/PL 等）**：欧盟价格通常需含 VAT（或明确披露含税/清关方式）；确保页脚已露出法定 `Impressum / Mentions légales` 与 14 天 `Widerrufsbelehrung / Droit de rétractation` 页面链接，并与 GMC 退货政策一致。",
                "",
            ]
        if "GB" in markets:
            lines += [
                "- **英国站（UK/GB）合规提示**：确保商品页与结账页英镑含税展示一致，并保留英国《消费者权益法 2015》及 14 天法定取消权披露。",
                "",
            ]
        if "CA" in markets:
            lines += [
                "- **加拿大站（CA）合规提示**：确认 CAD 标价、GST/HST/PST 税费及跨境清关口径与 Shopify 结账页完全一致。",
                "",
            ]
        if "AU" in markets:
            lines += [
                "- **澳大利亚站（AU）合规提示**：确认 AUD 含 GST 标价口径一致，且条款与退货页保留《澳大利亚消费者法（ACL）》法定保障声明。",
                "",
            ]
        for country, urls in output["policies"].items():
            lines += [f"### {country} 公开页面 URL 对照", ""]
            lines += [f"- **{page}**：`{link}`" for page, link in urls.items()] + [""]

        reg_country = qa.normalize("company.registration_country", company.get("registration_country", "")) if company.get("registration_country") else ""
        if reg_country == "CN":
            lines += [
                "- **中国主体跨境直发 GMC 审核重点**：请确保 GMC **Business info** 中填写的法定公司英文名、注册地址及联系地址与营业执照和网站底部 `.sf-entity-box` **逐字一致**；运输设置如实按 **1–2 个工作日处理 + 7–14 个工作日运输（云途国际物流 YunExpress）** 录入，**严禁在 GMC 或网站上伪装美国/欧洲本地仓**；跨境退货地址与运费承担须与退货政策页 100% 一致。",
                "",
            ]
        lines += [
            "- **GMC Next 身份与合规核验材料备查**：如 Google 触发商家身份验证，请准备好对应对外经营主体的**营业执照/公司注册证明**、**账户代表身份证件**、**商业地址证明**（如水电/银行账单），并确认网站使用的客服邮箱为域名邮箱（非 `@gmail.com`/`@qq.com`）且地址非 P.O. Box。",
            "",
            "---",
            "",
            "## 第五步：连接 Shopify 同步商品与 GMC 诊断复查",
            "",
            "1. 完成以上 GMC 商家信息、网站认领、电话验证、运输政策和退货政策后，打开 Shopify 后台的 **Google Shopping Feed**（或官方 Google & YouTube）插件。",
            "2. 连接刚才创建好的 GMC 账户，选择对应的目标国家、语言与币种，开启商品同步（欧盟/英国/澳大利亚站须确保商品标价已含 VAT/GST；美国/加拿大站按州/省在结账页显示税费）。",
            "3. 建议在 GMC 中开启 **Automatic Item Updates（自动商品更新）**，借助店铺商品页原生 Schema.org JSON-LD 结构化数据防止价格/库存误报不匹配；如商品无品牌条码（GTIN/MPN），在 Feed 中如实设置 `identifier_exists = no`。",
            "4. **商品 Feed 必检属性核对清单（对应 Shopify 商品编辑页）**：",
            "   - **Brand / Vendor**：全店商品 Vendor 与 JSON-LD `brand` 必须 100% 为当前店铺品牌名，严禁残留供应商或其他店铺/竞品品牌名；",
            "   - **SKU & 类目**：所有变体均已设置规范唯一 SKU，且已归类至正确的 Shopify Standard Product Category（自动映射 `google_product_category`）；",
            "   - **Shipping Weight & Packed Dimensions**：所有实体商品已填写真实或同类调研合理区间内的非零重量与打包尺寸（严禁 `0.0 lb/kg` 或留空）；",
            "   - **主图合规红线**：全套商品图 ≥ `1200×1200`、纯净实拍、无中文、无旧店铺品牌文字、**不叠加任何店铺 Logo、水印或促销贴片**，彻底规避 GMC `Promotional overlay on image` 拒审。",
            "5. 同步完成后进入 GMC **Products → Needs attention（需要关注）**，逐项复查：",
            "   - 所有在售商品及变体均已同步，价格、币种、库存状态与着陆页 JSON-LD 完全一致（无 `$0.00` 或缺货误标）；",
            "   - GMC 运输时效（处理 + 运输）/运费与退货天数/面单/补货费/退货地址与网站公开政策页逐字一致；",
            "   - 若店铺开通了多个国家/语言市场，请在 GMC 中分别为各目标国家配置对应语种与币种的 Feed，并核对着陆页 URL 前缀与币种匹配。",
            "",
            "## 官方参考文档",
            "",
        ]
        lines += [f"- [{key}]({value})" for key, value in GOOGLE.items()]

        revision_dir = f"delivery/v{data['version']}"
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
