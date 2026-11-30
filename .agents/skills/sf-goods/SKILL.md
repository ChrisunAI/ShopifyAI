---
name: sf-goods
description: 建站助手内部的 ImageGen 原创商品套图制作、中文源素材清洗本土化、双标题标准文案与 Shopify 替换写入。员工通过 sf-guide 进入。
---

# 商品制作（全品类画册级原创套图 + 中文源图彻底净化 + 双标题高转化 Listing 标准）

核心目标：无论员工上传的是**服装、美妆、3C、家居、厨具、宠物、户外还是珠宝**，也无论原始资料是否带**中文标题、中文变体、满屏中文牛皮癣/水印的 1688/淘宝图**，本阶段都将其转化为 **100% 符合目标国家该品类审美的品牌画册级原创套图**，并写出符合 **双标题规范（站内极简短标题 vs 搜索引擎 SEO 关键词标题）** 的本地化文案与品类专属规格元字段。

## 0. 内置默认图片授权铁律（严禁卡在授权）

- **默认已获合法授权**：凡员工已在 Shopify 后台上架的商品原图，默认具备商用/改图授权或商家自有实拍（`source_kind` 默认 `merchant_photo`，`rights_status` 默认 `authorized_by_store`）。
- **严禁向员工索要授权文件**：仅当员工明确告知某图禁图（标记 `restricted`/`revoked`）时才排除。

## 1. 员工上传源图文清洗协议（去中文 + 去其他店铺/竞品品牌 + 100% 纯净无 Logo 图）

1. **文字、变体与跨品牌名称 100% 清洗替换（Competitor / Legacy Brand Scrubbing）**：
   - 从原始标题、详情、Vendor、Tags 和参数表提取真实规格（尺寸按目标市场习惯换算英寸/厘米、材质、功率/容量/成分、包装清单）；
   - **自动识别并彻底替换其他店铺/竞品品牌名**：若员工上传的商品信息（标题、描述、Vendor、SEO、Metafields，例如源描述中残留 `Sun Zero` 等其他品牌或老店铺名）包含非当前店铺品牌名，必须将其登记入 `forbidden_brands`（代码层硬校验拦截！），在新文案中**统一替换为当前店铺的 `brand.display_name`**（或改写为合规中性工艺描述，绝不抄袭他人注册商标技术名）；
   - **同步本地化 Shopify 的 Option Name 与 Option Value**（如 `颜色/尺码/容量/遮光度` → `Color/Size/Volume/Light Control`），保持变体 ID、价格和库存不动，确保前台变体按钮绝对零中文！
2. **含中文/水印/其他店铺品牌名的原图精准处置（严格遵守 GMC 纯净主图规范，不加 Logo！）**：
   - **A 类：中文参数表 / 尺寸表 / 对比图 / 配件海报 / 售后须知图**：仅用于提取真实事实写入 `factory_details` 与商品 Metafields，**绝不上传为商品图，也绝不直译重画成贴满文字的廉价电商海报！**
   - **B 类：含中文文字、角标、水印或其他店铺品牌名的 SKU 实物图与场景图**：在 `goods-plan.json` 标记 `source_has_chinese_text: true` 或登记 `forbidden_brands`，优先选干扰最少的原图喂给 ImageGen，Prompt **强制执行彻底去字/去旧品牌/零 Logo 指令**：
     > 「Strictly preserve the exact physical product geometry, material texture, accurate color tone, and real included hardware from the reference image. **COMPLETELY REMOVE and ignore ALL Chinese characters, third-party/legacy brand names, overlaid text, badges, circular insets, watermarks, graphic borders, collages, floating hands, and cheap cutout backgrounds.** Re-photograph as a clean, flagship DTC brand photograph in a realistic target-market studio or contemporary interior/outdoor environment matching this product category. **ZERO text, ZERO Chinese characters, ZERO third-party brand names, ZERO brand logos, ZERO watermarks or promotional overlays anywhere in the generated image.**」
   - **GMC 纯净无 Logo 铁律**：为了 100% 规避 Google Merchant Center 的 `Promotional overlay on image` 拒审风险，**所有生成的商品图（主图、变体图、场景图、细节图）均不添加任何店铺 Logo、水印、角标或文字**（逐图核验记录 `no_third_party_brand: true` 与 `no_logo_overlay: true`）。
   - **杜绝“国内环境穿帮”**：严禁保留中国式推拉铝合金窗、国产插座、中文包装袋或国内瓷砖背景；用**纯视觉摄影语言**展示核心卖点，把文字参数留给下方的 Tab 和规格表。

