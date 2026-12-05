---
name: sf-brand
description: 建站助手内部的品牌命名、ImageGen Logo 设计与网站多版本视觉提案。员工通过 sf-guide 进入。
---

# 品牌设计与世界级全品类视觉提案（按产品品类自适应对标 TOP 100 独立站）

核心原则：**严禁千站一面套用“单调米黄家居模板”！** 必须先识别本店的真实**产品品类**（运行 `python3 scripts/factory.py category-profile <category>` 获取推荐美学方向、字体、画幅比例与首页模块编排），对标该品类欧美 TOP 100 旗舰 DTC 官网，输出 **2–3 套有鲜明品牌灵魂、多色阶层次分明且差异明显的完整设计方案** 让员工看图做选择题。

## 1. 品牌名、Logo 与 Favicon 全自动设计（ImageGen · 员工零负担）

- **工具全包品牌视觉，严禁要求员工自己找设计师做 Logo 或 Favicon**：
  - 已有品牌名直接使用；无名称时给 3–5 个地道候选并做初步冲突筛查。
  - **若 `store-facts.json` 已有已确认的 `brand.logo_asset`（旧店重做或员工明确自带 Logo）**：必须在所有视觉提案预览图与在线 Dawn 主题中**直接复用该已确认 Logo 原图**，严禁用纯文字占位替代，除非员工明确要求重画 Logo！
  - **若无已确认 Logo（0 到 1 新建站默认场景）**：由 Codex 使用内置 **ImageGen** 结合 2–3 套视觉提案自动设计 **2–3 个极简高级的品牌 Logo 方向**（检查拼写、字距、留白、页眉清晰度），随方案 B1/B2/B3 一起供员工直接选择。ImageGen 原创 Logo 默认具备使用权，**无需索要授权证明**。
- **选定方案 B 后工具自动配齐三件套品牌资产并一步写入全站（消除“白屏分享”与“无图标”粗糙感）**：
  1. **页眉高清品牌 Logo**（写入 `config/settings_data.json` 与 **Checkout 结账页**，确保首页/移动端/购物车/结账页 100% 统一）；
  2. **512×512 方形浏览器 Favicon**（极简字母或图形徽标，小尺寸清晰不糊，自动写入 `config/settings_data.json`）；
  3. **1200×630 社交分享图（Social Sharing / OG Image）**（自动写入 `config/settings_data.json` 及 Shopify `Online Store → Preferences`）。

## 2. 八大跨境核心品类自适应设计矩阵（绝不套错风格！）

开始构思视觉提案前，先按本店品类锁定专属对标审美、主图比例与首页模块重心：

| 产品品类 | 对标 TOP 品牌 | 推荐美学与洁净画布色阶（主画布必为纯白/瓷白，绝不用粉色/重彩铺底！） | 字体搭配 | 商品画幅 | 首页核心内容模块重点 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **家居软装 / 窗帘家纺** (`home` / `window-coverings`) | Brooklinen, Parachute, Barn & Willow | 纯白/极浅瓷白主底（`#FFFFFF`/`#FCFCFA`）+ 建筑暖浅灰次底（`#F5F4F0`）+ 深松绿/深可可对比区 + 哑光铜点缀 | `editorial-serif` + `modern-grotesk` | `square` (1:1) | 场景/光效对比卡 + 3步安装流程 + 空间 Lookbook + 测量指南 FAQ |
| **服装 / 鞋靴 / 箱包** (`apparel`) | Everlane, COS, Reformation, Vuori | 高留白画廊风：纯白主底（`#FFFFFF`）+ 淡石浅灰次底（`#F5F5F4`）+ 深炭黑对比区 + 克制墨绿/深灰强调色 | `luxury-didot` + `modern-grotesk` | `portrait` (4:5) | 品类导航大图（上装/下装/外套）+ 穿搭 Lookbook 画廊 + 面料工艺深色区 + 尺码版型 FAQ |
| **3C 数码 / 智能硬件** (`electronics`) | Apple, Peak Design, Anker, Keychron | 精密工程极简风：纯白主底（`#FFFFFF`）+ 浅冷银灰次底（`#F3F4F6`）+ 深曜石黑对比区 + 钴蓝/石板蓝强调色 | `geometric-sans` + `modern-grotesk` | `square` (1:1) | 核心性能数字卖点矩阵（`feature_grid` metric）+ 型号对比卡 + 深色工程拆解故事 + 兼容性 FAQ |
| **美妆 / 护肤 / 个护** (`beauty`) | Aesop, Glossier, Summer Fridays, Rhode | 通透临床极简美学：纯白/雪瓷白主底（`#FFFFFF`/`#FCFCFB`）+ 极淡雾灰石次底（`#F5F4F2`）+ 深琥珀/深橄榄对比区 + 深棕/植物绿点缀（严禁粉色铺底！） | `editorial-serif` + `warm-humanist` | `square` (1:1) | 3步护肤 Routine（`feature_grid` steps）+ 核心成分故事 + 肤质选购对比 + 使用指南 FAQ |
| **厨具 / 餐具 / 咖啡** (`kitchen`) | Material Kitchen, Fellow, Our Place | 现代质感厨房风：纯白/极浅暖白主底（`#FFFFFF`/`#FCFBFA`）+ 浅燕麦石次底（`#F5F4F1`）+ 深铸铁黑/深松绿对比区 + 暖铜/深铁锈点缀 | `editorial-serif` + `modern-grotesk` | `square` (1:1) | 按器型分类入口 + 材质耐用亮点 + 餐桌烹饪场景画廊 + 炉灶兼容与养护 FAQ |
| **宠物用品** (`pet`) | Wild One, Fable Pets, Tuft + Paw | 清爽友好现代风：纯白主底（`#FFFFFF`）+ 极浅暖灰石次底（`#F5F5F2`）+ 深森绿/深海蓝对比区 + 沉稳森绿/海军蓝点缀 | `warm-humanist` + `modern-grotesk` | `square` (1:1) | 按场景分类（出行/居家/玩耍）+ 安全耐用卖点 + 宠物生活画廊 + 体重选码 FAQ |
| **户外露营 / 运动** (`outdoor`) | Yeti, Bellroy, Tracksmith, Cotopaxi | 硬朗机能自然风：纯白/冷雪白主底（`#FFFFFF`/`#FAFAFA`）+ 岩石浅灰次底（`#F2F3F4`）+ 深松炭/深海蓝对比区 + 深森绿/信号橙强调色 | `geometric-sans` + `modern-grotesk` | `square` (1:1) | 场景装备入口 + 轻量化/防水硬核参数卖点 + 户外实景画廊 + 场景选配 FAQ |
| **珠宝首饰 / 轻奢配饰** (`jewelry`) | Mejuri, Missoma, Monica Vinader | 轻奢精品画廊风：纯白/珍珠白主底（`#FFFFFF`/`#FCFCFB`）+ 丝绸浅灰次底（`#F6F5F3`）+ 深黑曜石/深祖母绿对比区 + 哑光香槟金点缀 | `luxury-didot` + `modern-grotesk` | `portrait` (4:5) | 品类画廊（项链/耳饰/戒指）+ 叠戴 Lookbook + 材质防氧化工艺区 + 尺寸与礼盒 FAQ |

