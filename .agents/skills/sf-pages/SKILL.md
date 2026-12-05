---
name: sf-pages
description: 建站助手内部的 GMC 必备政策、独立页面（About/Contact/Payment/FAQ）与网站主/页脚导航全套落地。员工通过 sf-guide 进入。
---

# 页面、政策与导航全套落地（旗舰阅读质感 + 零残句漏洞 + 折叠 FAQ + GMC 必备）

核心铁律：**绝不能只填 Shopify 后台 Settings → Policies，也绝不能交出东拼西凑、存在残句、双句点或孤立卡片的粗糙页面！** 必须一次性高质量完成 **① Shopify 内置政策、② 品牌级排版与充实严谨内容的 Online Store 全套独立页面（含交互式折叠 FAQ）、③ 顶部主导航与 4 列严格统一的原生页脚导航**，达到世界级独立站阅读质感与 GMC 合规标准。

## 1. 生成国家法规 + 品类自适应的品牌级政策与页面包（`pages-draft` / `pages`）

- 全部商业事实唯一取自已确认的 `store-facts.json`；**严禁泄露 Shopify 后台注册主体或私人联系方式**；非中文市场零中文残留、零模板占位词（含 `[INSERT ...]` 方括号占位符）。
- **严谨文案与经营主体披露铁律（系统代码同步硬校验）**：
  - **每页必备经营主体披露卡（自动渲染 `.sf-entity-box`）**：About Us、Contact Us、Shipping、Return & Refund、Privacy、Terms、Payment、Legal Notice 与 Right of Withdrawal 底部自动生成结构化 **Business & Contact Information** 卡片（品牌名、对外法定经营主体、注册法域/编号、公开商业地址、可点击客服邮箱与电话、工作日与截单时区），并在纯白 `#FFFFFF` 杂志级阅读画布上呈现，绝不出现粉色/有色整页背景！
  - **按目标国家与发货模式（本土仓 vs 中国直发）自动适配法定条款与小语种策略**：系统按 `COUNTRY` 与 `origin` 内置 7 国原生语言一键生成（**EN / FR / DE / PL / ES / IT / NL**）；若目标市场属于其他小语种（如瑞典 `sv`、丹麦 `da`、芬兰 `fi`、挪威 `no`、葡萄牙 `pt`、捷克 `cs`、日本 `ja` 等），系统会拦截自动英文回退，需改走**「本地法规骨架 + 目标语母语级精译 + 独立母语校验」双轨闭环**后通过 `pages` 命令落盘，**严禁向小语种市场输出英文敷衍页面**！自动区分**当地主体仓本土直发**（1–2 工作日处理 + 4–7 工作日运输，无国际清关）与**中国直发**（云途国际物流 YunExpress，1–2 工作日处理 + 7–14 工作日运输，清关后当地尾程派送 + 透明关税/VAT 说明），并注入目标国法定条款——**美国**（FTC 延迟发货规则、CCPA/CPRA 多州隐私权/GPC/COPPA）、**英国**（Consumer Rights Act 2015、14 天取消权、UK GDPR/ICO）、**加拿大**（PIPEDA/CASL/OPC）、**澳大利亚**（ACL 强制法定保障声明、Privacy Act 1988/OAIC）、**德/法/波/西/意/荷及全部欧盟国**（GDPR/DSGVO/RGPD/RODO/LOPDGDD/AVG、2–3 年法定质保、自动补建法定 `Impressum / Mentions légales / Aviso legal / Note legali / Juridische vermelding` 与 14 天法定撤回页）。
  - **按本店真实产品品类、品牌语调与专属品牌故事自动适配（防同品类千店一面！）**：运行 `python3 scripts/factory.py pages-draft SHOP COUNTRY --category <品类> --voice <editorial|minimal|warm|technical> --brand-story "<结合本店真实产品定位、设计初心与选品标准的2-3句原创目标语品牌叙事>" --assortment "<基于本店真实商品品类的2-3句精准目标语产品线介绍>"`（系统会自动继承 `market.<COUNTRY>.market_path` 与当前蓝图原型对应的品牌语调 `voice`；**每次建站必须为该品牌写出独一无二的 `--brand-story` 与 `--assortment`，严禁同品类多店直接复用默认模板段导致 About Us 雷同！**）。法定条款骨架仍由系统自动按 8 大品类与目标国法规精准生成，兼顾 100% GMC 合规与一店一格的品牌人格！
  - **严禁半句/断链残句与标点瑕疵**：不得出现结尾悬空的 `See our`、悬空冒号 `:` 或分号 `;`、缺失主语的小写字母开头残句，或直接复制 Shopify 隐私模板残留的悬空 `"contact details provided below"`；公司名带 `Inc.`/`Ltd.` 自动去双句点 `..`；免运费展示为 `Free ($0 USD)`；摘要卡片 `.sf-summary-grid` 桌面端自动均衡对齐无孤卡。
