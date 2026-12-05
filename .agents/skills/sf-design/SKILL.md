---
name: sf-design
description: 建站助手内部的首页 ImageGen 素材定制、Dawn 2.0 组件化装修、参考站重构与双端视觉验收。员工通过 sf-guide 进入。
---

# 网站装修（全品类旗舰 DTC 官网标准 + Dawn 2.0 完整组件库）

新建站先由员工于 [品牌设计](../sf-brand/SKILL.md) 选定一套 Logo 和 Favicon，再从采用该标识的 2–3 套网站风格中选择 B。网站风格确认后执行装修。参考站模式另见 [Dawn 与参考站手册](references/dawn.md)。

## 1. 先配置商品系列与装修所需的导航结构

- 第 4 步先配置商品系列与装修所需的导航结构。政策链接使用现有可访问入口，新增政策及页脚政策链接在第 5 步落地。
- 按商品品类创建 **2–4 个有意义的 Shopify Collection**（如服饰的 Tops / Dresses / New Arrivals；3C 的 Chargers / Cables / Travel Kits；家居的 Blackout Curtains / Pleated Shades），彻底告别干瘪的默认 `"Products"` 列表页；当系列超过 1 个时，顶部 Header 菜单同步挂载核心主分类入口；**若为单品店或仅 1–2 款商品的少品店**，跳过 `sf-category-grid`（避免重复或空分类卡），直接使用 `single_hero_deep_dive` 首页编排。

## 2. 强制使用 ImageGen 按本品类调性定制全站视觉素材

- **Hero 大图、品类入口视觉卡片图（`sf-category-grid`）、Collection 分类页头图、深色品牌工艺大图、选购对比配图、Lookbook 生活方式场景图集（`sf-lookbook`）、指南配图** 必须通过 Codex 内置 ImageGen 按所选品类与多色阶品牌调性定制生成，并上传至 Shopify Files（`shopify://shop_images/...`）。ImageGen 原创图默认具备使用权，**无需索要版权证明**。
- **跨模块零重复贴图铁律（代码硬校验）**：首页每个视觉模块（Hero / Category Grid / Compare Grid / Story / Lookbook / FAQ Guide）必须使用**各自独立的场景/特写图**，严禁把同一张图反复贴在 2–3 个不同模块里！若全店商品数 ≤ 3 款，推荐精简为 7–8 个高信息密度模块（或为每个视觉卡生成互异镜头），确保每一屏都有新鲜视觉层次。
- **素材硬标准（每张必检）**：严格契合该品类欧美头部官网摄影语言（服装重穿搭廓形与自然光、3C 重桌面工程美学、美妆重质地通透感、家居重建筑空间光影）；全站色温统一；**绝对零文字乱码 / 零中文 / 零虚构认证贴片 / 零假评价截图**。

## 3. 使用 Dawn 2.0 完整 10 模块组件库直接在线落地（由 `factory.py dawn` + `theme-push-live` 统一推送，零草稿、零手动 ZIP！）

- **新建站（菜单 1）直接操作已启用的在线 Dawn 主题**：
  - 通过 `python3 scripts/factory.py theme-ensure-dawn SHOP --binding-id ID` 确认在线 Dawn 主题 ID，并用 `python3 scripts/factory.py theme-pull-live SHOP stores-private/<SHOP>/dawn-base` 拉取基线；
  - **严禁复制草稿主题！严禁去 Shopify 后台网页代码编辑器里手动改代码被风控拦截！更严禁让员工手动上传 ZIP 压缩包或复制 `?preview_theme_id=...` 预览链接！**
  - （仅当菜单 3 整改已有真实流量的在营老店时，保留未发布草稿隔离机制。）
