# Dawn 商品页

以当前店铺下载并备份的 Dawn 为基线生成草稿补丁。商品标题、价格、变体、数量、购买按钮、评分和应用区块继续由 Dawn 和店铺后台管理。生成器仅更改指定的图库设置，清理完整匹配 Dawn 15.4.1 原版的占位区块，并加入以下可编辑内容。

## 商品详情和客服入口

在 Shopify 后台「设置 → 自定义数据 → 商品」建立 `factory_details` 命名空间中的商品元字段。支持单行、多行和富文本。逐商品填入已确认的材质、尺寸、包装内容、兼容性或养护信息。翻译主题编辑器里的区块标题和行标签，也翻译商品元字段。字段没有值时隐藏对应行，商品没有任何有效行时隐藏整个详情区域。 [Shopify 商品元字段](https://shopify.dev/docs/api/liquid/objects/metafield) · [Shopify 主题设置和翻译](https://shopify.dev/docs/storefronts/themes/architecture/settings/input-settings)

商品蓝图可在默认模板配置详情和客服，也可用 `product_templates` 配置类目模板。下面是蓝图的商品配置片段。

```json
{
  "product_gallery": "thumbnail",
  "product_contact_page": "contact",
  "product_details": {
    "heading": "Détails du produit",
    "rows": [
      {"key": "material", "label": "Matière"},
      {"key": "dimensions", "label": "Dimensions"}
    ]
  },
  "product_templates": {
    "ceramique": {
      "product_gallery": "stacked",
      "product_details": {
        "heading": "Détails de la pièce",
        "rows": [
          {"key": "material", "label": "Matière"},
          {"key": "care", "label": "Conseils d’entretien"}
        ]
      }
    }
  }
}
```

购买按钮下方的客服区块读取 Shopify 已配置的配送政策和退款政策。选填的 `product_contact_page` 是公开客服联系页的 handle，需在当前经营事实中已确认客服邮箱。政策未填写，或页面缺失、未发布时，隐藏相应入口。正文、标题和链接由政策或页面在对应语言和市场中提供，市场差异在政策页和结账中验收。 [Shopify 政策对象](https://shopify.dev/docs/api/liquid/objects/policy) · [Shopify 多语言 URL](https://shopify.dev/docs/storefronts/themes/markets/multiple-currencies-languages)

新类目模板沿用默认图库和客服页配置，可显式覆盖。每套模板可独立配置商品详情。已有同名 JSON 模板时以该模板作为基线，未指定图库时沿用该模板的图库设置。共用 `product_story` 在真实模式下需提供 `scope_evidence`，记录商家确认其适用于这套模板覆盖的所有商品，实际商品差异填进各自的元字段。

## 草稿与正式店铺验收

1. 将 `dawn-patch-manifest.json` 中列出的文件叠加到备份副本，运行 `shopify theme check`，并上传到明确授权的草稿主题。Theme Check 可能对 `sf-product-support.liquid` 报 `OrphanedSnippet`。演练打包脚本核对商品 JSON 模板中的实际调用，并在报告中记录该警告。 [Shopify OrphanedSnippet 检查](https://shopify.dev/docs/storefronts/themes/tools/theme-check/checks/orphaned-snippet)
2. 在草稿主题编辑器选择默认或类目模板和对应商品。用 1440px 和 390px 分别验证变体切换、售罄状态、媒体、加入购物车和各个配送、退款、客服链接。在另一件商品上验证空字段隐藏和不同内容。走真实店铺的 B 确认，再按 D 及其他发布要求继续。
3. 新类目模板可在草稿预览，Shopify 后台只列出当前发布主题的模板供商品分配。完成授权发布后，按批准的商品清单逐一分配并读回，再在未登录会话复验。 [Shopify 模板预览与分配](https://help.shopify.com/en/manual/online-store/themes/theme-structure/templates)

## 品牌规范

选中方向后，将品牌视觉写入建站蓝图。生成器把字体、间距、按钮形状及文字配色应用到 Dawn，保留主题编辑器中的商品网格、筛选和原生购买区。下面以器皿类为例；每店根据已确认商品与品牌重新选择。

```json
{
  "brief": {
    "audience": "为小餐桌配成套餐具的家庭",
    "category": "陶制餐具",
    "art_direction": "柔和侧光、实拍釉面特写、餐桌尺度",
    "navigation": "按器型进入系列，在搜索中可用实际品名查找",
    "product_focus": "在购买控件旁区分口径、容量、颜色",
    "mobile": "保留完整器型，触控购买区先于延伸搭配"
  },
  "visual_system": {
    "paper": "#FAF8F4", "surface": "#EFE9DF",
    "dark_surface": "#1F1B1D", "on_dark": "#F7F4EE",
    "ink": "#221E20", "accent": "#752D3B", "on_accent": "#FFFFFF",
    "accent_secondary": "#B88B58",
    "heading_font": "editorial-serif", "body_font": "modern-grotesk",
    "spacing": "generous", "button_shape": "soft",
    "ambient_effect": "editorial-glow", "footer_tone": "dark"
  },
  "footer_columns": [
    {"heading": "Shop", "menu": "footer-shop"},
    {"heading": "Customer Care", "menu": "footer-care"},
    {"heading": "Company & Legal", "menu": "footer-legal"}
  ],
  "discovery": {"columns_desktop": 3, "columns_mobile": "2", "image_ratio": "square"}
}
```

字体支持 `editorial-serif`、`luxury-didot`、`modern-grotesk`、`geometric-sans`、`warm-humanist`、`humanist-sans`、`system-sans` 以及 Dawn 已配置的 `dawn-heading`、`dawn-body`（自动覆盖 `:root` 全部 Dawn 字体变量确保全站零字体打架）。氛围特效 `ambient_effect` 支持 `editorial-glow`、`soft-mesh`、`subtle-grain`、`clean`；页脚色调 `footer_tone` 支持 `dark`（默认旗舰深色锚点）、`tinted`、`light`。首页完整支持 10 大组件：`sf-hero`、`sf-value-bar`、`sf-category-grid`、`featured-collection`、`sf-feature-grid`、`sf-compare-grid`、`sf-story`、`sf-lookbook`、`sf-faq-guide`、`sf-newsletter`。可调用 `python3 scripts/factory.py category-profile <category>` 获取 8 大跨境核心品类的推荐画幅（`portrait` / `square`）、视觉方向、首页模块编排与产品页 `factory_details` 规格键；补丁默认同步美化 Dawn 侧滑抽屉购物车（建议在主题设置启用 `cart_type: "drawer"`）与相关推荐区。

## 员工确认文件

文件均存放于当前店铺独立目录，由 Codex 生成、核对并向员工展示。上传前按实际所在的 Shopify 后台核对并准备写入。用已上传草稿的真实预览，截图时设置设备像素比 1，分别保存首页与代表商品在 1440px 和 390px 的可读画面。

B 使用 `design/selection.json`。`theme_id` 填实际草稿编号，`theme_snapshot` 使用和后续 QA 相同的实际草稿版本标识。`blueprint_sha256` 从本次生成器输出的 `dawn-patch-manifest.json` 读取。生成器已保留蓝图和每个补丁文件摘要。下面的占位值均需替换。

```json
{
  "shop_domain": "test-design.myshopify.com", "facts_version": 1,
  "direction": "柔和侧光的餐桌器皿", "theme_id": "<草稿主题编号>",
  "theme_snapshot": "<实测主题版本>", "role": "unpublished",
  "blueprint_sha256": "<此次生成的摘要>",
  "product_id": "<实际商品编号>", "product_path": "/products/ceramic-bowl",
  "logo": "brand/selected-logo.png",
  "previews": {
    "home_1440": "design/home-1440.png", "home_390": "design/home-390.png",
    "product_1440": "design/product-1440.png", "product_390": "design/product-390.png"
  }
}
```

员工看过所选设计和四张预览后，按确认人的实际答复保存证据文件，执行 `approve SHOP B ACTOR EVIDENCE REVISION THEME_ID`。Logo 支持 PNG、JPEG 和 SVG。保存复核时使用的实际草稿主题版本；后续实测的主题版本改变时，重新采集预览并取得 B。

C 使用 `goods/sample-selection.json`，结构为 `{shop_domain,facts_version,selection_id,product_ids:[...]}`。从 Shopify 全量商品目录中选 1–3 个实际商品编号（单商品店选该件），优先覆盖不同品类。逐件展示已复核的标题、详情、SEO 标题/描述和 ImageGen 原创成品图库（已上架商品原图默认授权，无需额外授权证明）。员工明确同意后执行 `approve SHOP C ACTOR EVIDENCE REVISION SELECTION_ID`。D 发布还会重新核对该主题、全量商品实际回读和当前预审。
