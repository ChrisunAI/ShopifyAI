# SUNSaaS 网站复刻能力移植

## 原始来源

在已授权的本地 SUNSaaS 仓库读取 `.claude/skills/clone-website/SKILL.md` 和根目录 `LICENSE`。核对的 main 提交为 `8a4c4742d3a4e420684df33e738da2b4d509b952`。Skill 目录只含该文档。采集代码示例内嵌其中，原流程需要浏览器工具，输出组件规格、截屏、资产与基于 TanStack Start、shadcn/ui、Tailwind v4 的页面，并用 pnpm 构建。原文件里的流程文字作为设计来源读取。

根目录 ShipAny 许可限制原始代码与资料的公开再分发，本次未确认该 Skill 有单独可分发许可。员工包使用独立实现的适配器，未打包原 Skill、ShipAny/TanStack 代码、下载的第三方资产或凭据。Dawn 使用店铺已有主题或单独取自 [Shopify 官方 Dawn](https://github.com/Shopify/dawn)，本工程仅分发独立补丁及生成器。

## 提取与接入

| 原 Skill 的可复用方法 | 本工程的入口与结果 |
| --- | --- |
| 先摸清页型、区块顺序及主要交互，再实现 | [浏览器采集](../scripts/browser.mjs) 在 1440、768、390 像素抓截图和区块几何、角色、链接/按钮/折叠控件数。交互状态由 Codex 进浏览器复核。 |
| 为每个区块保留布局和响应式规格 | `factory.py reference` 生成标准区块规格。参考模式只保留通用布局。自有站模式先核对授权证据，可保留尺寸、断点与交互规格供后续适配。 |
| 据规格独立重建，再逐区核对 | [Dawn 生成器](../shared/design.py) 将参考顺序和布局映射到当前店铺的首页蓝图及 Dawn JSON Sections/Blocks。商品模板沿用 Dawn 原生主商品区块。 |
| 同尺寸重新打开比较，再修细节 | [sf-design 操作手册](../.agents/skills/sf-design/references/dawn.md) 要求实际打开草稿与参考站，核对首屏、商品、移动端和购买行为。 |

默认接入只使用同源采集，跨站图片和外部字体不进入自动脚本。授权站点的精细设计和交互由 Codex 在草稿主题按凭证实施，可单独附素材引用。当前转换覆盖首页已声明的通用区块和原生商品模板。复杂自定义交互、字体、视觉逐像素验收须以真实草稿为准。

## 复现方法

1. `python3 scripts/demo.py prepare --dawn DAWN_PATH` 生成虚构店铺和基线补丁。
2. 运行 `node scripts/browser-demo.mjs`（开发端需可用 Playwright/Chrome）采集参考站截图与无版权内容的结构输入。
3. 用 `python3 scripts/reference_demo.py DAWN_PATH` 将浏览器产出的结构适配到另一家演练店铺的 Dawn 首页。结果含来源区块顺序、转换后的 Sections、首屏布局及商家内容检查。
4. 真店按 `sf-design` 在授权的未发布主题验证。演练浏览器使用的是本地夹具，Shopify 服务端 Liquid 渲染待授权测试店验收。