- **各核心页面必须达到的旗舰 GMC 标准（严禁手写缩水版绕过 `pages-draft`！）**：
  1. **About Us（`/pages/about-us`）**：**顶部配 4 列经营概览卡 + 正文至少 5 个充实章节 + 底部结构化经营主体披露卡**——① 品牌故事与透明零售使命（绝不虚构成立年份）；② 主营产品系列与真实品类选品/质检标准；③ 透明定价与退换保障；④ 真实发货地、处理/运输时效、承运商与客服响应；⑤ **完整对外经营主体法定名、注册法域、公开商业地址、客服邮箱、客服电话与工作时间**。
  2. **FAQ（`/pages/faq`）**：**必须使用交互式折叠手风琴样式（`<details class="sf-faq-item">`）**，覆盖 **8–9 个买家高频问题**（配送时效与运费、截单与追踪、发货前改址/取消、退货步骤、破损/错发处理、退款时效与方式、支付与安全、**本品类专属选型/尺码/测量/成分指南**、运营主体与客服联系）。
  3. **Contact Us（`/pages/contact`）**：绑定 Shopify 原生 `contact` 表单模板，顶部配 3 列等宽摘要卡，正文写清售前/售后加速处理清单与完整商业地址，底部带经营主体卡。
  4. **Shipping Policy（6 章节）/ Return & Refund Policy（6 章节）/ Payment Policy（4 章节）**：顶部均带均衡摘要卡，正文完整覆盖发货/追踪/丢件/改址取消、退货步骤/面单来源/补货费/破损错发/换货/退款银行到账说明、加密支付与 PCI-DSS/计费安全，以及国家法定保障与经营主体卡。**支付方式强一致铁律：`Payment Policy` 列出的支付方式必须与店铺后台 `Settings → Payments` 实际绑定通道（纯 PayPal / PayPal + 信用卡 / Shopify Payments / Apple Pay / Google Pay 等）及 Footer 支付图标 100% 严格匹配，严禁漏写已开通方式或虚构未开通的卡组！** **GMC 强对齐硬要求：Shipping Policy 必须明确写齐「订单截止时间与时区 + 处理最短–最长工作日 + 运输最短–最长工作日 + 运费」；Return & Refund Policy 必须明确写齐「接受有缺陷及改变主意退货 + 换货说明 + 退货期限天数（如 30 天）+ 邮寄退货 + 退货标签归属 + 重新上架费（如 `$0 / No restocking fee`）+ 具体数字的退款处理时间（如 `5 business days`，严禁只写模糊句不写天数！）」**。
  5. **Privacy Policy（9 章节）& Terms of Service（8 章节）**：包含完整数据控制者主体与地址电话、数据收集与用途、法律依据（EU/UK）、明确不出售个人数据声明、Cookies、数据安全与留存、**目标国专属隐私权与监管机构**、儿童隐私保护、知识产权、品类安全使用提示与国家强制消费者权利。
  6. **欧洲法定页**：面向 DE / FR / PL 及其他欧盟国家时自动补建完整的 `Legal Notice / Impressum`（含电话、地址、登记号、Shopify 托管信息与争议提示）与 14 天 `Right of Withdrawal`（含标准撤回申报要素）。

## 2. 双轨同步写入 Shopify 后台（含原生 Contact Information 与博客治理）

