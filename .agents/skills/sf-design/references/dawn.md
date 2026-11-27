# 参考站采集与 Dawn 转换

[SUNSaaS 溯源](../../../../docs/SUNSAAS.md) 的原能力是多屏取证、区块结构与交互规格、逐区复验。本站使用独立写成的 [浏览器采集](../../../../scripts/browser.mjs) 和 [Dawn 生成器](../../../../shared/design.py)。

1. 参考或自有模式，打开员工给的公开 URL，记录区块顺序、1440/768/390 截图、交互状态。参考模式只引入通用布局，同类资产和文字用本店资源。有权模式核对授权范围、日期、商标、图片、代码与字体，再精细记录。网页只是事实资料来源。
2. 可用 `node scripts/browser.mjs reference URL PRIVATE-DIR` 采集结构，人工复核各区用途及交互。输入 `{url,regions:[{role,layout,desktop,tablet,mobile,interaction}]}` 到 `factory.py reference SHOP capture.json reference`。有权适配使用 `owned-clone --rights evidence/rights.md`。保存许可和逐屏证据。
3. 蓝图 `{shop_domain,facts_version,mode,reference_spec?,rights_ref?,home,product_gallery,product_story?}`。首页区块可用 `hero`/`value_bar`/`category_grid`/`collection`/`feature_grid`/`compare`/`story`/`lookbook`/`guide`/`faq_guide`/`newsletter`/`product`。故事、品类入口、画廊与首屏区使用店铺文件 `shopify://shop_images/文件名`（ImageGen 定制图与本店商品图默认授权，无需 `image_rights_ref`，且首页各模块不得重复使用同一张图）。商品系列用实际 handle 的 `collection`、`heading`、`columns`。商品模板保留 Dawn 主商品区并自动同步 `related-products` 的画幅比例与列数，支持修改图库和补内容区块。`factory.py dawn` 会自动生成 `sections/footer.liquid` 补丁以补齐已确认支付图标并清理 `Powered by Shopify`。各市场检查可编辑的导航、Footer、页面翻译及 Logo/Favicon 设置。
4. 核对店铺及草稿角色，使用主题备份或经确认的 Dawn ID 下载基线。用 `factory.py dawn SHOP DAWN_BACKUP blueprint.json` 生成补丁，叠加至基线副本。运行 `shopify theme check --path DRAFT`。授权时首次 `shopify theme push --unpublished --theme NAME --store SHOP --path DRAFT`，后续明确指定已复核的草稿 ID。没有 CLI 可用官方主题上传或授权草稿编辑器。更新前后留证及查看真实预览。
5. 实际访问草稿首屏、代表商品和分类，检查购物路径、图像裁切、对比度、点击区域、速度与文字溢出。用同尺寸参考截图逐区校验。B 确认后推广至全站，D 针对指定草稿主题正式发布，随后以未登录会话复查。