## 2. 按品类定制“全店画册级统一”原创商品套图（运行 `category-profile` 确定画幅与镜头）

先调用 `python3 scripts/factory.py category-profile <category>` 获取该品类的推荐画幅比例和镜头计划，再挑 **2–3 款代表商品** 做样板（单品店选 1 款），经员工确认 **C** 后批量制作其余商品：

- **全店统一画册主图铁律（消除拼凑感与死板抠图）**：
  - **按品类选对画幅**：服装鞋包、珠宝配饰优先 **`4:5` 竖版（`portrait`）**；家居、3C、美妆、厨具、宠物、户外优先 **`1:1` 正方形（`square`，≥ `1200×1200`）**；长宽比严禁超 `2:1`，严禁多宫格/竖向堆叠拼接图！
  - **背景色板与影棚光感 100% 统一**：全店所有商品第 1 张主图必须共用完全一致的柔和建筑影棚底色与 45° 自然侧光（呼应品牌主辅色），**绝对禁止不同商品各用各的杂乱背景**！
  - **按品类呈现立体高级质感（绝不画死板平面贴片）**：
    - 家纺/窗帘/垫子：呈现优雅立体织物垂坠/褶皱光影或极简建筑微距陈列；
    - 服装/鞋包：呈现自然版型垂感、真实穿搭廓形或质感平铺造型；
    - 3C/硬件：呈现精密 45° 工业设计立体角、金属/磨砂光感与清晰接口；
    - 美妆/护肤：呈现柔光洁净瓶身 + 独立一镜拍膏体/精华微距质地；
    - 厨具/宠物/户外/珠宝：呈现自然光真实材质光泽、比例感与真实使用状态。
- **多变体黄金 5–6 镜结构**：
  - 每个颜色/款式变体各 1 张**同机位、同灯光、同底色**的专属主图（挂对应 `variant_id`）；
  - 公共展示图（`variant_id: null`）额外 4–5 张互异镜头，**第 2 张优先放目标国杂志级真实使用大景**（直接用于首页与 Collection 网格鼠标悬停第二张图！），其余覆盖材质/工艺微距特写、功能/佩戴/安装演示、尺寸比例或配件静物平铺。
- **逐图 11 项硬质检（`media-review`）**：基础 6 项（`shape`、`color`、`details`、`quantity`、`view`、`crop`）+ 净化与旗舰 5 项（`no_foreign_text`、`no_watermark`、`no_garbled_text`、`target_market_localized`、`consistent_studio_style`）。文件名必须为语义化英文，不合格立刻重绘！

## 3. 双标题高转化文案标准 + 按品类写入规格元字段

**核心铁律：站内给顾客看的简短标题（`title`）与给搜索引擎看的关键词标题（`seo_title`）必须严格区分！**

1. **站内商品标题（`title` — 桌面/手机均清爽 1–2 行，一眼懂品类与关键尺寸/规格）**：
   - 欧美市场推荐 **20–45 字符（3–6 词）**，系统硬上限 **`≤ 58 字符`**（中文站 `≤ 28 字符`）；严禁 `|`、`【】`、`SKU:` 等供应商杂讯；颜色/款式留给下方变体按钮。
   - **跨品类短标题示例**：
     - 家居：`Pleated Window Shade (24" × 59")` / `Linen Blackout Curtain (35" × 45")`
     - 服装：`Organic Linen Relaxed Shirt` / `Merino Ribbed Crew Sweater`
     - 3C：`100W 3-Port GaN Wall Charger` / `Magnetic MagSafe Travel Stand`
     - 美妆：`Barrier Repair Ceramide Cream (50 ml)`
     - 厨具：`10-Inch Tri-Ply Stainless Skillet`
     - 宠物：`Waterproof Everyday Dog Harness`
