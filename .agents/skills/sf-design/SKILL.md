---
name: sf-design
description: 建站助手内部的首页 ImageGen 素材定制、Dawn 2.0 组件化装修、参考站重构与双端视觉验收。员工通过 sf-guide 进入。
---

# 网站装修（TOP 级独立站视觉标准 + Dawn 2.0 旗舰组件库）

仅在员工于 [品牌设计](../sf-brand/SKILL.md) 选定视觉方案（或提供参考网站 URL）后执行。参考站模式另见 [Dawn 与参考站手册](references/dawn.md)。

## 1. 先建页面与导航（消除截图时的默认乱菜单和 404）

- **高效衔接建议**：在推送 Dawn 草稿做最终双端截图前，先按 [页面与导航](../sf-pages/SKILL.md) 完成独立页面（About/Contact/FAQ/Payment/政策页）、内置政策同步及顶部/页脚导航菜单配置，这样草稿一推上去就是完整的真菜单、真页脚、零 404，也避免后期改页脚导致主题快照失效。

## 2. 强制使用 ImageGen 定制杂志级全站视觉素材

- **首页 Hero 大图、Collection 分类页头图、品牌故事/场景大图、选购对比模块配图、测量/使用指南配图** 必须通过 Codex 内置 ImageGen 按选定品牌调性定制生成，并上传至 Shopify Files（`shopify://shop_images/...`）。ImageGen 原创图默认具备使用权，**无需索要版权证明**。
- **视觉质感硬标准（对标欧美 TOP 品牌，每张必检）**：
  - **Hero 首屏横幅（`16:9` 或 `21:9` 宽屏大片）**：必须是**真实自然光建筑/家居/生活场景大片**，真实融入本店代表产品，画面左侧留出呼吸负空间以便叠加清晰标题与 CTA 按钮；**严禁拼贴画、严禁浮空抠图、严禁廉价纯色背景**；
  - **Collection 分类页头图（`16:10` 横版场景）**：为主要商品系列配一张呼应品牌色调的精致场景头图，彻底告别空白干瘪的默认分类页；
  - **色彩温度与光影全站统一**：首页所有配图、分类图与商品图保持一致的色温和自然光质感；
  - **绝对零文字乱码/零中文/零虚构认证贴片**：每张素材必须实际目视检查，不满意立刻重生成。

## 3. 使用 Dawn 2.0 旗舰组件库落地全站（首页 + 分类页 + 产品页 + 合规页脚）

- 确认店铺已有 Dawn 草稿主题（**绝不直接改动已发布的在线主题**）。
- 通过 `factory.py dawn` 构建完整补丁（蓝图必须开启 `storefront: true`），自动落齐以下 **四大核心页面架构**：
  1. **旗舰首页（`templates/index.json`）**：
     - `sf-hero`（推荐 `layout: "full"` 全宽沉浸式首屏大片 + 胶囊 Eyebrow + 主副按钮 + `trust_note` 信任微条）
     - `sf-value-bar`（紧贴首屏下方，自带极简线条图标的 3–4 项信任保障条）
     - `featured-collection`（开启悬停切换第二张场景图 `show_secondary_image: true`，统一商品卡片画幅）
     - `sf-compare-grid`（选购对比卡片，带角标胶囊、价格与原生 `product` 绑定）
     - `sf-story`（品牌理念与场景故事）
     - `sf-faq-guide`（选购/测量指南 + 卡片式折叠 FAQ）
  2. **品牌级 Collection 分类页（`templates/collection.json`）**：
     - 蓝图配置 `discovery`（推荐 `columns_desktop: 3` 或 `4`、`image_ratio: "square"`）与 **`collection_hero`**（品牌色调头图区 + 面包屑 + 商品数量徽章 + 有价值的系列介绍 + ImageGen 横版场景图 + 购物承诺条）；
     - 网格自动开启 `show_secondary_image: true`（悬停展示使用场景图），告别简陋空列表！
  3. **TOP 级产品页框架（`templates/product.json`）**：
     - **顶部首屏**：左侧为统一 `1:1`/`4:5` 干净商品图库（`thumbnail_slider`，手机端显示缩略图）；右侧**仅保留高转化核心购买信息**（品牌名、商品标题、价格、变体选择、数量、加购/快捷结账按钮、带图标的 `sf-product-support` 配送/退货/客服信任条），**系统自动移除右侧原本臃肿挤在一起的长篇描述！**
     - **下方全宽多 Tab 详情区（`sf-product-tabs`）**：在蓝图中配置 `product_tabs`（或在 `storefront: true` 时自动生成并可深度定制），为顾客提供清晰的横向 Tab 切换：
       - Tab 1：**Product Details**（自动全宽精美排版渲染 `product.description`）
       - Tab 2：**Specifications / What's Included**（双列参数规格表，支持自定义行或 `factory_details` 元字段）
       - Tab 3：**Measuring, Fit & Care**（实用的尺寸测量/安装/护理指引）
       - Tab 4：**Shipping & 30-Day Returns**（基于事实库的配送时效与退货双卡片 + 政策链接）
       - Tab 5（可选）：**Product FAQ**（商品高频折叠问答）
  4. **GMC 合规品牌同色系 4 列页脚（`sections/footer-group.json`）**：
     - `factory.py dawn` 会**自动把「品牌名 + 对外经营法律主体（`company.legal_name`）+ 公开客服邮箱 + 电话 + 公开商业地址」作为第 1 列直接嵌入 Dawn 原生 Footer 导航列网格中**，与 `Shop` / `Customer Care` / `Company & Legal` **并列同排，位于支付图标与版权栏上方**，且自动继承品牌页脚配色与排版（**彻底杜绝主体信息掉在版权栏下方和丑陋的默认蓝色链接**！）。
- **同步配齐全局细节**：
  - 在 Dawn 主题设置（`settings_data.json` / Theme Customizer）配置所选 **Logo**、**Favicon**、**顶部 Announcement Bar（简短克制如免费配送/30天退货）**、Header/Footer 菜单绑定与支付图标开启；
  - 清理所有默认残留（`Talk about your brand`、无效社媒 `#`、`Powered by Shopify`、空商品系列）。

## 4. 推送草稿、四维实拍质检与记录确认 B

- 使用 Shopify CLI 运行 `shopify theme check` 验证零新增报错，推送到未发布 Dawn 草稿主题（备份原草稿）。
- 实际打开草稿的 **① 首页、② Collection 分类页、③ 代表商品页（含下方 Tabs 切换实测）、④ 页脚与关键独立页（About / 折叠 FAQ）**，分别截取 **1440px 桌面端** 与 **390px 移动端** 完整页面图，按 TOP 独立站审美目视把关：
  - 若 Hero 仍有纯色死板感、产品页左侧图拉长变形、Footer 主体落到版权下方、或页面显得空洞廉价，**必须主动迭代优化到位后再往下走！**
- 将最终草稿编号、蓝图和 4 张双端实拍图落盘为 `design/selection.json` 并完成 **B** 绑定，确认 [页面与导航](../sf-pages/SKILL.md) 已全部同步后，进入 [全站检查](../sf-qa/SKILL.md)。
