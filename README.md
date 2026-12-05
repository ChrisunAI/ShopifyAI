# ShopifyAI建站助手

适合已经注册 Shopify 店铺、绑定域名并上传真实商品的员工。打开 Codex 后全程中文使用。

## 员工安装与开始（主力适配 Mac mini M4 / macOS Apple Silicon，兼原生支持 Windows）

1. **获取最新版本（两种方式均保证拿到最新 `v10.9.7`）**：
   - **安装包方式（推荐无 Git 环境）**：从 GitHub Releases 最新版页面（`https://github.com/ChrisunAI/ShopifyAI/releases/latest`）或团队群下载并解压 `ShopifyAI建站助手-v10.9.7.zip`，保留隐藏的 `.agents` 文件夹（支持含空格或中文的文件夹路径）；
   - **Git 克隆方式（推荐管理员装机，后续一键自动更新）**：运行 `git clone https://github.com/ChrisunAI/ShopifyAI.git ShopifyAI建站助手`；日后重新运行 `bash scripts/install.sh` 或 `scripts/install.ps1` 时会自动从 `origin/main` 拉取最新版（不触碰 `stores-private` 店铺数据）。
2. **管理员首次装机自检（仅新机器首次执行 1 次，日常建站员工绝无需碰终端命令）**：
   - **Mac mini M4 / macOS（主力推荐）**：运行 `bash scripts/install.sh`（自动补齐 `/opt/homebrew/bin` 路径、安装项目内 Playwright 与 Shopify CLI、固定复用本机 Google Chrome）。
   - **Windows 兼容**：在项目文件夹内运行 `powershell -ExecutionPolicy Bypass -File scripts/install.ps1`（无需 WSL/Ubuntu）。
3. **开始建站**：用 Codex 打开整个 **ShopifyAI建站助手** 文件夹，输入 **开始** 或 **开始建站**，或从技能选择器选「ShopifyAI建站助手」 / 输入 `$sf-guide`。
4. 回复数字或选项名称。选择新店时，工具自动查企业与域名并汇报（不让员工手查政府网站、不阻塞流程），随后自动弹出本店铺独立 Google Chrome 窗口完成 **1 次登录**并常驻后台复用（零反复登录与验证码循环），自动安装并启用 **Dawn 为在线主题**全程在线装修（零草稿复制、零手动上传 ZIP）；员工只需配合确认经营资料、代表商品样板与首页视觉方案即可直达全站预审与《GMC 一键复制填写卡》交付。平时可说「查看进度」「继续」「暂停」「返回」。

| 输入 | 工作 |
| --- | --- |
| 1 | 开始建站（自动先做企业与域名审核，再完成经营资料、商品原创套图、多版本视觉设计、页面导航、GMC 预审与资料交付） |
| 2 | 继续未完成的店铺（查看 7 步进度地图从断点续做） |
| 3 | 检查或整改现有网站 |
| 4 | 生成或更新 GMC 注册资料 |
| 5 | GMC 拒审排查与申诉整改（发 GMC 拒审截图，自动排查并确认后修站复验，给出申诉说明与提交时间建议） |

*提示：如仅想提前排雷查某家公司与域名而不建站，直接发公司资料和域名说「资料审核」即可；遇 GMC 拒审/虚假陈述也可直接说「申诉」。*

首次有目标测试店时可先查看 [真实店铺验收准备](docs/FIRST-STORE.md)。

每家店在这个工程里有自己的进度目录。开始或继续时，建站助手会核对 Shopify 后台的完整 `myshopify.com` 域名并绑定当前聊天。后台域名对不上时会停下来提示两个域名。对话太长时，可以说「暂停」，然后在同一工程开新聊天，输入 `$sf-guide` 并选 2（继续未完成的店铺）。重新核对后从已记录的下一步继续。一个店同一时间使用一个工作聊天。

你通常只需确认三项：经营资料（A）、代表商品样板（C）、首页视觉方案（B）。请核对具体店铺、实际经营事实和效果后再确认。付款或身份验证由店铺负责人处理。网站通过全站自动预审后，Codex 会直接交付《GMC 一键复制填写卡》及配套资料包；注册配置完成后，请记得将 Shopify 店铺与 GMC 关联并同步产品。

Mac mini M4 新设备装机与员工完整操作流程见 [Mac mini M4 员工使用指南](docs/MAC-MINI-GUIDE.md)。

## 升级与排错

- 使用团队指定的版本包。下载新版本到新目录，由管理员把本机同名 `stores-private` 目录连同证据完整迁移。关闭旧工作区，打开新目录，再选「2」。切换前先备份私有目录，保留旧版用于回退。
- 菜单未出现时重新打开项目根目录，检查是否包含 `.agents/skills/sf-guide/SKILL.md`，或直接输入「读取当前项目里的建站助手，然后开始建站」。浏览器掉线时在 Codex 打开的授权浏览器重新登录并核对域名。
- Codex 会检查是否可实际打开浏览器、使用 ImageGen 和读写本地文件。辅助脚本原生支持 **Windows（Python 3.10+，无需 WSL / 无需重启）** 与 macOS / Linux，可执行 `python scripts/factory.py doctor`（macOS/Linux 用 `python3`）一键核查环境与版本号。主题代码工具由 Codex 操作。店铺不可达时先保留进度，可继续做与权限无关的草稿。
- 卸载时关闭 Codex 工作区并移走项目目录。需要留存业务记录时先在本机归档 `stores-private`。没有用户级安装步骤。
- 私有仓库的访问权限由管理员分配。首店准备与流程复审见 [质量复审](docs/QUALITY-AUDIT.md)。