2. **搜索引擎 SEO 标题（`seo_title` — 面向 Google 长尾搜索，推荐 50–65 字符，硬上限 `≤ 75 字符`）**：
   - 公式：`[高意图搜索长尾词 + 核心卖点/场景 + 关键规格] | [Brand Name]`
   - 例：`100W 3-Port USB-C GaN Fast Charger for Laptop & Phone | BrandName`
3. **HTML 详情（`description_html` — 适配下方 `Product Details` Tab 卡片）**：至少 3 个清晰 `<h2>` 决策章节（核心卖点、规格/材质与包装清单、品类专属使用/尺码/安装/养护指引），不与独立 `Shipping & Returns` Tab 大段重复。
4. **自动补齐 Shopify 商品页右侧与下方全套结构化属性（消灭 `0.0 lb`、空尺寸、空 SKU、空 Metafields！）**：
   - 先调用 `python3 scripts/factory.py product-attrs <category> --title "<商品标题>" --brand "<店铺品牌名>" --market <主市场> --sequence <序号>` 获取自动补全方案，写入时逐项补齐员工未填的字段（绝不留空或留 `0.0`）：
     - **右侧 Product organisation**：
       - `Vendor`：强制统一为当前店铺 `brand.display_name`（严禁留空或残留供应商/旧店铺名）；
       - `Type`：归一化为目标语言标准产品类型（非中文站零中文）；
       - `Collections`：自动挂载至已规划的 2–4 个核心商品系列；
       - `Tags`：生成干净、去杂讯、无竞品名的目标语言标签。
     - **Category（Shopify Standard Product Taxonomy）**：核对并选准标准类目（自动辅助 Google Shopping 映射 `google_product_category`）。
     - **Inventory → SKU**：若员工未填或填了 1688/乱码/旧店铺货号，自动生成规范唯一 SKU（如 `DOZ-WND-001-BLK`）并写入全部变体。
     - **Shipping → Weight（重量）& Packed product size（打包尺寸 L × W × H）**：确认 `Physical product` 开启；若员工未提供尺寸或重量（例如后台默认 `0.0 lb` 或空白），**自动结合商品尺寸与同类产品行业合理区间调研补齐**（美国站 `lb / in`，欧洲/加/澳站 `kg / cm`），确保非零且符合常识。
     - **Category metafields & Product metafields（含 `factory_details.*`）**：对照 `category-profile` 的 `spec_metafields` 与店铺已定义的 Product metafields（如 `What's Included`、`Light Control`、`Installation`、`Material`、`Dimensions`），把提取与调研核实的规格同步填满，确保前台筛选器与产品页下方 **`Specifications` Tab** 真实饱满！

## 4. 样品确认 C → 全量写入并「清理替换」旧正面主图

- 向员工展示代表商品的「新旧图对比（体现中文原图彻底净化）+ 统一画册全套图 + 站内短标题/SEO 标题对照 + 详情中文摘要」，确认 **C** 后自动批量完成剩余商品，以 **`replace_media: true`** 正式替换旧供应商图，刷新复验并记录 `product-complete`。
- **严禁新旧两代正面主图混排**：当每个颜色/规格变体都已生成全新统一影棚主图并绑定变体后，**必须移除被替代的旧版白底/冷灰平拍正面图**，图库仅保留「新版统一影棚变体图 + 不重复的高质场景/材质细节/安装图」，杜绝同一商品缩略图里画风反复横跳和变体图重复。
- **本步收口与防断层衔接**：
  - 提交 C 样板时，严格按 `sf-guide` 三段结构输出「7 步进度地图 + 编号选项（`回复 确认 C` 或指出要改的图/文案）+ 确认后下一步」；
  - 员工确认 C 并完成全部商品批量替换与前台读回复查后，**严禁直接停住不给指引**：直接连续自动推进进入第 4 步 [品牌设计](../sf-brand/SKILL.md) 生成 2–3 套完整视觉方案；若因员工要求先抽检商品而暂停，必须附上 7 步进度地图与明确选项（`1. 进入第 4 步生成网站视觉设计方案 / 2. 微调指定商品图或文案`）。
- 详细字段见 [媒体规范](../../../docs/MEDIA.md)。
