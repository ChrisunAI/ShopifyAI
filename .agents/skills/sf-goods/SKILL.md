---
name: sf-goods
description: 建站助手内部的 ImageGen 原创商品套图制作、中文源素材清洗本土化、双标题标准文案与 Shopify 替换写入。员工通过 sf-guide 进入。
---

# 商品制作（全品类画册级原创套图 + 中文源图彻底净化 + 双标题高转化 Listing 标准）

核心目标：无论员工上传的是**服装、美妆、3C、家居、厨具、宠物、户外还是珠宝**，也无论原始资料是否带**中文标题、中文变体、满屏中文牛皮癣/水印的 1688/淘宝图**，本阶段都将其转化为 **100% 符合目标国家该品类审美的品牌画册级原创套图**，并写出符合 **双标题规范（站内极简短标题 vs 搜索引擎 SEO 关键词标题）** 的本地化文案与品类专属规格元字段。

## 0. 内置默认图片授权与开局商品状态体检（严禁卡在授权或空上架）

- **默认已获合法授权**：凡员工已在 Shopify 后台上架的商品原图，默认具备商用/改图授权或商家自有实拍（`source_kind` 默认 `merchant_photo`，`rights_status` 默认 `authorized_by_store`）。
- **严禁向员工索要授权文件**：仅当员工明确告知某图禁图（标记 `restricted`/`revoked`）时才排除。
- **开局商品状态体检（提前排雷，避免第 6 步巡检出现空列表/全部售罄）**：
  1. 若店铺后台**尚未上传任何商品（0 件）**：礼貌暂停 1 次，一句话引导「请先在 Shopify 后台「产品 → 添加产品」上传至少 1 款待售商品和原图（不用翻译、不用改图），传完回复「已传」我立刻继续」；
  2. 若商品处于 **Draft（草稿）** 或**未勾选 `Online Store` 销售渠道**：在新建站（`new_store`）确认 C 后，由工具写入商品时**同步切为 Active 并勾选 `Online Store`**，同时顺手清理 1688 导入残留的无依据高额划线原价（`Compare-at price`）；
  3. 若检测到商品售价为 `$0` 或全店库存为 `0`（前台全部显示 Sold out），在样板 C 卡片里附 1 行直白提醒员工顺手填好售价/库存，不阻断制图。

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

前台核验通过 `verify-variants` 传入 Shopify 后台完整变体 ID 清单。检查每个 ID 实际渲染的图片、价格与购买状态，另实点一组多选项以检查联动。将核验 JSON 登记为逐变体证据。

## 2. 全商品完整 5–7 张套图 + 多颜色/款式各 1 张主图（尺码共用，绝不漏做细节/场景图！）

先调用 `python3 scripts/factory.py category-profile <category>` 获取该品类的推荐画幅比例和镜头计划，登记完 `goods` 目录后**必须运行 `python3 scripts/factory.py media-plan SHOP`** 锁定全店精准图片配额，再挑 **2 款代表商品**（单品店选 1 款，多品类各挑 1 款，最多 3 款）做样板，经员工确认 **C** 后静默批量制作其余商品：

- **统一配图与防时间爆炸硬铁律（代码层硬校验拦截！既绝不漏做细节/场景图，也绝不为多颜色重复做套图！）**：
  - **1. 无变体 / 单变体 / 纯尺码变体商品（1 个视觉外观）**：必须制作完整 **5–7 张套图**——**1 张统一影棚立体主图 + 4–6 张场景/细节/结构/使用/配件图**（`variant_id: null`；如存在 S/M/L 或多尺寸变体，全部尺码共用同一张主图，尺码写入变体属性和详情），**严禁只做 1 张主图而漏掉细节图和场景图！**
  - **2. 多颜色 / 多视觉款式变体商品（N 个颜色或款式 × 任意尺码）**：**每个颜色或视觉款式只生成一张主图**（保持机位、背景和灯光一致，同色同款多尺码直接共用该组主图），**同时全商品共享 1 套 4–6 张场景/细节/结构/使用展示图（`variant_id: null`）**！例如「两色三尺码」共制作和上传 **2 张颜色主图 + 4–6 张共享场景/细节图 = 6–8 张**（关联到全部 6 个 Shopify 变体并逐一核验），**严禁为每个颜色各自单独制作一套场景/细节图，也严禁砍掉共享场景/细节图导致整款商品只有 1–2 张主图！**
  - **3. 颜色 × 尺码自动去重**：工具从 Shopify 读取每个变体实际的选项和值，录入 `variant_options`。按颜色、款式等视觉选项分组，纯尺码直接复用本组主图，并关联到同组全部尺码。无法确认是否改变外观的选项保留独立核对。
