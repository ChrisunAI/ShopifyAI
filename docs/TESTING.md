# Shopify Store Factory V1.0 验收记录

2026-11-20。两家虚构店分别销售陶器（中文流程、法语站、欧元、中国仓→法国）和户外收纳（英语站、美元、美国仓→美国）。真实环境尚无指定的授权测试店。

## 实际执行

| 项目 | 测试结果 |
| --- | --- |
| 本地脚本 | Python 3.14 共 18 项通过。状态恢复、冲突拦截、缺货分支、证据门槛和跨店隔离均有断言。 |
| Codex 浏览器 | 能在当前 Codex 浏览器打开 Shopify 官方 Dawn 仓库。已登录 Shopify Admin 检查需指定授权店铺。 |
| Chrome 浏览器 | Playwright 对本地虚构店实跑 1440 和 390，参考页另跑 768。点开移动菜单、选择商品变体、进入演练购物车/结账。法国演练页在同一页面路径对比发货国、旧品牌和购买按钮的修正前后状态。 |
| SUNSaaS → Dawn | 实际读取本机原 Skill 和许可。浏览器采集生成规格，转换到另一家店的 Dawn 首页，验证模块顺序和布局改变、本店文案保留。见 [路径和适配细节](SUNSAAS.md)。 |
| Dawn | Shopify CLI 4.9.4，官方 Dawn v15.4.1（`9ccdacf81f175c7caeebc28348e50bcb02ef8fc7`）。两套补丁通过基线差异检查并成功打包。原版已有 2 个 schema 翻译错误与 10 个警告，补丁新增诊断为 0。 |
| ImageGen | 实际生成原始陶艺商标演练图，图像已检查并用于本地陶器首页。提示词为原创无字的炭黑碗轮廓与日出弧线，象牙白底。真实商品图逐 SKU 复核及 Shopify CDN 的 AI 元数据存留未测。 |
| GMC | 用当前官方帮助核对网站、退货和 Feed 规则。演练资料包通过事实版本、未处理 P0/P1 和最终确认校验，输出三件交接文件。尚未进入实际 GMC 界面验证账号字段、网站认领、实际 Feed 或审批。 |
| 员工安装 | 版本 ZIP 解压，验证 9 份有效 frontmatter、9 份中文配置和中文菜单。Codex 本地 app-server 在初始化阶段超时，桌面新会话 Skill 发现、GitHub 私有仓库发行及非技术员工盲测待验。 |

## PRD 场景

| 场景 | 证据及边界 |
| --- | --- |
| T01 中文新店 | 本地菜单、11 阶段及 A–D 停点模拟通过。 |
| T02 动态法域 | 实际找到波兰官方 KRS 与 CEIDG 路径。使用虚构主体测试未知结论，未查虚构主体的真实登记。 |
| T03 同公司多个域 | 模拟记录两条关联，不因数量改变风险定性。 |
| T04 美国仓→美国 | 运行模板、模拟配置读回、页面与 JSON 同值。 |
| T05 中国仓→法国 | 注册国 FR、仓库 CN、市场 FR、EUR 分开；定位法国/EU 规则来源。未在真实 Markets、结账验证。 |
| T06 单张正面图 | 只出原有主图计划，报告缺少角度。单测通过。 |
| T07 两种品类 | 两套不同区块顺序和商品图库，生成真实 Dawn 文件并打包。Chrome 实拍使用本地商店示例。 |
| T08 SUNSaaS 改造 | 真源路径和许可核对，三屏结构转换至 Dawn。Shopify 服务器渲染待验。 |
| T09 版权素材 | 参考测试丢弃原文和资产。没有授权证据拒绝精确适配，本次精确适配未在真实店铺试做。 |
| T10 错误发货文本 | 前态页面 `Expédition depuis USA`，修正为 `Expédition depuis Chine`。检查器定位、记录实际修改与复验，并交接中国发货。 |
| T11 旧品牌 | 页脚 `Old Demo Merchant` 替换成 `Atelier Rivage`，Chrome 复验。 |
| T12 登录失效 | 实际渲染本地登录视图和模拟阶段阻断/恢复。真实 Shopify 会话失效未测。 |
| T13 中断重跑 | 相同写入已读回时跳过，现场人为改值时阻断。 |
| T14 支付未开通 | 模拟支付/结账阻断。真实付款、测试模式和生产启用未测。 |
| T15 移动异常 | 390 px 浏览器截图中，商品购买按钮右缘从 493 px 修复到 183 px。移动菜单及购物路径可点击。 |
| T16 中文局部修改 | 独立 Skill 走查与状态回归。经营事实变更只失效受影响的检查和审批，保留无关企业核验。实际员工对话盲测待办。 |
| T17 严重性 | P0/P1 阻断导出。最终两个演练均 P0=0、P1=0、P2=1（本地 SEO 未取证）。 |
| T18 GitHub 安装 | 版本包与解压入口通过，私有 Release 待创建。 |
| T19 跨店 | 独立路径、证据以及错误店铺/域名拒绝通过。真实浏览器授权隔离未测。 |
| T20 GMC 资料 | 完整生成中文指引、商家资料和预审报告，旧版本资料自动拒绝重新交付。真实账户界面未测。 |

