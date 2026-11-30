---
name: sf-setup
description: 建站助手内部的 Shopify 浏览器连接、Dawn 主题检测、经营资料确认及后台基础设置。员工通过 sf-guide 进入。
---

# 店铺连接、Dawn 检测与基础设置

## 1. 连接店铺与 Dawn 主题自动检测

- 在该店独立浏览器会话打开已登录的 Shopify 后台，核对完整 `myshopify.com` 域名与主域名；新建站（菜单 1）初始化时使用 `init SHOP PRIMARY live --shop-use new_store`（免除新建未上线店铺的逐项全局影响文书打断），并调用 `bind`。
- 立即只读盘点：店铺名称、**Shopify Markets 已开通的全部市场、各市场绑定域名与子目录路径（如默认根路径 `""` 或 `/fr-fr`、`/de-de`）**、语言/币种、支付开通状态、税务状态、域名连接状态、发货地点、运费方案、内置政策、现有商品清单与**当前主题列表**。
  - 盘点到的各市场子目录与独立域名由系统自动写入 `market.<市场>.market_path` 与 `market.<市场>.storefront_domain`（员工完全无需理解或手填 `/fr-fr` 等路径），后续页面生成、导航配置与全市场自动巡检会自动继承。
- **新建站（菜单 1）必须检测是否已安装官方 Dawn 主题**：
  - 若在线主题或草稿主题中**已有 Dawn**：记录主题 ID，继续流程，不打扰员工；
  - 若**没有 Dawn**（例如新店默认是 Horizon 或其他主题）：优先由 Codex 通过授权后台（Online Store → Themes → 添加免费主题 Dawn）或 Shopify CLI 直接创建一个**未发布的 Dawn 草稿主题**（不影响当前在线主题）；
  - 仅在权限受限时，给员工一句极简指引：「检测到店铺当前未使用 Dawn 主题，请到 Shopify 后台「在线商店 → 主题 → 免费主题」点击添加 **Dawn**（无需发布，添加到草稿即可），完成后回复我「已添加」」。
- 菜单 3（检查现有站）和菜单 4（已有上线站导出 GMC）**不强制要求 Dawn**。

## 2. 经营资料一次性确认（决策点 A — 零留白对齐 GMC）

- 先展示已从后台和资料审核读到的字段，**只问缺失项**，不让员工重复填表。
- **按「对外经营主体资质 × 目标市场」自动锁定发货履约矩阵**，再调用 `propose-shipping ORIGIN MARKET CURRENCY` 一次性生成默认值：
  1. **当地主体发当地（美国主体→美国，或德/法/波/意/西/荷/英/加/澳本土主体→对应国家）**：发货地锁定该国**本土仓库**，承运商使用当地主流快递（美 FedEx/USPS、德 DHL/DPD、法 Colissimo/Chronopost、波 InPost/DPD 等），**处理时间统一 `1–2` 个工作日 + 运输时效统一 `4–7` 个工作日（总计 `5–9` 个工作日）**，无国际清关；
  2. **中国主体发美国或任意小语种/欧洲/海外国家（中国直发）**：发货地锁定 **中国（`CN`）**，物流统一使用 **云途国际物流（`YunExpress`）**，**处理时间统一 `1–2` 个工作日 + 运输时效统一 `7–14` 个工作日（总计 `8–16` 个工作日）**，如实披露中国直发、清关/VAT（DDP 含税或结账前透明展示）及跨境退货路径，**严禁伪装本地仓**！
