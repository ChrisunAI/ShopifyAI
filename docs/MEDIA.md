# 品牌图与商品图操作规范

## 品牌与首页

用 ImageGen 生成新标识与首页横幅/模块配图时先看小尺寸效果、文字拼写、边距及深浅底对比。确认后以高分辨率原档留存，再为 Dawn 分配 Logo、移动端大小和 favicon。商家已有品牌素材及 ImageGen 原创素材均默认具备合法使用权，无需向员工索要额外版权或拍摄授权证明。

## 商品图

1. 从 Shopify 按商品 ID、真实变体 ID 和 SKU 取原图与资料，保留本地原件备份。**所有已上架至 Shopify 商品库的图片均默认已获得商用及改图授权（或商家自拍）**，严禁向员工索要商品图授权证明。先选择 1–2 款代表商品制作样板。
2. **处理员工上传的中文图文与含中文 1688 原图**：员工上传中文标题、中文变体名、中文参数表图或带中文角标的 1688 原图完全正常。中文参数表/对比海报仅用于提取真实规格（写入 `factory_details` 元字段与 `Specifications` Tab），**绝不上传为商品图或直译成文字海报**；带中文贴片的实物原图送入 Codex 内置 ImageGen 图生图时，提示词必须指令彻底剥离全部中文文字、角标、水印、贴片与廉价抠图感，仅 100% 忠实保留产品轮廓、织纹、颜色和真实配件，并重构为目标国家高端独立站统一影棚/室内杂志实拍（全店商品主图共用同一柔和背景色板与光影，呈现立体质感而非死板平面矩形；画面绝对零文字、零乱码英文、零国内环境穿帮）。同时将 Shopify 变体 Option Name 与 Option Value 同步本地化。
3. 并排对比原图与候选，重点检查 11 项：基础 6 项（`shape,color,details,quantity,view,crop`）+ 净化与旗舰 5 项（`no_foreign_text` 零中文、`no_watermark` 零水印贴片、`no_garbled_text` 零 AI 乱码英文、`target_market_localized` 符合目标国居住审美、`consistent_studio_style` 全店同系列底色光影统一）。候选不合格时重绘。**多变体精准配额铁律（代码层硬拦截）**：主色/主款保留完整 **5–7 张套图**（1 张影棚主图 + 4–6 张公共场景/细节/功能/尺寸图，公共图 `variant_id: null`，第 2 张优先放杂志级使用大景以适配 Collection 悬停切换）；**其余每个不同颜色/款式变体仅生成 1 张同影棚底色专属主图**（挂对应 `variant_id`），**严禁为次要颜色单独再做场景/细节套图**（纯尺码/包装数量变体直接复用同色主图，0 新增生图）。单品合格总图数支持 5–25 张，且公共图 `variant_id: null` 可基于该商品任意已登记原图生成。
4. 商品图写入前记录旧图库与变体顺序备份。确认样板 C 后，按 **`replace_media: true`（默认替换模式）用全新原创套图正式替换掉旧供应商图**，避免前台残留 1688/中文/同质化旧图。上传优先使用 `scripts/admin-session.mjs upload-files`（无头 `setInputFiles` 一次性批量注入，不弹文件框、不抢鼠标），写入后用 `node scripts/browser.mjs verify-variants` 无头极速核对每个变体前台展示。

## Codex 执行字段

- `goods SHOP products.json` 为当前店登记 `shop_domain,facts_version,products`。每个商品含 `product_id,sku,title,variant_ids,source_images`。原图项含 `file,view,variant_id`（`source_kind` 可选，默认 `merchant_photo`，默认内置 `rights_status: "authorized_by_store"`，无需 `rights_evidence`；仅显式标记 `restricted`/`revoked` 时才拦截）。公共通用图库的图片 `variant_id` 填 `null`，变体专属图片用真实变体 ID。支持读取 JPEG/PNG 的尺寸与哈希。
- `media-review SHOP review.json` 使用 `shop_domain,facts_version,product_id,images`。图片项含 `file,source,variant_id,view,operation,alt,comparison_evidence,checks`。操作可为 `original`、`crop`、`background` 或 `composite`。视觉检查逐项记录为布尔值：`shape,color,details,quantity,view,crop,no_foreign_text,no_watermark`。文件名须为语义化英文，禁止中文或 `-test` 临时标记。
- 写入按已核对顺序使用审核通过的 `approved_media`（默认 `replace_media: true` 替换供应商旧图；仅在显式传 `replace_media: false` 时才保留旧图）。图片写入后的 Shopify 媒体 ID、变体关联与顺序另存实际回读证据。
- `media-inspect SHOP file` 检查已保存的本地图片，含实际 Shopify CDN 样本。