## 3. 世界级旗舰独立站视觉美学硬红线

每套提案都必须包含：
1. **三层旗舰宽屏画布体系（告别 1200px 窄盒子感！）**：
   - **视觉沉浸区 100% 全宽通栏（Full-Bleed `100vw`）**：首屏 `sf-hero`（无论 `full` 全幅大图还是 `split` 建筑分栏）、深色品牌工艺故事区、顶部公告栏与深色页脚背景必须铺满左右屏幕边缘，**严禁把首屏缩成居中窄盒子留出大片左右白边**；
   - **现代宽屏内容列（`page_width: 1400` 默认）**：欧美主流市场统一默认 **`1400px`** 容器宽度（Dawn 默认 `1200px` 偏窄，系统已自动升级至 `1400px`），让 4 列商品网格、Lookbook 与 4 列页脚舒展大气；仅轻奢珠宝画册风或日本市场等极紧凑场景可选 `1300px`；
   - **长文阅读页保持 `780–860px` 杂志阅读宽度**：政策页、About Us 与 1,000–2,000 词深度博文保持舒适行宽。
2. **洁净白底 + 建筑中性分层 + 深色品牌对比色阶（代码硬校验，严禁满屏粉色/桃色/泥黄色背景！）**：`paper` 必须是高纯净白/极浅瓷白（推荐 `#FFFFFF` / `#FCFCFA` / `#FAFAFA`），`surface` 必须是极克制的建筑中性浅灰/浅石色（推荐 `#F5F5F3` / `#F4F5F7` / `#F6F5F2`），品牌情绪与色彩质感通过**高清摄影大片 + 排版留白 + 深色品牌对比区（Hero / 深色工艺 Story / 深色 Footer：`dark_surface` & `on_dark`）+ 克制主强调色按钮（`accent` & `on_accent`）**来塑造；`ambient_effect` 默认 `"clean"`（所有政策页、About Us、Contact、FAQ 与阅读区保持 100% 纯白 `#FFFFFF` 底，严禁整页涂粉色或廉价斜纹/光斑底！）；`footer_tone` 推荐 `"dark"`。
3. **千站千面反雷同硬规则：B1 / B2 / B3 必须来自 3 套不同的「旗舰设计原型（Archetype）」（代码硬校验防撞款！）**：
   - 即使多个员工做**完全相同的产品品类**，也不允许套出雷同的骨架！每套提案必须显式指定互不重复的 `archetype`（共 5 套内置骨相原型，联动 **Header 页眉排版 + Shopify 原生商业字体 + 卡片皮肤 + 眉标风格 + 按钮圆角 + Footer 明暗 + 首页模块编排**）：
     - **`flagship_immersive`（旗舰大片沉浸型）**：左对齐页眉（`middle-left`）+ `1400px` + 全幅摄影 Hero + `dm_serif_display_n4 / dm_sans_n4` + 柔圆角立体卡片 + 深色页脚（对标 Brooklinen / Yeti / Fellow）；
     - **`architectural_editorial`（建筑杂志分栏型）**：居中 Logo 页眉（`top-center`）+ `1400px` + 100% 通栏 50/50 建筑分栏 Hero + `libre_baskerville_n4 / inter_n4` + 锐利直角线条卡片 + 细横线眉标（对标 Parachute / Barn & Willow）；
     - **`quiet_luxury`（静奢画廊留白型）**：居中 Logo 页眉（`top-center`）+ `1300px` 大留白 + 无边框纯白画廊卡 + `cormorant_garamond_n5 / plus_jakarta_sans_n4` + 极简纯白页脚（`footer_tone: "light"`）（对标 COS / Mejuri / Aesop）；
     - **`precision_studio`（精密工程科技型）**：左对齐页眉（`middle-left`）+ `1400px` + `space_grotesk_n5 / inter_n4` + 胶囊按钮 + 银灰网格线卡片 + 数据指标矩阵（对标 Apple / Peak Design / Keychron）；
     - **`warm_craft`（现代温暖生活型）**：居中导航页眉（`middle-center`）+ `1400px` + `lora_n5 / outfit_n4` + 大圆角友好卡片 + 暖浅石页脚（`footer_tone: "tinted"`）（对标 Our Place / Wild One / Glossier）。
   - 同时依据 SKU 数量与产品气质，从 `category-profile` 返回的 4 套 **`homepage_flows`**（`flagship_story` / `catalog_discovery` / `single_hero_deep_dive` / `editorial_lookbook`）灵活编排首页节奏，绝不千店一律按同一条 10 模块顺序硬堆！
