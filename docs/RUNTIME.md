# Codex 操作接口

在项目根目录运行 `python3 scripts/factory.py <命令>`（Windows 原生运行用 `python scripts/factory.py <命令>` 或 `py -3 scripts/factory.py <命令>`，无需 WSL）。员工只用中文聊天。

- `doctor` / `capabilities` 探测本地原生环境（版本号、Python 跨平台锁、Node、Playwright 与本机 Chrome/Edge 复用、Shopify CLI、全部 10 个 Skill 完整性）。浏览器必须真实打开目标页面、确认账号与域名。ImageGen 在实际出图后才记可用。文件和登录上下文只针对当前店铺。
- `init SHOP PRIMARY live --shop-use new_store` 创建或打开新建店铺私有目录（推荐用于菜单 1 新建站，确认 A/B/C/D 后免除逐项全局影响文书打断）。对已公开发布的在营老店（菜单 3 整改）使用 `--shop-use existing`；授权测试店使用 `--shop-use trial`。演练限定 `test-*.myshopify.com` 与 `.example`。
- `menu`、`list`、`progress SHOP`、`reset SHOP`。真实店铺先到授权后台核对完整 `myshopify.com` 域名和主域名。在该店目录保存实际观察对象 `{"shop_domain":"实际后台域名","checked_at":"含时区的实际读取时间","evidence":"evidence/本次核对记录.md"}`，调用 `bind SHOP admin-observation.json`。本次返回的 `id` 仅用于本聊天；新绑定使同店旧 ID 失效。
- 使用 `route SHOP --menu 1 --binding-id ID`（新建站）或新聊天用 `route SHOP --menu 2 --command 继续 --binding-id ID`（续做任务）；`--menu 3` 检查整改现有站；`--menu 4` 生成或更新 GMC 资料；`--menu 5`（或 `--menu 申诉`）进入 GMC 拒审排查与申诉整改。每次开始、继续或进入已有站复查/交接/申诉，先做新的后台核对和绑定。恢复时读取该店事实和阶段，按返回的 `pending_actions` 逐个读回 Shopify 后台，然后接续 `next_action`。暂停前通过 `phase` 保存本阶段、已有证据、待复验动作和下一步，再用 `route SHOP --command 暂停 --binding-id ID`。仅查看进度或纯公开信息核验可保持只读。
- `facts SHOP` 读版本和待同步位置。把新事实记录写入店铺私有目录，调用 `update-facts SHOP changes.json VERSION`。每项记录含 `value,source,status,evidence_ref,confidence,confirmed_by,verified_at`。来源、审核时间与字段类型见 [事实类型](../shared/facts.py)。未确认项不进入页面。仅修改已有核心事实时才失效旧版 A 审批；首次补充空细项（如承运商/截单时间）不推翻已通过的 A 审批。
- `approve SHOP A ACTOR evidence/confirmation-A.md VERSION TARGET` 记录员工实际确认。门 B/C/D 各使用被确认的主题/蓝图、样品集、待发布主题 ID。保留员工实际确认对象、范围和版本。真实 D 绑定已通过的同主题预审及其版本。菜单 4 已上线站可用 `--purpose existing_public` 只读交接，确认后重新生成当前公开 QA。
- `phase SHOP PHASE STATUS ACTOR evidence/phase-input.json` 记录阶段。参数文件接受 `evidence`、`actions`、`issues`（数组）及 `next_action`（文本）。真实店铺附本聊天的 `binding_id`，菜单 1 纯公开核验除外。完成必须有本地实际证据。
- `route` 和 `phase` 返回 `handoff`，包括 `next_phase,title,owner,instruction`。用于向员工报告当前阶段及下一动作。待回读写入优先，逐步确认时等员工回复「继续」。
- `prepare SHOP change.json` 核查 `kind,target,before,desired,location,backup`，保存可复验任务。每次修改前从最新 UI 读取 before，将恢复所需内容存本地，准备完成后在已核对店铺的浏览器执行。若脚本返回 verified 就跳过写入。已有待核操作先刷新，若已达到 desired，按现有 ID 验证。发生人工编辑时停写该对象、重新合并。用 `verify SHOP readback.json` 提交 `identifier,after,evidence,observed_at`。after 以刷新读到的值重建。日志只储必要路径和值摘要。真实运行中，`theme_draft` 的 `before.role` 需为 `unpublished`、`development` 或新草稿 `new_unpublished`，`desired.role` 只能为前两种。已有线上店的全局写入附 `live_impact_evidence` 记录真实授权；已授权测试店按测试范围。备份中间状态显示已保存可用 `reconcile:true` 做仅复验；回读仍是原值可用 `abandon:true` 核销失败尝试。针对发布的 before 自现场回读 `theme_snapshot`，必须和预审中的同一修改时间戳或配置指纹相等。
- 真实店铺的常规 `prepare` 和 `verify` 传入当前聊天的 `binding_id`（60 分钟会话有效），操作前确认当前浏览器标签属于目标店铺即可，无需每次写入重复跳转域名页写新文件。高风险操作（如 `publish`）须附 5 分钟内新采集的 `admin_check` 且不可复用旧证据。发现当前后台与任务域名不符时，立即停止并提示两个完整域名，自动暂停当前任务。
- `setup-plan SHOP snapshot.json` 对照 Shopify 地址、电话、邮箱与各市场费率。真实店铺提交已绑定的后台观察，修改前和保存后均读表，记录全部实际生效的规则。新店第 2 步以正确读回结果为完成依据。
- `brand-proposals SHOP input.json` 落盘两套 Logo 和 Favicon，`brand-choice SHOP input.json` 保存员工确认及后续 Shopify Files 读回。先选品牌标识，再用同一套标识发布 2–3 套网站预览。用 `design-choice SHOP input.json` 保存员工选定的网站风格 B。Dawn 验证风格与上传素材一致。
- `sync SHOP snapshot.json` 同步当前 Shopify 后台主题（含是否已安装 Dawn）、商品、独立页面与导航清单，并生成 `status-summary.md` 便于长任务无缝续接。
- `category-profile CATEGORY` 输出 8 大跨境核心品类（`home`/`apparel`/`electronics`/`beauty`/`kitchen`/`pet`/`outdoor`/`jewelry` 及常见别名）的画幅比例、对标美学、首页模块组合、拍摄镜头指南与 `factory_details` 规格元字段。
- `product-attrs CATEGORY [--title TEXT] [--brand NAME] [--market US] [--sequence 1] [--variant LABEL]` 按品类行业调研基准自动补全员工未填的商品结构化属性：规范唯一 SKU、非零合理重量与打包尺寸（美国站 `lb/in`，其他市场 `kg/cm`）、统一品牌 Vendor、目标语言 Type/Tags、Shopify Taxonomy 类目与推荐 Metafields。
- `design-proposals SHOP proposals.json` 在确认品牌标识后保存 2–3 套有明显差异的风格预览。每套沿用已选 Logo 和 Favicon，列出配色、字体、首页模块与素材计划。
- `pages-draft SHOP COUNTRY [--category CATEGORY] [--voice editorial|minimal|warm|technical] [--brand-story TEXT] [--market-path PATH] [--assortment TEXT]` 根据当前 `store-facts.json`、目标国家法规（US/UK/CA/AU/DE/FR/PL/ES/IT/NL/EU，原生支持 EN/FR/DE/PL/ES/IT/NL 七语种，未覆盖语种显式拦停防英文回退）、发货模式、产品品类与单店专属品牌语调/品牌故事一键生成全套品牌级 GMC 政策与独立页面（含 About Us 概览卡、无理由退货与瑕疵退货双覆盖、每页底部 `.sf-entity-box` 经营主体披露卡与折叠 FAQ）及顶部/页脚导航蓝图（默认博客路径 `/blogs/blog`），并落盘 `pages/COUNTRY.json`。
- `blog-check SHOP <articles.json> [--allow-single]` 博客成稿发布前代码级硬校验：强制验证 `blog_handle == "blog"`（拦截 `news` / `journal`）、3–5 篇独立选题、西语系每篇 ≥ 1,000 词（推荐 1,000–2,000 词，中文 ≥ 1,500 字）、≥ 4 个 `<h2>` 结构、实操清单与对比表/步骤、本店商品内链、多语种 AI 八股套话零残留、零中文/占位符/后台主体/竞品品牌泄露与跨篇去重，并将结果落盘 `pages/blog-check.json`。
- `audit-plan SHOP` / `audit SHOP [--preview-theme-id ID] [--password 密码] [--forbidden 敏感词1,敏感词2] [--market COUNTRY] [--use-myshopify]` 系统自动读取 `store-facts.json` 与 `pages/*.json` 中的全部已开通市场（含独立域名与 `market.<M>.market_path` 如 `/fr-fr`）、对外法定主体名与收款方式，自动对每个市场执行 `browser.mjs audit` 并输出统一中文多市场总报告 `evidence/audit/AUDIT-SUMMARY.md` 与 `audit-summary.json`；若页面 `hreflang` 暴露了未纳入巡检的其他在线市场或发生跳回默认市场，自动标「未验证」并记 P1。
- `node scripts/browser.mjs audit URL PRIVATE-DIR [--password 密码] [--forbidden 敏感词1,敏感词2] [--entity 对外法定主体名] [--expect-cards]` 底层单市场巡检引擎（通常由 `factory.py audit SHOP` 自动调用），自动解锁密码保护页并按输入 URL 的市场前缀（如 `/fr-fr`、`/de-de`）巡检目标市场 1440px/390px 首页、商品页、分类页、About Us 与政策页截图，自动发现本地化导航/分类链接与 `hreflang` 备用市场，校验实际打开网址与市场一致性（跳回默认市场自动标「未验证」并报 P1），同时核查死链、横向溢出、破图、中文/变体中文残留、后台主体防泄露、Schema.org `Product`/`Offer` JSON-LD（价格>0/币种/库存）、禁止免费个人邮箱与 P.O. Box 地址、About Us 与政策页充实度及经营主体地址邮箱电话、政策页纯白阅读底色（防粉色/高饱和底）、页脚支付卡图标、去 `Powered by Shopify`、CSS 字体变量生效、Lookbook 排版、联系表单与全部导航/政策页，自动输出 `storefront-audit.json` 与 `storefront-audit.md` 辅助 QA。
- `qa SHOP observation.json` 输出 `qa-draft.json` 或 `qa-public.json`。`gmc SHOP` 导出 `delivery/vN/`。缺失证据或过期版本退回补查。
- `appeal-init SHOP intake.json` / `appeal-diagnose SHOP CASE_ID [--input signals.json]` / `appeal-export SHOP CASE_ID export-input.json` 面向菜单 5（GMC 拒审排查与申诉整改）：自动归类 6 大 GMC 拒审类型并建立工单 `appeals/appeal-NNN/`，交叉读取最新 `audit-summary.json`、`store-facts.json`、`research-report.json` 及隐蔽暗坑信号输出中文《GMC 拒审根因诊断与整改方案》，站内自动整改并重跑公开巡检清零 P0/P1 后导出《整改报告》《复审前核对清单（含 1–2 个工作日提交建议）》与《中英对照申诉说明》；未清零前硬拦停，防止浪费冷却期。
- `catalog-status SHOP` 逐件返回商品 ID、SKU、图文待审、待原生写入复验或已完成状态。优先继续可执行商品。新品多变体目录按变体 ID 读取 `variant_options`，尺寸、重量或包裹尺寸从真实规格录入。新店第 3 步以 `catalog-check SHOP` 验证全量完成。
- `media-plan SHOP` / `media-gallery SHOP` 按「全商品共享 1 套 4–6 张场景/细节图 + 每组颜色或视觉款式各 1 张同影棚主图（同色尺码共用；单款或纯尺码变体做完整 5–7 张）」计算商品配额，并生成本地一页式可视化审图总览 `goods/media-gallery.html`（避免聊天窗口刷屏贴几十张大图）。
- `admin-ensure SHOP [--timeout 300]` / `admin-status SHOP` / `admin-login SHOP` / `admin-daemon-start SHOP` / `admin-daemon-stop SHOP` / `admin-cdp-url SHOP` / `admin-exec SHOP SCRIPT.mjs` / `admin-upload-files SHOP ADMIN_URL FILE...` / `admin-capture SHOP ADMIN_URL OUT_DIR` 与 `scripts/admin-session.mjs`：管理每店独立隔离档案 `stores-private/<SHOP>/.chrome-profile`，固定复用本机真实 Google Chrome（macOS/Linux 统一 `--password-store=basic --use-mock-keychain`，Windows 统一 DPAPI，杜绝 Keychain 解密错位与 `HeadlessChrome` 指纹触发反复验证码）。优先调用 `admin-ensure`：首次未登录直接启动干净本机 Chrome 独立档案（省掉前置无头访问，不带触发 Chrome 安全警告或 Google OAuth 回跳的自动化启动参数，登录过程中仅只读轮询页签不提前附加 CDP）；已有稳态会话静默复用并维持单进程常驻无头守护进程（内置 macOS 防 App Nap 节流参数、空标签清理与睡眠后僵尸进程自愈）；遇到 Shopify HTTP 429 限流立即停止自动重试并保留档案；退出登录窗时通过 CDP `Browser.close` 优雅落盘 Cookie；仅回收已确认建站完成（第 7 步 `gmc` 已完结）或超 12 小时闲置的旧店守护进程，绝不打断并行在建的其他店铺。
- `theme-ensure-dawn SHOP --binding-id ID [--dawn-dir DIR]` / `theme-list SHOP` / `theme-pull-live SHOP OUT_DIR` / `theme-push-live SHOP DIR --binding-id ID [--theme ID]` 与 `scripts/theme-cli.mjs`：新建站（`new_store`）直接检测并自动安装/启用 Dawn 为在线主题（官方 Dawn 模板在本地 `stores-private/.dawn-cache` 缓存 7 天，多店极速本地复制免除 GitHub 卡顿），全程直接在线拉取、智能合成增量补丁目录并做 JSON 精准 Theme Check 校验后以 `--only` / `--allow-live --nodelete` 推送；切换新店若遇 Shopify CLI 权限/账户不匹配，使用本店独立的 CLI 配置并将设备码 OAuth 链接直开在本店铺专属 `.chrome-profile` 独立 Chrome 窗口中完成确认（绝不混入员工日常 Chrome 或其他店铺账号），保留其他店铺会话，绝不向员工展示任何终端/PowerShell 命令或要求手动上传 ZIP。
- `approve SHOP D ACTOR evidence/live-ready.md VERSION THEME_ID --purpose live_ready`：新建站完成 A、C、标识选择与网站风格 B 后可按在线 Dawn 流程进入公开复查并交付 GMC 资料。
- `verify-variants URL OUT_DIR --variant-ids ID1,ID2 [--password 密码]`：按完整后台 ID 逐个检查前台实际选中的变体。核验图片、价格、可购状态与中文残留，输出 `variant-verification.json` 和 `variant-verification.md`。另在实测浏览器检查变体控件切换，避免漏掉多选项联动问题。
- 模拟演练由开发者运行。生产工作不能写入 `templates/`、`tests/`、`docs/` 或发布目录。