## 实际商品逐件制作和核销

先在 Shopify 商品后台清除过滤条件，读完分页，保存列表、商品总数、变体与原图。传给 `goods` 的根对象另含 `inventory_evidence`（该记录的店内文件）及 `inventory_count`。两者用于全量验收。每件商品登记 `category`，可用 `home/apparel/accessories/electronics/window-coverings` 的默认镜头，或提供自己的品类名和 `shot_briefs` 数组（5–7 个互异镜头目的）。

Codex 对每件商品执行内置 ImageGen 原图编辑，留存每张图的生成记录（工具、源文件、请求、输出文件）、原图对照和手机截图。`media-review` 中每张成品另填 `generator: "ImageGen"`、`generation_evidence`、与计划对应的 `shot_brief`。多变体商品中不同颜色/款式变体可以共享同一主图 `shot_brief`，单品合格总图数支持 5–25 张（且至少覆盖 4–5 个互异镜头视角）；无需因为没有授权证明文件或 XMP 标签而阻断制作或写入。

`listing-review SHOP input.json` 审核具体商品的四项本地化文案（`title,description_html,seo_title,seo_description`）。**必须执行双标题规范**：① 站内显示标题 `title` 保持极简清爽（欧美市场推荐 20–45 字符、硬上限 `≤ 58` 字符；中文站 `≤ 28` 字符），仅写「核心品类 + 关键尺寸」，确保桌面与手机端均在 1–2 行内且严禁供应商货号/竖线堆词；② 搜索标题 `seo_title` 面向搜索引擎长尾关键词（推荐 50–65 字符、硬上限 `≤ 75` 字符），融合核心卖点、适用场景、规格与品牌名。`benchmark` 支持**品类级轻量对标**（`key_selling_points` ≥ 3 条 + `application`，不强制抓取 Amazon ASIN），或可选附真实 Amazon 商品页 `sources`。详情 HTML 须包含至少 3 个清晰的 `<h2>`/`<h3>` 决策章节（核心卖点、规格参数与包装清单、测量/安装与护理指南）。仅在全部声明核实后填 `all_claims_checked: true`。

C 确认前只制作 1–2 款代表商品样板。C 通过后余下商品逐件执行相同流程。每件通过 `prepare` 备份后，把四项文案和完整新图库（`replace_media: true`）作为一次商品内容变更正式替换写入 Shopify，刷新回读并核对每个变体前台展示，再执行 `verify` 与：

```text
python3 scripts/factory.py product-complete SHOP complete.json
python3 scripts/factory.py catalog-check SHOP
```

`complete.json` 含 `shop_domain,facts_version,product_id,action_id,after,variant_evidence`。`after` 为刚才核验的四项文案与完整图库，`variant_evidence` 以每个真实变体 ID 映射到实测文件。全量核销会重查目录、样品、原文件与证据指纹，以及每件的已验证写入。遇到缺图，先改用有依据的特写与不同使用场景，仍不足则记录该 SKU、现有合格数和需补原图，继续其他商品。补齐后只重做该商品的审核与核销；若属于已选 C 样品，应重看变更后的样品集。当前全量验收没有少图豁免。

每个已确认销售市场各运行一次 `listing-review`，首次登记的市场用作商品基础文案，同一市场重跑更新该市场。当还有其他市场时，`prepare` 的商品变更中包含 `translations`，以其他国家代码映射到各自完整的四项文案。按对应市场及其启用语言写入 Shopify 翻译，刷新商品与翻译后台并核对实际本地化页面，然后用同结构 `after` 做 `verify`。在 `product-complete` 另附 `translation_evidence`，将每个附加市场映射到该市场四项译文的真实回读文件。