## 本机证据与复跑

- [法国首页 1440](../output/evidence/fr-home-1440.png)、[法国商品 390](../output/evidence/fr-product-390.png)、[美国首页 1440](../output/evidence/us-home-1440.png)。
- [发货及品牌修复前](../output/evidence/fr-shipping-before.png)、[修复后](../output/evidence/fr-shipping-after.png)、[购买按钮复查](../output/evidence/browser-readback.json)。
- [参考站转换](../output/evidence/reference/dawn-conversion.json)、[主题打包结果](../output/evidence/dawn-packages.json)。
- [法国演练 GMC 指引](../output/demo-runs/final/test-factory-fr.myshopify.com/delivery/v1/GMC_填写指引.md)、[全量测试日志](../output/evidence/test.log)。
- 开发运行 `python3 -m unittest discover -s tests -v`、`python3 scripts/demo.py prepare --dawn DAWN_PATH`、`node scripts/browser-demo.mjs`、`python3 scripts/reference_demo.py DAWN_PATH`、`python3 scripts/check_dawn.py DAWN_PATH`、`python3 scripts/demo.py rehearse --browser-evidence output/evidence/browser-readback.json` 及 `python3 scripts/release.py`。浏览器需要可用的 Playwright 和 Chrome，员工不执行这些命令。实机可使用 `FACTORY_PLAYWRIGHT` 指定已装模块，`FACTORY_CHROME_CHANNEL=chrome` 使用 Chrome。
- 本机私有目录和截图由复跑生成，不随员工源码包分发。

## 下一项验收

使用一间明确授权的 Shopify 测试店做真实闭环。由 Codex 连接、写入并刷新回读物流/退货和主题、逐 SKU 检查、在 Draft 和公开预览复查购物至支付前。由负责人确认 GMC 测试账户/界面与 Feed 字段，员工从解压到交接做一次盲测。复杂多仓/阶梯运价及不同域名市场仍依靠逐线路人工复验，统一字段自动比较主要覆盖同市场单一规则。

官方参考：[Shopify 主题草稿与上传](https://shopify.dev/docs/api/shopify-cli/theme/theme-push)、[Shopify 店铺政策](https://help.shopify.com/en/manual/checkout-settings/refund-privacy-tos)、[Google 商家政策](https://support.google.com/merchants/answer/6150127)、[Google 商品数据规范](https://support.google.com/merchants/answer/7052112)、[Google 退货政策设置](https://support.google.com/merchants/answer/14011730)、[波兰官方登记](https://www.gov.pl/web/gov/uzyskaj-informacje-z-krajowego-rejestru-sadowego)、[欧盟距离销售要求](https://europa.eu/youreurope/business/selling-in-eu/selling-goods-services/ecommerce-distance-selling/index_en.htm)。