## 浏览器观察数据

`shop_domain,facts_version,mode,scope,started_at,completed_at` 加 `observations,checks,pages,offers,catalog`。所有证据项含 `shop_domain,facts_version,status,checked_at,evidence,location,area,raw`。后台位置用「Shopify 后台 / …」。未开过页面写 `not_checked`。状态为 `checked` 时原文和店铺内证据文件必填。真实公开证据另明确 `unauthenticated_public:true`。

真实店铺的 `qa` 使用对应范围的全市场浏览器巡检，可由当前指针自动关联，或用 `browser_audit` 指定本次报告。预审同时核对实际政策正文和结构化现场证据，有阻断时返回 `repair_queue`。正式填写卡导出前重新读取目标市场的政策页面，沿用相同店铺与渠道。若经营事实确认了买家到账时限，使用 `market.<国家>.returns.refund_receipt_timeline` 记录公开原文。

- `observations` 对每个已确认字段与位置记录 `field,surface,value`。用 [事实索引](../shared/facts.py) 的字段和位置生成检查清单。先逐市场浏览，用选项、实际数值、原文和上下文提取语义值（比如退回运费由谁承担、是否从到货起算）。自由文本翻译为对应的事实表达后再比较；保留原文，遇矛盾保留相异值。工作日时效保留处理与运输各自区间，金额以 `{"amount":"0","currency":"EUR"}`。
- `checks` 用 `check,market,passed` 记录 [必查功能](../shared/qa.py)。`pages` 用 `page,market,url,http_status,reachable_from_navigation`，附实际可见正文。按动态规则添加 `required_pages_by_market`。隐私、条款、必要披露与地址用途分开核对。
- `catalog` 按市场提供 Shopify 在售变体清单 `variants,total` 与证据；`offers` 用 `market,variant_id,surface,price,availability` 记录当前市场的后台、商品、系列、购物车及结账。GMC 注册和 Feed 同步由员工在交接之后执行。缺货变体保留无法加入购物车的真实证据（按脚本约定使用 `not_purchasable:true`）。
- `manual_issues` 添加额外发现（`key,severity,reason,desired` 及证据字段）。`repairs` 按上次 issue ID 映射实际修复动作数组。刷新后的同一检查通过且有修复记录，才标为已修复。不要将需要复核的高严重度问题遗漏。

