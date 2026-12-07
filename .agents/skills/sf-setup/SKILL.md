---
name: sf-setup
description: 建站助手内部的 Shopify 浏览器连接、Dawn 在线主题自动启用、经营资料确认及后台基础设置。员工通过 sf-guide 进入。
---

# 店铺连接、在线 Dawn 自动启用与基础设置

## 1. 一次登录常驻复用（主动弹窗、零抢鼠标、零反复验证码）

- **统一使用 `admin-ensure` 智能登录 + 单店常驻后台会话（彻底根治不弹登录与反复验证码）**：
  - 直接调用 **`python3 scripts/factory.py admin-ensure SHOP`**（底层 `scripts/admin-session.mjs`，目录 `stores-private/<SHOP>/.chrome-profile`，固定复用本机真实 Google Chrome，绝不碰员工办公主 Chrome，严禁 OS 级鼠标/键盘模拟）：
    1. 若该店独立档案已登录且有效，静默启动/复用本店铺无头常驻 Chrome 守护进程（`--headless=new` + 去 `--enable-automation` + 同一真实 UA），**不弹窗、零抢鼠标**；
    2. 若为首次未登录的新店，**直接弹出干净的本机独立 Chrome 窗口 1 次（省掉前置无头请求、不带触发 Chrome 安全警告或 Google 登录回跳的自动化启动参数，登录/OAuth 期间不提前附加 CDP 注入）**，提示员工在弹窗内登录；若已有会话遇 Shopify 验证挑战同样弹出该干净独立窗口完成一次验证；登录成功后自动等待 Shopify Polaris 后台完全加载并稳态落盘 Cookie（通过 CDP `Browser.close` 优雅退出防丢会话），随后切入单进程常驻后台复用，后续全程无需反复登录！
    3. **遇 Shopify 返回 HTTP 429 限流时立即停止自动重试**：保留本店铺独立档案并提示员工等待 2–5 分钟后继续，**严禁连续重试触发更长冷却，也不要据此误判员工账号或网络异常**；
    4. **所有后续后台自动化读写必须复用常驻会话（严禁直接冷启第二个 Chrome 撞 `SingletonLock` / `lockfile`！）**：通过 `python3 scripts/factory.py admin-cdp-url SHOP` 获取 `cdp_url`（`http://127.0.0.1:<port>`）调用 `chromium.connectOverCDP(cdp_url)`，或直接用 `python3 scripts/factory.py admin-exec SHOP <脚本.mjs>` / `admin-upload-files SHOP <后台网址> <文件...>` / `admin-capture SHOP <后台网址> <输出目录>` 在常驻会话内静默执行（自动发现 Playwright、防串店校验、429 停重试与验证自动弹窗恢复）。
  - **严禁向员工输出任何终端命令、PowerShell 指令或脚本命令！**
- 核对完整 `myshopify.com` 域名与主域名；新建站（菜单 1）初始化时必须使用 `init SHOP PRIMARY live --shop-use new_store`（免除新建未上线店铺的逐项全局影响文书打断），并调用 `bind`。
- 立即只读盘点（**「已设必核对、错则自动改、未设自动补齐」铁律**）：
  1. **店铺地址与发货地点（`Settings → General` + `Settings → Locations`）**：核对原店铺已填的 Store address、发货仓地址与对外客服邮箱——若残留国内注册地址、测试地址、P.O. Box 或空白未填，决策 A 确认后由工具**自动修正/补齐**为对外经营主体与真实发货仓信息；
  2. **目标销售市场、币种与目标语言（`Settings → Markets` + `Settings → Languages`）**：盘点已开通市场、子目录路径（`""` / `/fr-fr` / `/de-de`）与币种，**必须核对目标国市场已激活（Active）、默认币种匹配目标国、目标语言已添加并设为 Published / 默认语言**（若未配置或仍为未发布状态导致前台出英文，由工具直接补齐并发布）；
  3. **真实支付方式精确盘点（`Settings → Payments`，严禁漏写或虚构！）**：逐条读取店铺**实际已激活**的收款通道——精确区分：① **纯 PayPal**（仅 PayPal，未开信用卡）；② **PayPal + PayPal 信用卡/借记卡**（Visa / Mastercard / Amex / Discover 等）；③ **Shopify Payments**（含实际开启的卡组 + Shop Pay / Apple Pay / Google Pay / Klarna 等本地钱包）；④ 其他第三方网关——**按后台真实开通清单原样写入 `payment.enabled_methods` 与 `market.<市场>.payment_methods`**，确保后续 Footer 支付图标、Payment Policy 页面与结账页 100% 严格一致（不遗漏、不虚构）！
  4. **现有运费与物流规则（`Settings → Shipping and delivery`）**：逐条读取已有运费名称、金额、处理时间与运送时效——已配置则对照工具内置履约规则核对纠偏，**未配置则由工具按内置规则自动新建完整运费与时效方案**；
  5. **内置政策（`Settings → Policies`）、税务状态、域名连接状态、现有商品清单与当前主题列表**。
  - 盘点到的各市场子目录与独立域名由系统自动写入 `market.<市场>.market_path` 与 `market.<市场>.storefront_domain`（员工完全无需理解或手填 `/fr-fr` 等路径），后续页面生成、导航配置与全市场自动巡检会自动继承。