- 可先运行 `python3 scripts/factory.py category-profile <category>` 核对本品类的画幅比例（`portrait` vs `square`）、推荐首页模块组合与产品页 `factory_details` 规格字段。
- 通过 `factory.py dawn` 构建完整补丁（蓝图必须开启 `storefront: true`），在 `brief.category` 填写真实品类，并落齐以下 **五大旗舰架构**：
  1. **1400px 现代宽屏 + 5 大旗舰设计原型 + 洁净白底视觉系统（`visual_system` — 千站千面且代码硬防粉色背景！）**：
     - 在 `visual_system` 传入员工选定的 **`archetype`**（`flagship_immersive` / `architectural_editorial` / `quiet_luxury` / `precision_studio` / `warm_craft`，亦可单独覆盖 `header_layout`、`card_style`、`eyebrow_style`、`shopify_header_font`、`shopify_body_font`、`page_width`），`factory.py dawn` 会自动把 **Shopify 原生精选商业字体（`type_header_font` / `type_body_font`）、Header 页眉排版（`logo_position` 居左/居中）、容器宽度（默认 `1400px`，静奢画廊 `1300px`）以及对应卡片/眉标皮肤** 一次性写入 `config/settings_data.json`、`sections/header-group.json` 与 `sf-brand.css`，确保同品类不同店铺在骨相、页眉、字体、卡片和页脚明暗上完全区分；
     - `paper` 选用纯白/极浅瓷白（`#FFFFFF` / `#FCFCFA` / `#FAFAFA`），`surface` 选用极克制的建筑中性浅灰/浅石色（`#F5F5F3` / `#F4F5F7` / `#F6F5F2`，严禁 `#EEDDD3` 等粉色/桃色/重米黄铺满区块！），完整填写 `dark_surface`、`on_dark`、`ink`、`accent`、`on_accent`、`accent_secondary`、`spacing: "generous"`、`button_shape`、`ambient_effect: "clean"` 与与原型匹配的 `footer_tone`（`dark` / `tinted` / `light`）。同时 Shopify `settings_data.json` 的 `scheme-1` 背景设纯白 `#FFFFFF`、`scheme-2` 设中性浅灰 `#F5F5F3`，确保政策页、About Us、联系页与商品页 100% 洁净高级。
  2. **标准品牌电商首页（`templates/index.json`，推荐 7–9 个明暗交替模块）**：
     - `sf-hero`（`layout: "full"` 或通栏 `layout: "split"`，**强制 100% 全宽通栏铺满左右边缘，绝不套居中窄盒子**）：**填齐 `eyebrow`、`heading`（桌面端克制字号 `42–50px` / `clamp(3rem, 3.5vw, 4.8rem)`、2–3 行收口，绝不让超大标题遮挡摄影主体）、`body`、桌面端横排并列的主副 `links`**；当首页紧接 `sf-value-bar` 时，`trust_note` 仅展示 **3 项核心产品力微标签**（如材质/免打孔/尺寸适配），**严禁把下方保障条的免邮/退货文案重复写两遍**；
     - `sf-value-bar`（纯白/极浅底，**3–4 项核心服务承诺**）；
     - `sf-category-grid`（当店铺有 2+ 系列/场景时必配：全出血大图 + 底部优雅暗角 + 悬停缩放直达各系列）；
     - `featured-collection`（开启 `show_secondary_image: true`，画幅按品类选用 `portrait` 或 `square`）；
     - `sf-feature-grid`（核心产品力卖点矩阵 `pillars` / 性能数字 `metric` / 或 3–4 步使用流程 `steps`，按品类定制内容）；
     - `sf-compare-grid`（选购/型号/款式对比卡，带悬浮角标、价格与原生 `product` 绑定）；
     - **`sf-story`（至少一段深色品牌对比 `surface_tone: "dark"`、`background: dark_surface`、`foreground: on_dark` + 3 条工艺/材质 `highlights`）**；
     - `sf-lookbook`（3–6 格杂志级不对称生活方式/穿搭场景画廊，可关联商品 `Shop look`，合规营造品牌氛围，严禁伪造假评价！）；
     - `sf-faq-guide`（贴合本品类的选购/尺码/测量/使用指南 + 卡片式折叠 FAQ）；
     - `sf-newsletter`（品牌级底部邮件订阅收口横幅，调用 Shopify 原生客户订阅表单，不编造虚假折扣码）。
  3. **品牌级 Collection 分类页（`templates/collection.json`）**：
     - 配置 `discovery`（`image_ratio` 按品类选 `portrait` 或 `square`）与 `collection_hero`（填 `heading_override` 仅替换 `/collections/all` 的默认 `"Products"`，不会覆盖具名子分类标题；配 `eyebrow`、`fallback_description`、**`pills` 快捷品类胶囊**、`highlights` 与 ImageGen 横版大片；有条件时为各分类单独上传 Shopify Collection Image 实现每类专属头图）。
  4. **清爽高端、按品类定制的产品页（`templates/product.json`）**：
     - 系统自动启用 **`media_size: "medium"`（55/45 舒展比例）**、`thumbnail_slider`、`mobile_thumbnails: "show"`，右侧仅留核心购区（短标题 + 价格 + 变体 + 数量 + 加购 + 3 列等宽 `sf-product-support`）；
     - 下方 `sf-product-tabs`（白底卡片 + 胶囊 Tab 导航 + 手机端零截字）按品类配置专属 Tab（例如服装设 `Size, Fit & Care`、美妆设 `Ingredients & How to Use`、3C 设 `Compatibility & Setup`、家居设 `Measuring, Fit & Care`），并确保 `Specifications` Tab 自动读取本品类已写入的 `factory_details` 元字段 + 变体选项 + Brand + SKU！
     - 如已有老店安装了真实评价 App Block，保留原位绝不破坏。
  5. **100% 字体统一、完整支付图标且零 `Powered by Shopify` 的原生 4 列旗舰页脚**：
     - **严禁手写自定义 `<nav>` 破坏 Dawn 原生网格！** 在蓝图配置 `footer_columns` 绑定 3 个原生页脚菜单（`Shop` / `Customer Care` / `Company & Legal`），`factory.py dawn` 会自动完成四件事：① 注入第 1 列经营主体与联系方式并统一 4 列字号/字重（深色页脚使用纯品牌文字排印，严禁贴白底 Logo 补丁块）；② 自动生成 `sections/footer.liquid` 标准补丁移除 `Powered by Shopify`；③ 自动依据 `store-facts.json` 已确认的支付方式补全真实支付图标；④ **自动把手机端（`≤ 749px`）的 `link_list` 导航列升级为原生 `+ / −` 折叠手风琴（首列默认展开、其余收起），同时保持顶部经营主体与商业地址常显（GMC 合规）及桌面端 4 列全展开！** **打包推送时必须包含清单中生成的 `sections/footer.liquid`，切勿用官方未补丁版本覆盖它！**