跨市场检查中的 `observations` 还需记 `market`。后台和通知预览用 `null`，网站用实际市场代码。草稿和公开采集需 `theme_id` 绑定当前主题，最终确认也使用同一 ID。

真实采集需同时附当前 `theme_snapshot`、`content_generation`、`enabled_markets`；已确认经营事实包含 `payment.live_enabled` 与各市场 `market.COUNTRY.payment_methods`。单独域名的市场补 `market.COUNTRY.storefront_domain`，以 Markets 中的读回为证。工作区运行态里的 `content_generation` 随已复验写入更新，发生变更须重开预览。发布时读 Shopify 草稿实际修改标识，而后在未登录会话重新采公开证据，不保存预览或结账的有效参数。购物车和结账操作限无交易测试。

产品素材见 [图片区验收](MEDIA.md)，商品模板见 [商品页](PRODUCT-THEME.md)，政策页用 [结构化草案规范](POLICIES.md)。脚本检查文件、关联和状态，Codex 负责打开实页、说明原文、对照素材并完成合法授权的 Shopify 操作。

网站 QA 的 search 项记录 query、result_variant_id、opened_product、empty_state_checked；collection 项记录 collection_handle、result_variant_id、opened_product。变体来自同一市场 catalog 的实际商品，布尔值取真实交互结果。