- **A. Shopify 内置政策（`Settings → Policies`，用于结账页 `/policies/*`）**：关闭自动模板覆盖，逐项写入 `Shipping Policy`、`Refund & Return Policy`、`Privacy Policy`、`Terms of Service`、**`Contact Information`（`/policies/contact-information`，必写且绝不能留空或泄露后台注册主体！）**，欧洲站同步写入 `Legal Notice`（`/policies/legal-notice`）。**写入长隐私政策或服务条款后，必须立刻打开公开 `/policies/*` 链接校验全文与底部经营主体卡完整，严防 Shopify 富文本编辑器截断正文！**
- **B. Online Store 独立页面（`Online Store → Pages`，全部设为 Visible）**：以 HTML 源码模式（Code View）写入 `body_html`（完整保留 `<details>` 折叠标签与 `.sf-summary-grid` 摘要卡片样式！），逐一发布 `About Us`、`Contact Us`（用 `contact` 模板）、`Payment Policy`、`FAQ` 以及与内置政策正文同步的 4 个独立政策页（欧洲站加法定页）。
- **C. 品牌博客自动交付（`Online Store → Blog posts`，系统全自动完成，无需员工写稿，且必须达到高价值杂志专栏长文水准，严禁短文敷衍与“AI 味八股文”！）**：
  - **1. 博客名称与 URL Handle 强规范（彻底告别 `/blogs/news` 和 `/blogs/journal`！）**：
    - 进入 `Online Store → Blog posts → Manage blogs`，将博客标题设为清晰直观的本地化名称（**英文市场统一使用 `Blog`**；小语种可用法语 `Guides & Conseils` / 德语 `Ratgeber` / 波兰语 `Poradnik` / 西语 `Guías` / 意语 `Guide` / 荷语 `Gids`），并**务必展开 `Search engine listing → Edit` 将 URL handle 显式修改为 `blog`（确认最终访问路径为 `/blogs/blog`，多市场为 `{market_path}/blogs/blog`）**；
    - 清理/删除多余的空 `News`（`/blogs/news`）或旧 `Journal`（`/blogs/journal`）博客，并将 `/blogs/blog` **同时挂载到顶部主导航（`Shop All` 之后）与页脚 `Company & Legal`**（`build_navigation_plan` 已默认生成 `/blogs/blog` 双入口），绝不留下 0 篇空博客或只放页脚不放顶部。
  - **2. 高价值深度长文 6 项硬标准（对标欧美头部 DTC 杂志与 Wirecutter 实操指南，每店默认 3–5 篇）**：
    1. **硬性字数与信息密度门槛**：欧美及非中文语种每篇 **1,000–2,000 词（代码硬下限 1,000 词，推荐 1,200–1,800 词）**；中文市场每篇 **1,500–2,800 字**。严禁 200–500 词的空壳摘要，也严禁为了凑字说正确的废话——每一段都必须传递可操作的方法、真实参数、边界条件或决策依据；
    2. **痛点直击开篇 + 结论速览框**：开篇 2 段内直接切入买家的真实困惑与具体场景，紧跟 1 个速览卡片（`<div class="sf-blog-takeaways"><strong>Key Takeaways</strong><ul>...</ul></div>`），让读者 15 秒就能拿到核心答案；**严禁使用任何 AI 八股套话与翻译腔**（禁止 `In today's fast-paced world`、`In a world where`、`Whether you're a ... or a ...`、`Unlock the power of`、`Elevate your ... experience`、`Look no further`、`Delve into`、`Game-changer`、`Revolutionize`、`Seamlessly blends`、`Testament to`、`Let's dive in`、`Without further ado`、`It is important to note that`、`In conclusion,` 等及各小语种对应表达）；
    3. **强结构化与可落地实操模块**：每篇至少包含 **5–7 个清晰的 `<h2>` 章节**（可配 `<h3>` 子小节），并**必须**包含：
       - 至少 **1 个选购/尺寸/材质/场景对比表（`<table>`）**（带具体尺寸、参数、适用场景与优缺点）；
       - 至少 **1 套分步实操清单（`<ol>` / `<ul>`）**（具体到测量余量、安装顺序、表面预处理或清洗温度/步骤）；
       - 至少 **1 节常见误区与排错指南（Common Mistakes & Troubleshooting）**，结合真实使用边界条件给出可执行的解决对策（可用 `<div class="sf-blog-callout">` 高亮避坑提示）；
       - 文末附 **3–4 个紧贴本文主题的实战微 FAQ**；
    4. **3–5 篇选题严格分工互补（零复读、零套模板）**：按真实买家决策路径拆分为 3–5 个互异视角——① 精确选型与尺寸测量完全指南、② 高频痛点场景深度解决方案、③ 零失误上手安装/使用与排错手册、④ 材质原理与长期清洗保养指南、⑤ 不同款式/配置对比与人群匹配（多篇间标题、开篇与 `<h2>` 大纲严禁雷同）；
    5. **自然商业闭环与严守合规红线**：结合本店真实在售商品的已核实规格，在解决步骤中自然内链 **1–3 个本店真实商品或系列（`/products/...` 或 `/collections/...`）**；严禁虚假医疗/绝对承诺、严禁伪造评测/好评、严禁残留中文、后台注册主体或第三方竞品品牌名；
    6. **发文前必须通过本地代码硬校验（`blog-check`）并完整发布**：
       - 将 3–5 篇成稿（含 `blog_handle: "blog"`、`blog_title`、`language`、每篇 `title`/`handle`/`excerpt`/`seo_title`/`seo_description`/`cover_image`/`body_html`）保存到 `stores-private/<SHOP>/pages/blog-articles.json`，运行 **`python3 scripts/factory.py blog-check SHOP pages/blog-articles.json`**，全部通过后再写入 Shopify 后台；
       - 每篇配 1 张 **ImageGen 原创无字/无水印场景封面图**，以 HTML 源码模式写入 `body_html`（完整保留 `<table>`、`<ol>`、`.sf-blog-takeaways` 等结构），同步填齐干净的 **Excerpt 摘要** 与 **SEO Title / Meta Description**；**在 Shopify 后台保存博文时，标题字段必须模拟真实键入并校验非空（防表单 React 状态未同步报“标题必填”），且每篇保存前必须显式将可见度设为 `Visible`（可见），严禁留在默认 `Hidden` 隐藏状态！**