## 2. 新建站 Dawn 自动检测、安装并直接设为在线主题（零草稿、零手动 ZIP）

- **新建站（菜单 1）开局直接锁定在线 Dawn 主题**：
  - 调用 **`python3 scripts/factory.py theme-ensure-dawn SHOP --binding-id ID`**（底层 `scripts/theme-cli.mjs`，授权不匹配时尝试复用目标店的现有授权，仍需授权时仅在本店独立配置发起 Shopify 授权，**严禁向员工报错「没有权限」或让员工敲 PowerShell/终端命令！**）：
    1. 若当前在线主题（`role: main`）**已是 Dawn** → 记录该在线主题 ID，直接继续；
    2. 若主题库中已有未发布的 Dawn → 工具**自动将其直接发布为在线主题**并记录 ID；
    3. 若店铺尚未安装 Dawn（例如新店默认是 Horizon 或其他主题）→ 工具**自动安装官方 Dawn 并立即发布为在线主题**！
  - **铁律**：新建站后续第 4–6 步的所有装修、补丁推送、商品页与巡检，**全部直接在这一个在线 Dawn 主题上完成**——**绝不复制草稿主题、绝不要求员工手动上传 ZIP 压缩包、绝不要求员工复制预览链接、最后也无需再做多余的「草稿发布切换」步骤！**
- 菜单 3（检查/整改已上线老店）和菜单 4（已有上线站导出 GMC）**不强制要求 Dawn**，且老店改动仍先确认授权。

## 3. 经营资料一次性确认（决策点 A — 零留白对齐 GMC）

- 先展示已从后台和资料审核读到的字段，**只问缺失项**，不让员工重复填表。
- **以已核验发货地和目标市场生成履约方案**。以后台发货仓及员工资料为依据，注册国不作为仓库证明。，再调用 `propose-shipping ORIGIN MARKET CURRENCY` 一次性生成默认值：
  1. **当地主体发当地（美国主体→美国，或德/法/波/意/西/荷/英/加/澳本土主体→对应国家）**：发货地锁定该国**本土仓库**，承运商使用当地主流快递（美 FedEx/USPS、德 DHL/DPD、法 Colissimo/Chronopost、波 InPost/DPD 等），**处理时间统一 `1–2` 个工作日 + 运输时效统一 `4–7` 个工作日（总计 `5–9` 个工作日）**，无国际清关；
  2. **中国主体发美国或任意小语种/欧洲/海外国家（中国直发）**：发货地锁定 **中国（`CN`）**，物流统一使用 **云途国际物流（`YunExpress`）**，**处理时间统一 `1–2` 个工作日 + 运输时效统一 `7–14` 个工作日（总计 `8–16` 个工作日）**，如实披露中国直发、清关/VAT（DDP 含税或结账前透明展示）及跨境退货路径，**严禁伪装本地仓**！
- 让员工一键确认或微调以下全部信息（**确保最终 GMC 交付包绝不留「待确认」空白**）：
  1. **品牌显示名 & 对外经营主体**：目标公司法定名（中国主体须用与营业执照/GMC 一致的规范英文法定名）、注册法域与登记号、真实街道公开联系地址（**严禁 P.O. Box**）、**域名企业客服邮箱（严禁 `@gmail.com`/`@qq.com` 等免费邮箱）**、可接验证码的客服电话。
  2. **目标销售市场、语言、币种与实际支付方式**：同步写入 `payment.enabled_methods` 与 `market.<市场>.payment_methods`；欧盟/英/澳站须确认商品标价含 VAT/GST。
  3. **GMC 极简单一免费标准运费规则与既有后台运费冲突自动纠偏（默认全自动统一，严禁复杂化！）**：
     - **极简标准铁律**：每个目标市场**只创建并保留 1 条标准快递规则——`Standard Shipping`，运费统一设为 `0`（0 美元 / 0 欧元 / 0 目标市场币种）**，并匹配「主体国 × 目标市场」标准处理与运输时效（本土仓 `1–2 + 4–7` 工作日；中国直发 `1–2 + 7–14` 工作日）、截单时间与时区（`cutoff`）及承运商（本土快递或 `YunExpress`）。
     - **自动新建 / 覆盖清理**：若后台未设置运费，直接新建这一条 `0` 元 `Standard Shipping`；若后台已存在旧收费规则（如 `$8`）或多余/冲突费率，在决策 A 中简洁告知「将自动清理旧运费并统一为单一免费标准快递 `Standard Shipping（0 目标币种）`」，确认 A 后由 Codex 直接在后台**直接改价为 `$0` 或删除替换**（已有店铺的特殊规则按整改权限和已确认政策处理）。
     - **铁律**：绝不允许出现「口头建议员工改成免邮/匹配时效，却让后台继续留着 `$8` 或错误时效」的口径分裂！
  4. **GMC 完整退货与退款参数**：30 天退货窗口与起算日（`Delivery`，同时覆盖买家改变主意退货与破损/瑕疵退货）、退货方式（`By mail`）、**完整退货仓库地址**（若与公司/发货地址一致一键确认，不同则填独立退货仓地址）、退货运费承担（瑕疵商家付 vs 改变主意顾客付）、**退货标签方式（`label_source`）**、**补货费（`restocking_fee`，默认 `0 (No restocking fee)`）**、商品状态条件、**退款处理时间（`refund_timeline`，默认收货验货后 5–7 个工作日）**与原路退款方式。
