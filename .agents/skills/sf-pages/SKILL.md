---
name: sf-pages
description: 建站助手内部的 GMC 必备政策、独立页面（About/Contact/Payment/FAQ）与网站主/页脚导航全套落地。员工通过 sf-guide 进入。
---

# 页面、政策与导航全套落地（旗舰阅读质感 + 零残句漏洞 + 折叠 FAQ + GMC 必备）

核心铁律：**绝不能只填 Shopify 后台 Settings → Policies，也绝不能交出东拼西凑、存在残句、双句点或孤立卡片的粗糙页面！** 必须一次性高质量完成 **① Shopify 内置政策、② 品牌级排版与充实严谨内容的 Online Store 全套独立页面（含交互式折叠 FAQ）、③ 顶部主导航与 4 列严格统一的原生页脚导航**，达到世界级独立站阅读质感与 GMC 合规标准。

## 1. 生成品牌级目标市场页面包（`pages-draft` / `pages`）

- 全部商业事实唯一取自已确认的 `store-facts.json`；**严禁泄露 Shopify 后台注册主体或私人联系方式**；非中文市场零中文残留、零模板占位词。
- **严谨文案质量铁律（系统代码同步硬校验）**：
  - **严禁半句/断链残句**：不得出现结尾悬空的 `See our`、悬空冒号 `:` 或分号 `;`（严禁直接复制 Shopify 默认隐私模板后漏掉列表项！），也不得出现缺失主语的小写字母开头残句（如 `explains how personal information is handled.`）；
  - **严禁标点与格式瑕疵**：公司法定名带句点（如 `Inc.`、`Ltd.`）时不产生双句点 `..`；免运费在顶部摘要卡展示为自然易读的 `Free ($0 USD)` / `Gratuit` / `Kostenlos` 而非生硬的 `0 USD`；
  - **摘要卡片列数均衡**：政策页顶部 `.sf-summary-grid` 桌面端自动按 2/3/4 列均衡对齐（彻底杜绝 3+1 孤立掉行卡片！）。
- 运行 `python3 scripts/factory.py pages-draft SHOP COUNTRY --assortment "<基于本店真实商品品类的2-3句精准英文/当地语品牌产品定位>"` 一键生成全套品牌级页面与导航蓝图（支持 EN / FR / DE / PL，自动内置顶部品牌色条摘要卡片 `.sf-summary-grid`、折叠手风琴 FAQ `.sf-faq-list` 和胶囊式相关链接 `.sf-related-links`）；如需进一步定制，可在此基础上编辑后运行 `factory.py pages SHOP COUNTRY input.json`。
- **各核心页面必须达到的旗舰标准**：
  1. **About Us（`/pages/about-us`）**：**严禁写成两句干瘪套话！** 必须包含至少 **4 个充实章节**：① 品牌使命与解决的真实生活痛点；② 主营产品系列特色与选品/参数透明标准（紧扣本店真实商品品类）；③ 透明定价、配送履约与售后承诺；④ 对外经营主体披露与客服联系入口。
  2. **FAQ（`/pages/faq`）**：**必须使用交互式折叠手风琴样式（`<details class="sf-faq-item"><summary class="sf-faq-q"><h2>...</h2><span class="sf-faq-icon">+</span></summary><div class="sf-faq-a">...</div></details>`）**，严禁把问答平铺成一整页纯文本！至少覆盖 **6–7 个买家高频问题**（配送时效与运费、每日截单与物流追踪、30 天退货步骤、破损/错发处理、退款时效与方式、支付方式与安全、产品选购/尺寸客服咨询）。
  3. **Contact Us（`/pages/contact`）**：绑定 Shopify 原生 `contact` 表单模板，顶部配有 3 列等宽结构化摘要卡（经营主体、客服邮箱、电话），正文写清“售前选品/售后订单分别提供什么信息可更快处理”，并展示完整公开商业地址。
  4. **Shipping Policy / Return & Refund Policy / Payment Policy**：顶部均自动带均衡的 **At-a-Glance 重点信息摘要卡片**（4 列/3 列/2 列无孤儿卡），正文条理清晰、语气自然可信、与 Shopify 后台及结账页 100% 一致。
  5. **Privacy Policy & Terms of Service**：逻辑严谨完整、句段完整流畅（包含清晰的数据收集类别说明、用途、第三方服务商、Cookies、数据留存与消费者权利，零断句零悬空冒号！）。
  6. **欧洲法定页**：面向 DE / FR / PL 时自动补建 `Legal Notice / Impressum` 与 `Right of Withdrawal`。

## 2. 双轨同步写入 Shopify 后台

- **A. Shopify 内置政策（`Settings → Policies`，用于结账页 `/policies/*`）**：关闭自动模板覆盖，逐项写入 `Shipping Policy`、`Refund & Return Policy`、`Privacy Policy`、`Terms of Service`、`Contact Information`（均为对外经营主体）。
- **B. Online Store 独立页面（`Online Store → Pages`，全部设为 Visible）**：以 HTML 源码模式（Code View）写入 `body_html`（完整保留 `<details>` 折叠标签与 `.sf-summary-grid` 摘要卡片样式！），逐一发布 `About Us`、`Contact Us`（用 `contact` 模板）、`Payment Policy`、`FAQ` 以及与内置政策正文同步的 4 个独立政策页（欧洲站加法定页）。

## 3. 配置网站主导航与 4 列原生合规页脚（`Online Store → Navigation` + `footer_columns`）

- **顶部主导航（Header / Main Menu）**：清晰克制，本地化语言：`Home` → `Shop All`（或核心商品分类）→ `About Us` → `FAQ` → `Contact`（法/德/波兰自动用当地语）。
- **在 Shopify 后台创建 3 个独立页脚菜单，并通过 `design` 蓝图的 `footer_columns` 绑定到 Dawn 原生 Footer 4 列网格（绝不手改 `footer.liquid` 塞自定义 HTML！）**：
  - **第 1 列（自动注入 `sf_public_contact`）**：**品牌名 + 对外经营主体（`company.legal_name`）+ 公开邮箱 + 电话 + 公开商业地址**；
  - **第 2 列（`Shop` 菜单）**：全部商品及各主推商品系列入口；
  - **第 3 列（`Customer Care` 菜单）**：`Contact`、`FAQ`、`Shipping Policy`、`Return & Refund Policy`、`Payment Policy`；
  - **第 4 列（`Company & Legal` 菜单）**：`About Us`、`Privacy Policy`、`Terms of Service`（及适用法定页 / 隐私选择入口）。
- 确认 Dawn Footer 已开启支付图标显示，且 4 列全部位于支付图标与版权栏上方、字体大小与链接样式 100% 统一。

## 4. 逐页视觉与交互实测回读

- 在草稿前台逐一点击顶部与页脚全部链接，确认 HTTP 200、**FAQ 折叠展开交互正常**、**摘要卡片均衡无掉行孤卡**、**Privacy/Terms 无残句或双句点**、**About Us 内容饱满**、无 404 且与内置政策一致。