4. **完整标准品牌电商首页 8–10 段黄金结构（按品类灵活选配，拒绝缺项，绝不造假评论）**：
   - ① 深色顶部公告栏 + 磨砂悬浮页眉（多品类动态菜单）+ **侧滑抽屉购物车**
   - ② 旗舰全宽通栏 Hero 大片（`sf-hero`，完整 Eyebrow + **克制字号标题：桌面端 `42–50px` / `2–3` 行收口，严禁 64–96px 巨幅 4 行字遮挡主图** + 副文案 + **桌面端横排并列的主副 CTA** + 产品力信任微条；**严禁与紧接其下的 `sf-value-bar` 重复同一套免邮/退货文案**）
   - ③ 建筑感 3–4 项信任保障条（`sf-value-bar`）
   - ④ **品类/系列视觉入口矩阵**（`sf-category-grid`，多系列店必配）+ 精选在售商品网格（`featured-collection`，支持悬停切场景图）
   - ⑤ **核心产品力卖点矩阵 / 3 步上手流程**（`sf-feature-grid`）或 场景/款式对比卡（`sf-compare-grid`）
   - ⑥ **深色品牌反差工艺/理念大片区**（`sf-story`, `surface_tone: "dark"` + 3 条 `highlights`）
   - ⑦ **生活方式场景画廊 / Lookbook**（`sf-lookbook`，4–6 格真实生活摄影 + 直达商品，合规建立高级感，绝不伪造假五星评价！）
   - ⑧ **品类专属选购/尺码/测量指南 + 卡片折叠 FAQ**（`sf-faq-guide`）
   - ⑨ **底部品牌邮件订阅收口横幅**（`sf-newsletter`，真实 Shopify 客户订阅表单，无假折扣）
   - ⑩ **字体 100% 统一的原生 4 列旗舰页脚**（经营主体/联系 + Shop + Customer Care + Company & Legal；**手机端顶部品牌与商业地址常显、下方各导航列折叠为 `+ / −` 手风琴；深色页脚严禁直接贴白底不透明 Logo 形成白色补丁框，须用透明反白 Logo 或纯品牌文字排印，并展示完整已确认支付图标**）

## 4. 输出 2–3 套有本质美学差异的完整方案并落盘（`design-proposals`）

- **严禁输出“精简骨架预览”**：每一套提案 HTML 预览都必须直接完整呈现上述 **8–10 个核心模块**（包含选购对比、深色品牌工艺区、Lookbook 场景画廊、折叠 FAQ、邮件订阅与 4 列页脚），绝不先交缺模块的简化版导致员工选定后再返工补模块。
- 先调用 `factory.py design-proposals SHOP proposals.json` 落盘，再以直观中文卡片向员工展示 **方案 1 / 方案 2 / 方案 3**（每套包含配色板、字体、Logo、按品类定制的首页逐模块清单、Collection 分类胶囊与产品页 Tab 方案、以及完整首页预览链接/图）。

## 5. 请员工做选择题（决策点 B — 零断层收口）

- 严格按 `sf-guide` 三段结构输出：**当前 7 步进度地图** + **【需要你选择】**（`回复 B1` / `回复 B2` / `回复 B3` / 补充微调或**直接发喜欢的头部参考网站网址**）+ **【确认后下一步】**（选定后将自动生成专属素材并直接推送落地到当前在线 Dawn 主题，随后自动完成页面导航与全站预审）。
- 员工选定后，立即移交 [网站装修](../sf-design/SKILL.md) 执行素材生成与在线 Dawn 2.0 落地。
