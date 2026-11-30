---
name: sf-gmc
description: 建站助手内部的 GMC 最新事实重读、中文逐字段注册指引与资料包导出。员工通过 sf-guide 进入。
---

# GMC 注册、运输与退货配置全套交接

在网站完成预审清零、授权发布并完成未登录公开复查后执行（已有在线老站可通过菜单 4 走只读交接）。

## 1. 导出前重读最新实况（确保零留白、零「待确认」）

- 重新核对公开网站与 Shopify 后台的最新信息，确保以下 **Google Merchant Center Next 全部必填与配置字段**均已在 `store-facts.json` 中确认且与公开站点 100% 一致（绝不包含后台注册主体或过期旧链接，也**绝不把「待确认」留给员工自己猜**）：
  1. **商家基础信息（Business info）**：品牌显示名、对外经营法定主体（中国主体须与营业执照英文名逐字一致）、注册法域与登记号、真实街道公开营业地址（含街道/城市/州省/邮编/国家，无 P.O. Box）、官网主域名 URL、客服页面 URL、域名客服邮箱（非免费邮箱）、可收短信/语音验证码的客服电话。
  2. **按目标国家配置的运输信息（Shipping policies）**：目标国家与币种、履约发货模式（当地主体本地仓直发 `1–2d` 处理 + `4–7d` 运输 vs 中国直发云途国际物流 `YunExpress` `1–2d` 处理 + `7–14d` 运输）、配送服务名（Standard Shipping）、实际发货地与承运商、**每日截单时间与时区（Order cutoff）**、**处理时间 Min–Max 工作日 + 处理工作日**、**运输时间 Min–Max 工作日 + 承运工作日**、预计总送达时效、运费规则、税费/VAT/清关说明、公开配送政策 URL。
  3. **按目标国家配置的退货与退款政策（Return policies）**：目标国家、接受退货（Yes，同时明确覆盖买家改变主意与破损瑕疵）、**公开退货政策 URL（Google 自动抓取校验）**、退货期限天数与起算日、退货方式（By mail）、接受商品状态与排除项、退货运费承担（瑕疵 vs 改变主意）、**退货标签方式（`label_source`）**、**补货费（`restocking_fee`，默认 0）**、**完整退货仓库地址（从私有退货地址文件读取并拆解）**、**退款处理时间（具体工作日天数）**与原路退款方式。
  4. **结账支付、隐私/税费与 Feed 同步核对**：实际启用的支付方式清单、**确认已开启免注册访客结账（Guest Checkout）**、欧盟/英国站已开启 Cookie banner 与含 VAT/GST 标价开关、美国站 Sales tax 提示、开启 Automatic Item Updates 与无条码商品 `identifier_exists = no` 说明、**商品 Feed 核心属性核对（Vendor/Brand 无竞品名、唯一 SKU、非零合理重量与打包尺寸、Shopify Taxonomy 类目映射、全套商品图纯净无 Logo/无水印）**、多国家/多语言 Feed 目标国家与子目录着陆页核对、全部公开政策 URL 列表。
- 若发现网站已修改、已切换发布新主题或上述任意字段仍空缺，先同步/补齐事实并用**当前线上主题 ID** 刷新公开复查与发布绑定后再导出，确保 `factory.py gmc` 一次通过。

## 2. 生成并主动交付三份资料

运行 `python3 scripts/factory.py gmc SHOP` 导出至 `stores-private/<SHOP>/delivery/vN/`，并在聊天中主动给出三个本地可打开文件及清晰中文说明：
1. **《GMC 填写指引》**（`GMC_填写指引.md`）：严格按 **Google Merchant Center Next 真实 5 步界面** 编排的逐格照抄手册：
   - 第一步：GMC 账号注册与 Business info（含地址拆解、网站验证认领与电话验证）
   - 第二步：按目标国家设置 Shipping policies（截单时间、处理时间+处理工作日、运输时间+承运工作日、运费与政策 URL）
   - 第三步：按目标国家设置 Return policies（退货政策 URL、退货窗口、退货方式、运费承担、退货标签、补货费、**完整退货地址与拆解**、退款处理时间）
   - 第四步：美国站 Sales tax 提示（如适用）与全套公开页面 URL 清单
   - 第五步：Shopify **Google Shopping Feed** 插件连接与商品同步复查清单
2. **《GMC 商家资料》**（`GMC_商家资料.json`）：含 `gmc_shipping_setup`、`gmc_return_setup`、`business_address_parsed` 的完整结构化档案与证据溯源。
3. **《GMC 预审报告》**（`GMC_预审报告.md`）：预审通过结论、已修复记录与遗留 P2 建议（如有）。

## 3. 明确告知员工后续操作（交接边界与最终收口）

1. 按《GMC 填写指引》第 1–4 步，在 Google Merchant Center 依次完成账号注册、网站认领、电话验证、各国家运输政策与退货政策设置；
2. 全部设置完成后，按第 5 步打开 Shopify 后台的 **Google Shopping Feed** 插件连接该 GMC 账户、同步商品，并在 GMC `Products → Needs attention` 核对商品状态、主图、价格与库存。
3. 交付资料包时，按 `sf-guide` 贴出最终 **7 步进度地图**，并明确告知后续如遇 GMC 审核或商品报错，可直接回复 `5`（或发送截图说「GMC 申诉」）进入定向排查与整改。

*提示：内部预审通过旨在最大程度规避常见拒审原因，最终审核结果仍以 Google 官方为准。*