- **同步配齐 Dawn `settings_data.json`、浏览器 Favicon、社交分享图、顶部公告栏、辅助原生模板与结账页品牌化（全部由系统自动完成，绝不让员工手动填！）**：
  - 将工具生成的 **品牌 Logo**、**512×512 方形品牌 Favicon** 与 **1200×630 社交分享图（OG Image）** 全部上传至 Shopify Files，并在蓝图传入 `logo` / `favicon` / `social_sharing_image`（以及可选 `announcement` 与 `header_menu`），`factory.py dawn` 会**自动写入 `config/settings_data.json`（含 `logo_width: 130`、Favicon、分享图、侧滑抽屉购物车 `cart_type: "drawer"`、关闭滚动隐藏动画与网格间距）并自动把 Dawn 顶部默认 `"Welcome to our store"` 公告栏替换为与已确认经营资料一致的运费或退货文案。市场规则或语言不同时，只显示各市场可共用的已确认信息**！
  - 同时将 `1200×630` 社交分享图与品牌首页 SEO 写入 `Online Store → Preferences`，清理所有默认占位残留；
  - `factory.py dawn` 会同步打磨 **`templates/search.json`（开启筛选与排序）、`templates/cart.json`、`templates/404.json`、`templates/blog.json`、`templates/article.json`** 的纯白底与舒展排版，确保非核心页面同样无裸奔感；
  - **全站 Logo 统一必做硬步骤（就在第 4 步推送在线 Dawn 时同步完成）**：推送在线 Dawn 主题后，立即复用常驻后台会话进入 **Shopify Admin → Settings → Checkout → Customize**，上传与首页完全一致的品牌 Logo 图片（严禁留成纯文本店名！）并同步品牌主强调色按钮，保存后记录结账品牌化读回证据，保证从首页 → 购物车 → 结账页 100% 品牌一致。
  - **换品/改版空集合清理检查**：若店铺曾下架旧品并上架新品，必须核查现有导航与首页商品区是否绑定了已变空的旧集合（防止 Dawn 自动渲染 T 恤 `$19.99` 模板占位卡），及时改绑为新集合或 `/collections/all`。

## 4. 直接推送至在线 Dawn 主题、双端实拍质检与无缝推进（零断层收口）

- 通过 **`python3 scripts/factory.py theme-push-live SHOP stores-private/<SHOP>/dawn-patch --theme <在线Dawn主题ID> --binding-id ID`** 推送（内置自动基线合成 + JSON 精准 Theme Check 零致命报错校验 + `--only` 极速增量直推到在线 Dawn 主题，推送前本地已保留 `dawn-base` 备份，且自动处理多店 CLI 权限切换，绝不让员工手动传 ZIP！）。
- **移动端（390px / 375px）原生旗舰布局铁律（绝不把 PC 端粗暴 1 列竖堆成十几屏！）**：
  - `sf-sections.css`、`sf-policy.css` 与 `sf-brand.css` 已内置移动端专属排版：**首屏 Hero 高度与克制标题自适配（标题 + 副文案 + CTA 首屏一屏可见）、信任保障条 2×2 微格、品类入口 2 列 4:5 竖版画廊（零裁字）、产品卖点/选购对比/Lookbook 全部切换为原生横向滑动卡片轨（露出下一张边角暗示左滑）、分类胶囊与商品页 Tabs 切换为单行横滑条、政策页顶部摘要卡保持 2 列紧凑网格、页脚顶部地址常显 + 下方导航列原生 `+ / −` 折叠手风琴、全站按钮 ≥ 44px 触控热区且正文 `overflow-wrap: anywhere` 防长词撑破**。
- 打开当前在线 Dawn 站点的 **① 首页（检查 7–9 个模块的明暗节奏、Lookbook 与底部订阅）、② Collection 分类页、③ 代表商品页（含 Tabs 切换、Specs 参数与侧滑购物车）、④ 页脚与独立页、⑤ 搜索页/购物车页/404 页及博客页（如有）**，截取 **1440px 桌面端** 与 **390px 移动端** 全页图严格目视验收：
  - 不满意立即主动迭代并再次 `theme-push-live`，直到双端效果通过。记录 `design/selection.json` 的方案 ID、原图 Logo、方形 Favicon 和实际双端预览。技术验收绑定沿用已保存的员工 B 选择。核对品牌图标实际可加载。
- **防断层推进**：在线 Dawn 主题验收通过后，**直接在同一主线连续自动推进第 5 步 [页面与导航](../sf-pages/SKILL.md)**，无需停下来发草稿预览链接等员工二次确认！