- **严禁在第 3 步逐款反问员工琐碎商品参数**：
  - 严禁停下来问员工「这款是不是二手？有没有明确尺寸、材质、重量？」——商品尺寸、材质、配件优先从已有原图和后台描述直接提取，分类、标签和内部 SKU 可使用内置规则。重量、材质、打包尺寸及可售数量从现有资料核验。必要缺项随 C 集中处理，继续加工资料齐全的商品。
- **全店统一画册主图铁律（消除拼凑感、死板抠图与多宫格拼接条）**：
  - **按品类选对画幅**：服装鞋包、珠宝配饰优先 **`4:5` 竖版（`portrait`）**；家居、3C、美妆、厨具、宠物、户外优先 **`1:1` 正方形（`square`，≥ `1200×1200`）**；长宽比严禁超 `2:1`，**严禁生成多宫格或横向/竖向多图拼接条**！
  - **背景色板与影棚光感统一**：全店商品及变体主图共用中性影棚底色与自然侧光。商品图可在第 3 步完成，网站正式配色由第 4 步确认。
  - **按品类呈现立体高级质感（绝不画死板平面贴片）**：
    - 家纺/窗帘/垫子：呈现优雅立体织物垂坠/褶皱光影或极简建筑微距陈列；
    - 服装/鞋包：呈现自然版型垂感、真实穿搭廓形或质感平铺造型；
    - 3C/硬件：呈现精密 45° 工业设计立体角、金属/磨砂光感与清晰接口；
    - 美妆/护肤：呈现柔光洁净瓶身 + 独立一镜拍膏体/精华微距质地；
    - 厨具/宠物/户外/珠宝：呈现自然光真实材质光泽、比例感与真实使用状态。
- **逐图 11 项硬质检（`media-review`）**：基础 6 项（`shape`、`color`、`details`、`quantity`、`view`、`crop`）+ 净化与旗舰 5 项（`no_foreign_text`、`no_watermark`、`no_garbled_text`、`target_market_localized`、`consistent_studio_style`）。文件名使用语义化英文。成图记录的 `view` 与实际源图角度相符。尺寸信息写入变体属性和规格文案。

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
     - **Shipping → Weight（重量）& Packed product size（打包尺寸 L × W × H）**：确认 `Physical product` 开启；若员工未提供尺寸或重量（例如后台默认 `0.0 lb` 或空白），**从已验证的规格与包装资料填写**（美国站 `lb / in`，欧洲/加/澳站 `kg / cm`）。在目录的 `verified_attributes` 同步登记证据对应的 `weight`、`weight_unit` 和 `packed_dimensions`，缺失时保留待核验。
     - **Category metafields & Product metafields（含 `factory_details.*`）**：对照 `category-profile` 的 `spec_metafields` 与店铺已定义的 Product metafields（如 `What's Included`、`Light Control`、`Installation`、`Material`、`Dimensions`），把提取与调研核实的规格同步填满，确保前台筛选器与产品页下方 **`Specifications` Tab** 真实饱满！

## 4. 样品确认 C → 静默全量批量写入、无头变体核验与无缝推进（拒绝逐件卡顿与聊天刷屏！）

- **提交样板 C**：仅针对选定的代表商品展示简洁对照（原图 vs 新套图摘要 + 站内短标题/SEO 标题对照 + 详情中文摘要），并附上 `python scripts/factory.py progress SHOP` 原样进度地图与明确编号选项（`回复 确认 C` 或指出微调项）。
- **C 确认后的极速批量静默流水线（严禁每做 1 款停 1 次！严禁往聊天窗口倾倒几十张大图！）**：
  1. 收到「确认 C」后，**在同一回合内直接连续启动批量处理**（严禁只回一句“收到，即将开始批量生成”就停住！）；
  2. 按 `media-plan` 配额批量生成剩余商品图并全部落盘到 `stores-private/<SHOP>/media/`，**严禁在聊天流中逐张展示全部批量商品大图**；
  3. 上传写入 Shopify 时使用 **`python3 scripts/factory.py admin-upload-files SHOP <后台网址> <文件...>`（底层无头模式 + `setInputFiles` 一次性批量传完单款全部图片，绝不弹系统文件框、绝不抢员工鼠标）**，以 **`replace_media: true`** 正式替换旧供应商图，并移除被替代的旧版白底/冷灰平拍正面图（**严禁新旧两代正面主图混排**）；
  4. 变体前台核验调用 `verify-variants` 时传入后台读取的完整变体 ID 清单（`--variant-ids`）。检查图片、价格、可购状态及译名，随后登记 `product-complete`；
  5. 全部商品完成后运行 `python scripts/factory.py media-gallery SHOP` 生成本地审核总览 `goods/media-gallery.html`，并用 `catalog-check` 确认完成。展示商品完成汇总与总览页，直接进入第 4 步 [品牌设计](../sf-brand/SKILL.md)，先制作两套 Logo 与 Favicon 供员工选择。
- 详细字段见 [媒体规范](../../../docs/MEDIA.md)。