## 3. 配置网站主导航与 4 列原生合规页脚（`Online Store → Navigation` + `footer_columns`）

- **顶部主导航（Header / Main Menu）**：清晰克制，本地化语言：`Home` → `Shop All`（或核心商品分类）→ **`Blog`**（小语种为对应本地化名）→ `About Us` → `FAQ` → `Contact`（法/德/波兰自动用当地语）。
- **在 Shopify 后台创建 3 个独立页脚菜单，并通过 `design` 蓝图的 `footer_columns` 绑定到 Dawn 原生 Footer 4 列网格（绝不手改 `footer.liquid` 塞自定义 HTML！）**：
  - **第 1 列（自动注入 `sf_public_contact`）**：**品牌名 + 对外经营主体（`company.legal_name`）+ 公开邮箱 + 电话 + 公开商业地址**；
  - **第 2 列（`Shop` 菜单）**：全部商品及各主推商品系列入口；
  - **第 3 列（`Customer Care` 菜单）**：`Contact`、`FAQ`、`Shipping Policy`、`Return & Refund Policy`、`Payment Policy`；
  - **第 4 列（`Company & Legal` 菜单）**：`About Us`、`Privacy Policy`、`Terms of Service`（及适用法定页 / 隐私选择入口）与 `Blog`。
- 确认 Dawn Footer 已开启支付图标显示，且 4 列全部位于支付图标与版权栏上方、字体大小与链接样式 100% 统一。

## 4. 逐页视觉与交互实测回读（防断层衔接）

- 在两个 Shopify 编辑器分别直接写入生成的正文 HTML。每页沿用 Shopify 主题自己的外层布局，政策正文只留一层排版，摘要、FAQ 和经营主体块保留独立组件。发现第三方模块或富文本复制叠出的框中框时，从已生成的正文恢复，并核对独立页和原生页的桌面与手机效果。

- 在当前在线 Dawn 前台（老店则在草稿前台）逐一点击顶部与页脚全部链接（含顶部与页脚 `Blog` 入口），确认 HTTP 200、**所有博文公开可见**、**FAQ 折叠展开交互正常**、**摘要卡片均衡无掉行孤卡**、**Privacy/Terms 全文无截断、无残句或双句点**、**About Us 内容饱满**、无 404 且与内置政策一致。
- 完成后默认直接连续进入第 6 步 [全站检查](../sf-qa/SKILL.md)；若中途遇卡点需要向员工汇报，必须按 `sf-guide` 三段结构明确告知「是否需要你动手」及编号选项。