- 让员工一键确认或微调以下全部信息（**确保最终 GMC 交付包绝不留「待确认」空白**）：
  1. **品牌显示名 & 对外经营主体**：目标公司法定名（中国主体须用与营业执照/GMC 一致的规范英文法定名）、注册法域与登记号、真实街道公开联系地址（**严禁 P.O. Box**）、**域名企业客服邮箱（严禁 `@gmail.com`/`@qq.com` 等免费邮箱）**、可接验证码的客服电话。
  2. **目标销售市场、语言、币种与实际支付方式**：同步写入 `payment.enabled_methods` 与 `market.<市场>.payment_methods`；欧盟/英/澳站须确认商品标价含 VAT/GST。
  3. **GMC 完整运输参数**：实际发货国与仓库、承运商（本土快递或 `YunExpress`）、每日截单时间与时区（`cutoff`）、处理时间 `1–2` 工作日 + 处理工作日（`business_days`）、运输时间（本土 `4–7` 工作日 / 中国直发 `7–14` 工作日）+ 承运工作日（`transit_business_days`）、标准运费与关税/VAT 说明。
  4. **GMC 完整退货与退款参数**：30 天退货窗口与起算日（`Delivery`，同时覆盖买家改变主意退货与破损/瑕疵退货）、退货方式（`By mail`）、**完整退货仓库地址**（若与公司/发货地址一致一键确认，不同则填独立退货仓地址）、退货运费承担（瑕疵商家付 vs 改变主意顾客付）、**退货标签方式（`label_source`）**、**补货费（`restocking_fee`，默认 `0 (No restocking fee)`）**、商品状态条件、**退款处理时间（`refund_timeline`，默认收货验货后 5–7 个工作日）**与原路退款方式。
- **并行提醒外部人工待办（避免卡在第 7 步）**：如后台盘点发现尚未开通在线收款（PayPal / Shopify Payments）、未设置销售税或主域名尚未解析，在决策 A 卡片底部用 1–2 行注明「【同步待办，不影响我继续建草稿，上线前办好即可】」，让员工在 Codex 制图装修期间并行处理。
- 员工明确回复确认 A 后，调用 `update-facts`（将 `market.<M>.returns.label_source`、`market.<M>.returns.restocking_fee`、`market.<M>.returns.refund_timeline` 与 `market.<M>.shipping.transit_business_days` 全部同步落库，确保退货政策正文与第 7 步 GMC 资料零缺项、零二次返工）与 `approve ... A ...`。

## 3. 后台基础设置落地（含结账品牌化与站点偏好，消除裸奔默认项）

- 按已确认事实写入 Shopify 后台基础对外设置：
  1. **Store details & Standards**：Store name、公开联系邮箱、发货地点展示、**默认重量/尺寸单位与默认包裹尺寸**（美国站 `lb / in`，欧洲/加/澳站 `kg / cm`）；
  2. **Shipping and delivery**：目标市场运费配置与处理/运输时效；
  3. **Online Store → Preferences**：配置品牌级**首页 SEO Title、Meta Description 与社交分享预览图（Social sharing image）**，严禁留空或仅填默认店铺名；
  4. **Settings → Checkout → Customize（结账页品牌视觉与免注册结账红线，由 Codex 自动完成）**：上传当前品牌 Logo、同步品牌主强调色按钮与纯白洁净背景；**核查已允许访客直接结账（Guest Checkout，严禁开启“强制登录后才能结账”，否则易触发 GMC 拒审）**；
  5. **Settings → Customer privacy & Taxes（仅针对 GMC 相关的地区合规与含税定价）**：
     - 欧盟/英国市场核查开启 Shopify 原生 **Cookie banner**；美国市场核对多州隐私选择入口；
     - 欧盟/英国/澳大利亚/新西兰市场核查后台 `Settings → Taxes and duties` 已开启**标价含税（Include sales tax in product price）**，与政策页 VAT/GST-included 声明 100% 一致；
  6. **Settings → Markets & Languages**：核对多语种/小语种市场的语言翻译发布状态（Published，确保 Dawn 原生按钮如加购/搜索/404 自动切换为当地语而非英文）与默认币种设置。
  *(注：非 GMC 强制项如 SPF/DKIM 发件人邮箱域名认证不列为必填步骤，避免给员工增加额外操作负担。)*
- 仅只读检查支付开通状态和税务配置，绝不代操银行卡/KYC。
- **提前预检浏览器本地文件上传权限（防第 3 步中途卡顿）**：若使用 Chrome 扩展接管浏览器且后续需要上传 ImageGen 商品图/Logo，首次绑定店铺时顺便确认该 Chrome 资料已开启扩展的「允许访问文件网址（Allow access to file URLs）」；若未开启，在决策 A 卡片底部顺带附一句极简开启指引，避免做到第 3 步上传商品图时被迫打断。
- 盘点完后台商品、页面与主题后，调用 `sync` 生成最新 `status-summary.md`，随即自动进入商品制作阶段（若本轮停在确认 A，必须按 `sf-guide` 输出 7 步进度地图与明确编号选项）。