真实采集每个市场需要以下检查，保留原文、截图及可追溯位置。

| `check` | 额外字段 |
| --- | --- |
| `homepage` | `viewports: [1440,390]`、`hero_text`、`shopping_label`、`shopping_url`、`destination_status`、`product_opened`、`result_variant_id`、`buying_guide_text`。目的地 HTTP 状态取实际导航后的结果。 |
| `footer` | `viewports: [1440,390]`、`email_link_ok`、`phone_link_ok`、`opened_links`。逐个从页脚打开并采集 `about,contact,shipping,returns,privacy,terms`，对应正文继续记录在 `pages`，公开联系值另记录在 `observations`。 |
| `checkout` | `payment_step_reached`、`blocking_errors`。只有实际到达付款前且没有阻断错误时填 `true` 和空数组。 |

真实 `listing-review` 的 `benchmark` 支持**品类级轻量对标**（`key_selling_points` 至少 3 条 + `application`）或可选提供具体 Amazon 商品页 `sources`。只有具备前 1000 品牌榜单依据时填 `verified` 和 `rank_evidence`，其余填 `unverified`。详情 HTML 至少用三个不同的 `<h2>`/`<h3>` 小标题区分具体购买决策内容。

真实 B 蓝图设置 `storefront: true`，每个 `home` 区块加 `scope_evidence`，首屏使用实际商品图或 ImageGen 定制图（默认具备合法使用权，无需填写 `image_rights_ref` 或 `logo_rights`）。新建站（`new_store`）B 确认前须先产出 `design/proposals.json`（2–3 套视觉方案）。构建需实际 Dawn 的 `sections/footer-group.json`。已上线站点仍可按菜单 4 做实际公开复验。

复验旧商品时如现场已等于当前已审方案，可按本事实版本准备动作，直接刷新取新证据并 verify，无需重复点击保存。旧版待回读动作先按原编号复验或核销。

新建店在 pages[].raw 保存实际可见正文，QA 会与当前市场政策草案逐段比对。D 确认绑定各市场政策的内容和证据指纹；已有线上店只读交接直接检查当前页面。
