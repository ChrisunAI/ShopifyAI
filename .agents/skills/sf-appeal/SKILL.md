---
name: sf-appeal
description: 建站助手内部的 GMC 拒审/虚假陈述排查、站内自动整改、公开复验清零与申诉说明交付。员工通过 sf-guide 选菜单 5 或直接说「申诉 / GMC 申诉 / 虚假陈述」进入。
---

# GMC 拒审排查与自动申诉整改（网站优先、员工零负担）

当店铺在 Google Merchant Center 触发账号暂停或商品拒审（如「虚假陈述 Misrepresentation」「网站需要改进」「运费/退货政策不符」「价格/库存不匹配」「图片违规」「商品数据缺失」）时，按以下 **5 步闭环** 执行。核心原则：**工具尽量深挖并自动修完所有网站问题，绝不轻易给员工新增准备资料的负担；只有在 GMC 后台/主体资质确实绕不开时，才给极简 2–3 条核对提醒。**

## 1. 极简收件与工单建档（新窗口 / 原窗口通用）

- **原会话已绑定店铺**：直接复用当前店铺绑定，无需重复询问店铺网址，只需请员工发来 **GMC 违规/拒审截图（或邮件文字）**，顺带确认是第几次申诉。
- **新会话或从未用本工具建站的外部老店**：请员工发来 **店铺网址 + GMC 违规截图**；连接授权浏览器核对完整 `myshopify.com` 域名并 `bind`（若无私有档案则先 `init SHOP PRIMARY live --shop-use existing`）。
- 收到截图/文字后，提取拒审提示并调用：
  `python3 scripts/factory.py appeal-init SHOP <intake.json>`
  自动归类至 6 大 GMC 违规类型（支持复合违规），建立工单 `stores-private/<SHOP>/appeals/appeal-NNN/`。

## 2. 按违规类型定向全站深度排雷

- 立即执行全市场公开站自动化巡检（绝不跳过）：
  `python3 scripts/factory.py audit SHOP`
- 同时在授权浏览器中补测以下 **GMC 隐蔽暗坑**（写入 `extra_signals` 供诊断引擎汇总）：
  1. **7 处主体/联系信息逐字一致**：Footer、Contact、About Us、Privacy、Terms、Shipping、Returns 的法定主体名、真实街道地址、官网域名邮箱、客服电话是否逐字一致（零免费邮箱、零 P.O. Box、零后台注册主体泄露）；
  2. **真实商业存在感与转化陷阱**：是否残留空社媒链接（`#` 或指向 `facebook.com/shopify` 等占位页）、倒计时/假购买弹窗等虚假紧迫感组件、全店 ≥ 70% 商品长期挂夸张划线原价（`compare_at_price`）、空博客或浓重 AI 套话；
  3. **结账与支付全链路**：是否开启免注册访客结账（Guest Checkout）、结账页实测运费/免邮门槛是否与 Shipping Policy 一致、页脚支付图标是否与结账页实际收款方式一致、原生 `/policies/*` 与独立政策页是否同步非空；
  4. **Feed 底层结构化数据与抓取**：商品页 Schema.org `Product`/`Offer` JSON-LD 售价（拦 `$0.00`）/币种/库存/`brand`/`sku` 是否一致、多市场是否存在按 IP 强制跳转干扰 Googlebot 抓取、`robots` 无 `noindex`、`canonical` 指向主域名。
- 运行诊断引擎生成一页式中文方案：
  `python3 scripts/factory.py appeal-diagnose SHOP <CASE_ID> [--input <signals.json>]`

## 3. 三段式汇报 → 员工一键确认授权

向员工展示极简中文摘要（零技术术语）：
1. **【问题定位】**：用大白话列出最可能触发本次拒审的网站问题（按 P0/P1 排好序）；
2. **【需要你确认】**：列出工具即将自动修改的站内清单，请员工回复 **「确认修改」**（1 次确认即可）；
3. **【确认后下一步】**：说明回复后工具将全程静默自动改站、刷新回读并重新复验，改完直接通知员工。

*安全铁律：未经员工明确回复确认，严禁直接修改已上线店铺内容。*

## 4. 站内自动整改 + 强制公开复验清零

- 员工回复确认后，按问题归属调度现有专业能力批量完成站内修复（所有写入严格遵守 `actions.prepare` 备份 → 写入 → 刷新回读 `actions.verify`）：
  - 政策页 / About / Contact / 原生 `/policies/*` 同步 / 博文重写 → 按 [页面与导航](../sf-pages/SKILL.md) 执行；
  - 商品纯净图替换 / 划线价清理 / 禁用词清洗 / SKU 与 Brand 补齐 → 按 [商品制作](../sf-goods/SKILL.md) 执行；
  - 页脚 4 列与支付图标 / 去 `Powered by Shopify` / 社媒空链接清理 / 虚假紧迫感移除 / Logo 与 Favicon → 按 [网站装修](../sf-design/SKILL.md) 执行；
  - Guest Checkout / Primary Domain / Shipping Zone / 取消 IP 强跳 → 按 [店铺设置](../sf-setup/SKILL.md) 执行。
- 全部改完后，**强制重新跑一遍未登录公开站全市场巡检**：`python3 scripts/factory.py audit SHOP`。
- 只要站内仍有 `P0/P1` 阻断项未清零，继续自动修复直至清零；**严禁带着未清零的站内漏洞放行员工去点 GMC 复审**。

## 5. 交付整改报告、极简提醒与提交时间建议

- 复验清零后，调用：
  `python3 scripts/factory.py appeal-export SHOP <CASE_ID> <export-input.json>`
  自动导出三份文件至 `stores-private/<SHOP>/appeals/<CASE_ID>/`：
  1. **`GMC_拒审诊断与整改报告.md`**：本次定位与已验证的修改前后对照；
  2. **`GMC_复审前核对清单.md`**：仅列站外绕不开的极简 2–3 项 GMC 后台核对点（不给员工派多余资料任务）；
  3. **`GMC_申诉说明_中英对照.md`**：基于本次真实修改记录与真实官网链接撰写的英文申诉信（含中文对照），若 GMC 提供申诉表单/邮件可直接复制提交。
- 在聊天中清晰通知员工：
  - 网站所有问题已修复并复验通过；
  - 若有极简 GMC 后台对齐项（如 Business info / 运费退货字段 / 电话验证），简洁列出；
  - **明确建议提交时间**：等待 **1–2 个工作日（24–48 小时）**（让 Google 爬虫重新抓取最新页面并完成 Google Shopping Feed 同步；若为第 2 次及以上申诉则确认冷却期结束并静置 48 小时以上），再去 GMC 点击「申请复审 / Request review」。