- **并行提醒外部人工待办（绝不阻塞建站）**：如后台盘点发现尚未开通在线收款（PayPal / Shopify Payments）、未设置销售税或主域名尚未解析，在决策 A 卡片底部用 1–2 行注明「【同步待办，不影响我继续建站，上线前办好即可】」，让员工在 Codex 制图装修期间并行处理。
- 员工明确回复确认 A 后，调用 `update-facts` 与 `approve ... A ...`。用 `setup-plan` 对照已读回的地址、邮箱、电话和各市场实际命中的全部费率。A 展示已有字段及差异，空白时使用已提供的资料。后台注册主体、税务资料与对外联系地址分别记录。

## 4. 后台基础设置落地（含结账品牌化与站点偏好，消除裸奔默认项）

- 复用本店铺常驻无头 Chrome 会话，按已确认事实执行**「已设核对纠偏 + 未设自动补齐」**：
  1. **Store details、Address & Locations**：核对并修正/补齐 Store name、公开联系邮箱、**商业地址与发货地点（`Settings → General` & `Locations`，严禁残留错误的国内测试地址或 P.O. Box）**、**默认重量/尺寸单位与默认包裹尺寸**（美国站 `lb / in`，欧洲/加/澳站 `kg / cm`）；
  2. **Shipping and delivery（只建 1 条 0 元标准快递 `Standard Shipping` + 刷新读回，严禁只给口头建议！）**：
     - 进入 Shopify 后台 `Settings → Shipping and delivery`（含 `General shipping rates` 及关联商品的自定义运费方案），按决策 A 已确认结果**直接执行自动新建或覆盖清理**：
       - 每个目标市场**只保留 1 条标准快递 `Standard Shipping`，价格为 `0`（0 美元 / 0 目标市场币种）**，若原店铺未建运费区则自动新建，若原店铺已有收费规则（如 `$8`）或多余重复费率则直接改价为 `0` 并删除冲突旧规则；
       - 同步更新 Shopify 后台的**处理时间（`Processing time`）与运送时效/费率说明（`Transit time` / 预计送达工作日）**，确保与「主体国 × 目标市场」标准（本土仓 `1–2 + 4–7` 工作日；中国直发 `1–2 + 7–14` 工作日）100% 匹配；
       - 通过 `prepare` / `verify`（`kind: "shipping"`）保存修改前快照、执行保存后**刷新页面读回验证**，保存后重新从 Shopify 读取三项联系方式、各市场实际费率和处理/运输时效，再次运行 `setup-plan`。从所有关联运费配置收集生效费率，有条件限制时也要记录。第 6 步再从结账复核。
  3. **Online Store → Preferences（先配齐基础品牌 SEO，第 4 步出图后再补齐社交分享图 OG Image）**：配置品牌级**首页 SEO Title 与 Meta Description**，严禁留空或仅填默认店铺名；**严禁在第 2 步向员工索要 Logo 或 Favicon**（如员工未自带 Logo，明确由工具在第 4 步自动设计并同步写入页眉、Favicon、社交分享图与结账页）。
  4. **Settings → Checkout（第 2 步先锁定访客免注册结账红线；结账页 Logo 与强调色在第 4 步选定视觉方案 B 后由工具自动上传同步）**：**核查已允许访客直接结账（Guest Checkout，严禁开启“强制登录后才能结账”，否则易触发 GMC 拒审）**。
  5. **Settings → Customer privacy & Taxes**：
     - 欧盟/英国市场核查开启 Shopify 原生 **Cookie banner**；美国市场核对多州隐私选择入口；
     - 欧盟/英国/澳大利亚/新西兰市场核查后台 `Settings → Taxes and duties` 已开启**标价含税（Include sales tax in product price）**，与政策页 VAT/GST-included 声明 100% 一致；
  6. **Settings → Markets & Languages（强制核对并自动补齐发布）**：确保目标国市场处于 Active、币种正确、**目标语言已添加并发布（Published，避免 Dawn 原生加购/搜索/结账按钮残留英文）**；若未配置则直接由工具补齐。
- 仅只读检查支付开通状态和税务配置，绝不代操银行卡/KYC。
- **员工回复确认 A 后，严禁只回一句“收到，即将开始设置…”就结束回合！** 必须在同一回合内立刻落盘 `update-facts`、`approve ... A ...`，静默执行后台基础设置与运费纠偏（`prepare` + `verify` 读回），调用 `sync` 生成最新 `status-summary.md` 并标记 `setup` 完成，随即**在同一条连续执行流中直接进入第 3 步商品制作阶段（出代表商品样板 C）**；仅当遇登录失效需要弹窗登录时才暂停并按 `sf-guide` 三段结构汇报。
