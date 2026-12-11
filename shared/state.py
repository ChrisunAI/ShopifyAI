from datetime import timedelta
from hashlib import sha256
from secrets import token_hex
from unicodedata import normalize

from .storage import SHOP_DOMAIN, domain, instant, now

PHASES = (
    ("connect", "读取店铺"), ("check", "企业与域名核验"), ("facts", "确认经营资料"),
    ("setup", "店铺设置"), ("sample", "商品原创套图与文案样板"), ("design", "网站视觉方案与装修"),
    ("build", "全量商品、必备页面与导航"), ("qa", "GMC 全站预审与修复"),
    ("publish", "授权发布"), ("public", "公开后复查"), ("gmc", "生成 GMC 资料"),
    ("appeal", "GMC 拒审排查与申诉整改"),
)
GATES = {"facts": "A", "design": "B", "sample": "C", "publish": "D"}
STATUS = {"not_started", "running", "needs_input", "needs_approval", "done_verified",
          "done_with_warning", "blocked", "failed"}
DONE = {"done_verified", "done_with_warning"}
MENUS = {
    "1": [key for key, _ in PHASES if key != "appeal"], "2": ["check"], "3": [],
    "4": ["connect", "qa"], "5": ["connect", "public", "gmc"],
    "6": ["connect", "appeal"],
}


def current(data, key, revision):
    if revision is None or revision > data["version"]:
        return False
    if revision == data["version"] or key == "connect":
        return True
    changes = data.get("last_changed", {})
    if not changes:
        return False
    since = {field for field, version in changes.items() if version > revision}
    if not since:
        return False
    if key == "check":
        # Only legal identity or brand display name changes require re-running Step 1 entity check;
        # saving brand.logo_asset, support_email, phone, etc. must NEVER invalidate Step 1!
        identity_fields = {
            "company.legal_name", "company.registration_id",
            "company.registration_country", "company.jurisdiction",
            "brand.display_name",
        }
        return not any(field in identity_fields for field in since)
    if key == "facts":
        modified = data.get("modified_fields")
        if modified is not None:
            modified_since = {field for field, version in modified.items() if version > revision}
            return not any(not field.startswith(("brand.", "payment.live_enabled")) for field in modified_since)
        return not any(not field.startswith(("brand.", "payment.live_enabled")) for field in since)
    if key == "setup":
        # Only admin-setup fields (store details, shipping, market language/currency) affect Step 2 setup;
        # saving brand.logo_asset, payment.*, or returns.* must NEVER roll progress back to Step 2!
        setup_common = {
            "brand.display_name", "company.support_email", "company.phone",
            "company.public_contact_address", "shop.currency", "shop.language",
        }
        return not any(
            field in setup_common
            or field.endswith((".language", ".currency"))
            or ".shipping." in field
            for field in since
        )
    if key in {"design", "sample"}:
        footer_fields = {"company.support_email", "company.phone", "company.public_contact_address", "company.legal_name"}
        return not any(field == "brand.display_name" or field.endswith(".language")
                       or key == "design" and field in footer_fields for field in since)
    if key == "build":
        # Step 5 policies/pages only depend on public policy/business facts;
        # saving brand.logo_asset, payment.live_enabled, or fixing a product in Step 3 must NEVER invalidate Step 5!
        policy_common = {
            "brand.display_name", "company.legal_name", "company.jurisdiction",
            "company.registration_country", "company.registration_id",
            "company.registered_address", "company.public_contact_address",
            "company.phone", "company.support_email", "payment.enabled_methods",
        }
        return not any(
            field in policy_common
            or (field.startswith("market.") and not field.endswith((".warehouse_ref", ".address_ref")))
            for field in since
        )
    return not since


def approval_current(run, data, gate, store=None):
    phase_id = next(key for key, value in GATES.items() if value == gate)
    entry = run["approvals"].get(gate, {})
    if not current(data, phase_id, entry.get("facts_version")):
        return False
    if gate in {"B", "C"} and run["mode"] == "live":
        from .approvals import binding
        if store is None or not entry.get("artifact_hash"):
            return False
        try:
            return binding(store, data, gate, entry["target"], entry["evidence"]) == entry["artifact_hash"]
        except (ValueError, KeyError, OSError, TypeError):
            return False
    return True


def initialize(store, primary, mode, shop_use=None):
    primary = domain(primary)
    if mode not in {"demo", "live"}:
        raise ValueError("必须声明演练或真实店铺")
    if mode == "demo" and not (primary.endswith(".example") and store.shop.startswith("test-")):
        raise ValueError("演练使用保留域名和 test- 店铺编号")
    if shop_use is not None and (mode != "live" or shop_use not in {"new_store", "existing", "trial"}):
        raise ValueError("店铺用途应为新建店铺（new_store）、线上老店（existing）或授权测试店（trial）")
    with store.locked():
        if store.file("run-state.json").exists():
            run = store.read("run-state.json")
            if (run["primary_domain"], run["mode"]) != (primary, mode):
                raise ValueError("已有任务绑定到另一域名或模式")
            if shop_use is not None and shop_use != run.get("shop_use", "existing"):
                # Allow upgrading a default-existing record to new_store before any write/approval phases
                # (including right after Step 1 read-only check/connect) to avoid false permission deadlocks.
                early_only = set(run.get("phases", {})) <= {"check", "connect"} and not run.get("approvals")
                if run.get("shop_use", "existing") == "existing" and shop_use == "new_store" and early_only:
                    run["shop_use"] = "new_store"
                    store.write("run-state.json", run)
                else:
                    raise ValueError("已有任务绑定到另一店铺用途")
            return {key: value for key, value in run.items() if key != "shop_binding"}
        run = dict(shop_domain=store.shop, primary_domain=primary, mode=mode, menu="1",
                   paused=False, stepwise=False, phases={}, approvals={},
                   shop_use=shop_use or "existing", content_generation=0)
        store.write("store-facts.json", dict(shop_domain=store.shop, primary_domain=primary,
                                           version=0, fields={}, pending_sync={}))
        store.write("run-state.json", run)
        return run


SESSION_BIND_MINUTES = 60
FRESH_CHECK_MINUTES = 5


def admin_observation(observation, max_age_minutes=SESSION_BIND_MINUTES):
    if not isinstance(observation, dict):
        raise ValueError("请先核对当前 Shopify 后台并记录证据")
    shown = observation.get("shop_domain")
    if not isinstance(shown, str):
        raise ValueError("请从 Shopify 后台读取完整 myshopify.com 域名")
    shown = domain(shown)
    if not SHOP_DOMAIN.fullmatch(shown):
        raise ValueError("请从 Shopify 后台读取完整 myshopify.com 域名")
    checked_at = observation.get("checked_at")
    try:
        age = instant(now()) - instant(checked_at)
    except (ValueError, TypeError) as error:
        raise ValueError("请记录 Shopify 后台核对时间") from error
    if not timedelta(0) <= age <= timedelta(minutes=max_age_minutes):
        raise ValueError("Shopify 后台核对已过期或时间无效，请重新核对")
    return shown, checked_at


def domain_mismatch(expected, observed):
    return f"已停止 Shopify 操作。任务店铺是 {expected}，当前后台是 {observed}。请打开任务店铺后重新绑定。"


def admin_evidence(store, observation):
    ref = observation.get("evidence")
    if not isinstance(ref, str) or not ref:
        raise ValueError("请保存本次 Shopify 后台域名核对证据")
    return store.file(store.evidence(ref)).relative_to(store.path).as_posix()


def bind(store, observation):
    """Replace the previous working chat's binding using a new backend observation."""
    shown, checked_at = admin_observation(observation, max_age_minutes=FRESH_CHECK_MINUTES)
    if shown != store.shop:
        raise ValueError(domain_mismatch(store.shop, shown))
    evidence = admin_evidence(store, observation)
    with store.locked():
        run = store.read("run-state.json")
        if run["mode"] != "live" or run["shop_domain"] != store.shop:
            raise ValueError("此店铺没有可绑定的真实建站任务")
        binding = dict(id=token_hex(16), shop_domain=store.shop, checked_at=checked_at, evidence=evidence)
        run["shop_binding"] = dict(binding, route_pending=True, last_checked_at=checked_at, used_evidence=[evidence])
        store.write("run-state.json", run)
        return binding


def require_binding(store, run, binding_id):
    binding = run.get("shop_binding", {})
    if (not binding_id or binding.get("id") != binding_id
            or binding.get("shop_domain") != store.shop or run["shop_domain"] != store.shop):
        raise ValueError(f"请先在当前聊天核对 Shopify 后台并绑定 {store.shop}。旧聊天的绑定不可继续使用。")
    return binding


def check_admin(store, run, binding_id, observation=None, *, not_before=None, require_fresh=False):
    """Verify the active session binding; high-risk actions require a fresh observation, while
    routine writes reuse the active session binding (60 min) unless a new observation is passed."""
    binding = require_binding(store, run, binding_id)
    if observation is None:
        if require_fresh:
            raise ValueError("高风险写入（如正式发布）前请重新核对当前 Shopify 后台域名")
        last_checked = binding.get("last_checked_at") or binding.get("checked_at")
        age = instant(now()) - instant(last_checked)
        if not timedelta(0) <= age <= timedelta(minutes=SESSION_BIND_MINUTES):
            raise ValueError("当前店铺会话绑定已超过 60 分钟，请重新核对一次 Shopify 后台域名")
        return dict(shop_domain=store.shop, checked_at=last_checked, evidence=binding["evidence"], mode="session_binding")
    max_age = FRESH_CHECK_MINUTES if require_fresh else SESSION_BIND_MINUTES
    shown, checked_at = admin_observation(observation, max_age_minutes=max_age)
    if shown != store.shop:
        run.pop("shop_binding")
        run["paused"] = True
        store.write("run-state.json", run)
        raise ValueError(domain_mismatch(store.shop, shown))
    minimum = instant(binding["checked_at"])
    if require_fresh and not_before is not None:
        minimum = max(minimum, instant(not_before))
    if instant(checked_at) < minimum:
        raise ValueError("请在当前工作会话重新核对 Shopify 后台域名")
    evidence = admin_evidence(store, observation)
    if require_fresh and evidence in binding["used_evidence"]:
        raise ValueError("正式发布等高风险操作须使用本次新采集的后台核对证据")
    binding["last_checked_at"] = checked_at
    if evidence not in binding["used_evidence"]:
        binding["used_evidence"].append(evidence)
    store.write("run-state.json", run)
    return dict(shop_domain=shown, checked_at=checked_at, evidence=evidence)


# Public 1–5 menu -> persisted workflow ID ("1"=build, "3"=resume, "4"=audit, "5"=gmc, "6"=appeal; "2"=standalone check via text).
MENU_CHOICES = {"1": "1", "2": "3", "3": "4", "4": "5", "5": "6"}
PUBLIC_MENU = {"1": "1", "3": "2", "4": "3", "5": "4", "6": "5", "2": "check"}
MENU_NAMES = {"企业与域名审核": "2", "开始建站": "1", "创建新店": "1", "资料审核": "2", "企业与域名核验": "2",
              "继续任务": "3", "继续未完成的店铺": "3", "检查现有网站": "4", "检查或整改现有网站": "4",
              "整改网站": "4", "生成 GMC 注册资料": "5", "生成或更新 GMC 注册资料": "5",
              "申诉": "6", "GMC 申诉": "6", "GMC申诉": "6", "GMC 拒审": "6", "GMC拒审": "6",
              "GMC 拒审排查与申诉整改": "6", "虚假陈述": "6", "GMC 被封": "6"}
NEXT_STEP = {
    "connect": "调用 admin-ensure 固定本机 Chrome 档案完成一次登录并开启常驻后台复用（未登录/遇验证自动弹窗，绝不向员工展示任何终端或 PowerShell 指令）；调用 theme-ensure-dawn 检查在线主题是否为 Dawn，若不是则自动安装并直接发布为在线主题，全程在线操作。",
    "check": "自动查询企业登记、同主体其他网站、域名 DNS、HTTPS 和公开历史。汇报查实、待核实事项后直接进入第 2 步。",
    "facts": "对照 Shopify 已有地址、电话和邮箱与提交的资料，列出差异、各目标市场的免费标准配送和退货安排，一次确认 A。",
    "setup": "按 A 写入已确认的联系方式和每个市场唯一的免费标准配送，自动修正/覆盖既有冲突的运费与时效规则，完成刷新读回后进入商品盘点。",
    "sample": "先交代表商品样板确认 C。每件商品都须配齐 4–6 张全商品共享场景/细节图（variant_id 设 null）；单款或仅尺码变体做完整 5–7 张套图，多颜色/视觉款式在此基础上每组各做 1 张同影棚主图且同组尺码共用。严禁漏做细节/场景图，也严禁为多颜色重复做整套场景图。确认后批量处理并逐一核验所有前台组合。",
    "design": "先展示两套 Logo 与 Favicon，请员工选定一套。围绕已确认的标识制作 2–3 套网站风格及双端预览，由员工选择 B 后完成在线 Dawn 装修。",
    "build": "核验全量商品完成状态、落地全部必备独立页面（About/Contact/Payment/FAQ/政策页）、内置政策同步、3–5 篇高价值博文（/blogs/blog）及 Header/Footer 导航菜单配置。",
    "qa": "直接对在线 Dawn 主题运行全站自动化巡检与 GMC 政策预审（防后台注册主体泄露、无中文图、死链、政策双端一致与购买前流程），自动修复至 P0/P1 清零。",
    "publish": "新建站已全程在在线 Dawn 主题施工，无需再执行多余的草稿发布步骤；老店草稿模式在员工确认 D 后正式发布主题。",
    "public": "以未登录访客身份复查当前在线站点、全部导航页与结账前流程。",
    "gmc": "重读最新在线站点与后台信息，生成 4 步极简中文《GMC 一键复制填写卡》与资料包，并提醒员工注册完成后将 Shopify 店铺与 GMC 关联并同步产品。",
    "appeal": "接收 GMC 违规/拒审截图，定向全市场深度排查网站问题，员工一键确认后自动修站并公开复验清零，输出申诉说明与 1–2 个工作日复审提交建议。"
}


def sync_snapshot(store, snapshot, binding_id=None):
    """Sync latest live Shopify inventory/themes/pages summary and refresh concise handoff note."""
    with store.locked():
        run = store.read("run-state.json")
        if run["mode"] == "live":
            require_binding(store, run, binding_id)
        record = dict(
            shop_domain=store.shop,
            synced_at=now(),
            active_theme=snapshot.get("active_theme"),
            draft_themes=list(snapshot.get("draft_themes", [])),
            has_dawn=bool(snapshot.get("has_dawn")),
            products=list(snapshot.get("products", [])),
            pages=list(snapshot.get("pages", [])),
            menus=list(snapshot.get("menus", [])),
        )
        store.write("shopify-sync.json", record)
        lines = [
            f"# {store.shop} 最新进度与后台同步",
            "",
            f"- 同步时间：{record['synced_at']}",
            f"- 当前主题：{record['active_theme'] or '未知'}（已安装 Dawn：{'是' if record['has_dawn'] else '否'}）",
            f"- 在售/草稿商品数：{len(record['products'])}",
            f"- 已创建独立页面数：{len(record['pages'])}",
            f"- 已配置导航菜单：{', '.join(record['menus']) if record['menus'] else '待配置'}",
            f"- 已完成审批：{', '.join(sorted(run.get('approvals', {}).keys())) or '暂无'}",
        ]
        store.text("status-summary.md", "\n".join(lines) + "\n")
        return record


def review_current(store, run, data, key):
    from .qa import fresh

    generation = run.get("content_generation", 0)
    requested = run.get("audit_requested_at") if run["menu"] in {"4", "5"} else None
    if key == "public" or run["menu"] == "4":
        filenames = ("qa-public.json",)
    elif run.get("shop_use") == "new_store":
        filenames = ("qa-public.json", "qa-draft.json")
    else:
        filenames = ("qa-draft.json", "qa-public.json")
    reviews = []
    for filename in filenames:
        if not store.file(filename).is_file():
            continue
        report = store.read(filename)
        if (report.get("facts_version") == data["version"]
                and fresh(report["completed_at"])
                and (run["mode"] != "live" or report.get("content_generation") == generation)
                and (not requested or instant(report["started_at"]) >= instant(requested))):
            reviews.append(report)
    if not reviews:
        return False
    latest = max(reviews, key=lambda report: instant(report["completed_at"]))
    return bool(latest["passed"] and (run["mode"] != "live" or latest.get("browser_audit_sha256")))


def phase_complete(store, run, data, key):
    result = run["phases"].get(key, {})
    if result.get("status") not in DONE or not current(data, key, result.get("facts_version")):
        return False
    if key in GATES and not approval_current(run, data, GATES[key], store):
        return False
    if key == "check" and run["mode"] == "live" and not store.file("research-report.json").is_file():
        return False
    if key in {"qa", "public", "gmc"}:
        review = "public" if key == "gmc" else key
        if key == "qa" and run["mode"] == "live" and run["menu"] == "1" and phase_complete(store, run, data, "publish"):
            return True  # Retain the preflight already used to authorize publication.
        if not review_current(store, run, data, review):
            return False
        if key == "gmc" and run["mode"] == "live":
            return phase_complete(store, run, data, "public") and delivery_matches_review(store, data)
        return run["mode"] != "live" or result.get("content_generation") == run.get("content_generation", 0)
    return True


def delivery_matches_review(store, data):
    name = f"delivery/v{data['version']}/GMC_商家资料.json"
    card = store.file(f"delivery/v{data['version']}/GMC_一键复制填写卡.html")
    if not store.file(name).is_file() or not store.file("qa-public.json").is_file() or not card.is_file():
        return False
    proof = store.read(name).get("evidence", {})
    return (bool(proof.get("capture_hash")) and proof["capture_hash"] == store.read("qa-public.json").get("capture_hash")
            and proof.get("card_sha256") == sha256(card.read_text(encoding="utf-8").encode("utf-8")).hexdigest())


def completed_phases(store, run, data, sequence):
    done = []
    for key in sequence:
        if not phase_complete(store, run, data, key):
            break
        done.append(key)
    return done


def prepared_actions(store):
    actions = []
    for path in sorted((store.path / "actions").glob("*.json")):
        action = store.read(f"actions/{path.name}")
        if action["status"] == "prepared" and action["shop_domain"] == store.shop:
            actions.append({key: action[key] for key in ("id", "kind", "target", "location", "prepared_at", "backup")})
    return actions


def handoff(run, active, *, completed=False, pending=(), continue_requested=False, store=None):
    if pending and not run["paused"]:
        next_action = "先刷新 Shopify 核对待复验写入，再继续本阶段。"
    else:
        next_action = next_instruction(run, active, store)
    status = run["phases"].get(active, {}).get("status")
    if run["paused"]:
        return dict(next_phase=None, title=None, owner="员工", instruction="回复「继续」恢复已保存的任务。")
    if active is None and not pending:
        return dict(next_phase=None, title=None, owner=None, instruction="本次流程已完成。")
    owner = "Codex"
    if not pending and (status in {"needs_input", "needs_approval"}
                        or run["stepwise"] and completed and not continue_requested):
        owner = "员工"
        if status not in {"needs_input", "needs_approval"}:
            next_action = f"回复「继续」开始下一阶段。{next_action}"
    return dict(next_phase=active, title=dict(PHASES).get(active), owner=owner, instruction=next_action)


def next_instruction(run, active, store=None):
    action = run["phases"].get(active, {}).get("next_action")
    if active == "connect" and (run.get("shop_use") != "new_store" or run["menu"] != "1"):
        return "复用本店独立 Chrome 登录态，核对并绑定完整 Shopify 店铺域名，读取现有主题与店铺资料。"
    if active == "design" and not action and store and store.file("design/brand-selection.json").is_file():
        if store.file("design/employee-selection.json").is_file():
            return "核对已选标识和网站风格，完成在线 Dawn 装修并检查桌面端与手机端。"
        return "用已确认的 Logo 和 Favicon 制作 2–3 套不同的网站预览，交员工选择网站风格 B。"
    return action or NEXT_STEP.get(active)


def progress_map(store, run=None, data=None):
    """Build a crystal-clear 7-step Chinese progress map grounded in real verified artifacts
    so Codex can NEVER skip ahead to publish/unlock based on old Shopify admin items."""
    run = run if run is not None else store.read("run-state.json")
    data = data if data is not None else store.read("store-facts.json")
    phases = run.get("phases", {})
    done_set = {key for key in phases if phase_complete(store, run, data, key)}

    demo = run["mode"] == "demo"
    has_media = demo or any((store.path / "goods").glob("media-*.json"))
    has_proposals = demo or store.file("design/proposals.json").is_file() or store.file("reference-spec.json").is_file()
    has_selection = demo or store.file("design/selection.json").is_file()
    has_pages = demo or any((store.path / "pages").glob("*.json"))
    direct_live_done = run.get("shop_use") == "new_store" and {"public", "gmc"} <= done_set

    steps = [
        ("1", "企业与域名自动核验", "check" in done_set and (demo or store.file("research-report.json").is_file()), "check"),
        ("2", "经营资料确认、在线 Dawn 启用与后台基础设置", {"connect", "facts", "setup"} <= done_set,
         next((key for key in ("connect", "facts", "setup") if key not in done_set), "setup")),
        ("3", "商品 ImageGen 原创套图与亚马逊标准详情", "sample" in done_set and has_media, "sample"),
        ("4", "品牌标识选型、网站风格选择与在线 Dawn 装修", "design" in done_set and has_proposals and has_selection, "design"),
        ("5", "必备政策/独立页面、3–5 篇高价值博文与顶部/页脚导航配置", "build" in done_set and has_pages, "build"),
        ("6", "GMC 全站自动预审与修复", "qa" in done_set, "qa"),
        ("7", "公开复查与 GMC 注册资料交付", direct_live_done or {"publish", "public", "gmc"} <= done_set,
         next((key for key in _menu_sequence(dict(run, menu="1")) if key in {"publish", "public", "gmc"}
               and key not in done_set), "gmc")),
    ]
    lines = []
    first_open = None
    missing = []
    preserved_later = []
    for num, label, is_done, phase_key in steps:
        if is_done:
            if first_open is not None:
                preserved_later.append(int(num))
                lines.append(f"✅ 第 {num} 步：{label}（已完成，已保留无需重做）")
            else:
                details = "已交付填写卡，部分字段待核对" if num == "7" and phases.get("gmc", {}).get("status") == "done_with_warning" else "已完成"
                lines.append(f"✅ 第 {num} 步：{label}（{details}）")
        elif first_open is None:
            first_open = phase_key
            lines.append(f"👉 第 {num} 步：{label}（当前待完成）")
            missing.append(label)
        else:
            lines.append(f"⬜ 第 {num} 步：{label}（待进行）")
            missing.append(label)
    return dict(
        next_required_phase=first_open,
        missing_steps=missing,
        preserved_completed_steps=preserved_later,
        markdown="\n".join(lines),
    )


def reset_workflow(store, keep_check=True):
    """Reset stale workflow phases/approvals on an existing store while optionally preserving
    the verified company/domain audit so an employee can cleanly restart the full build flow."""
    with store.locked():
        run = store.read("run-state.json")
        preserved = {}
        if keep_check and "check" in run.get("phases", {}):
            preserved["check"] = run["phases"]["check"]
        run["phases"] = preserved
        run["approvals"] = {}
        run["paused"] = False
        run["menu"] = "1"
        store.write("run-state.json", run)
        return dict(shop=store.shop, reset=True, kept_check=("check" in preserved),
                    progress=progress_map(store, run))


def _menu_sequence(run):
    seq = list(MENUS[run["menu"]])
    # New stores using live Dawn skip the redundant draft-theme "publish" phase.
    if run["menu"] == "1" and run.get("shop_use") == "new_store":
        seq = ["check", *(key for key in seq if key not in {"check", "publish"})]
    return seq


def route(store, menu=None, command=None, binding_id=None):
    menu = normalize("NFKC", menu).strip() if menu else None
    command = normalize("NFKC", command).strip() if command else None
    command = "继续" if command == "1" else command
    menu = MENU_CHOICES.get(menu, MENU_NAMES.get(menu, menu))
    with store.locked():
        run = store.read("run-state.json")
        data = store.read("store-facts.json")
        if menu and menu not in MENUS:
            raise ValueError("回复 1–5 选择任务")
        starting = menu in {"1", "3", "4", "5", "6"} or command == "继续"
        requested_menu = run["menu"] if menu in {None, "3"} else menu
        public_start = (binding_id is None and command in {None, "继续", "暂停", "返回", "查看进度", "逐步确认", "自动继续"}
                        and (requested_menu == "2" or
                             requested_menu == "1" and run.get("shop_use") == "new_store"
                             and not phase_complete(store, run, data, "check")))
        if run["mode"] == "live" and not public_start and (binding_id is not None or starting or command not in {None, "查看进度"}):
            binding = require_binding(store, run, binding_id)
            if starting:
                if not binding.get("route_pending"):
                    raise ValueError("开始或继续前，请重新核对 Shopify 后台并绑定当前聊天")
                binding["route_pending"] = False
        if menu and menu != "3":
            run["menu"] = menu
            if menu in {"4", "5", "6"}:
                run["audit_requested_at"] = now()
                # Each explicit audit/handoff/appeal opens a fresh session and capture.
                for key in MENUS[menu]:
                    if key in run["phases"]:
                        run["phases"][key]["status"] = "not_started"
        if command in {"继续", "暂停"}:
            run["paused"] = command == "暂停"
        if command in {"逐步确认", "自动继续"}:
            run["stepwise"] = command == "逐步确认"
        version = data["version"]
        sequence = _menu_sequence(run)
        done = completed_phases(store, run, data, sequence)
        candidates = sequence[len(done):]
        active = (done[-1] if done else next(iter(sequence), None)) if command == "返回" else next(iter(candidates), None)
        store.write("run-state.json", run)
        pending = prepared_actions(store)
        transition = handoff(run, active, completed=bool(done) and active != done[-1],
                             pending=pending, continue_requested=command == "继续", store=store)
        return dict(shop=store.shop, mode=run["mode"], paused=run["paused"], stepwise=run["stepwise"],
                    menu=PUBLIC_MENU.get(run["menu"], run["menu"]), next_phase=None if run["paused"] else active,
                    title=dict(PHASES).get(active), phases=run["phases"], facts_version=version,
                    primary_domain=run["primary_domain"],
                    next_action=next_instruction(run, active, store), handoff=transition,
                    pending_actions=pending,
                    progress=progress_map(store, run, data),
                    shop_use=run.get("shop_use", "existing"), content_generation=run.get("content_generation", 0))


def approve(store, gate, actor, evidence, revision, target, purpose="publish"):
    if gate not in GATES.values() or not actor or not target:
        raise ValueError("确认需要 A–D、确认人、店铺上下文内的对象和证据")
    store.evidence(evidence)
    with store.locked():
        if revision != store.read("store-facts.json")["version"]:
            raise ValueError("经营资料已变更，请重新确认")
        run = store.read("run-state.json")
        approval = dict(actor=actor, evidence=evidence, target=target, facts_version=revision, at=now())
        if gate in {"B", "C"} and run["mode"] == "live":
            from .approvals import binding
            approval["artifact_hash"] = binding(store, store.read("store-facts.json"), gate, target, evidence)
        if gate == "D" and run["mode"] == "live":
            if purpose not in {"publish", "existing_public", "live_ready"}:
                raise ValueError("D 确认需指定发布（publish）、在线 Dawn 直交付（live_ready）或已上线主题只读交接（existing_public）")
            if purpose == "existing_public" and run["menu"] != "5":
                raise ValueError("已上线店铺的交接确认由菜单 4 发起")
            if purpose == "live_ready":
                from .qa import fresh
                from .rules import require_identity_clear
                require_identity_clear(store)
                qa_file = "qa-public.json" if store.file("qa-public.json").exists() else "qa-draft.json"
                if not store.file(qa_file).exists():
                    raise ValueError("交接确认前需先完成当前在线 Dawn 主题的自动预审")
                report = store.read(qa_file)
                if (not report["passed"] or report["theme_id"] != target or report["facts_version"] != revision
                        or not fresh(report["completed_at"])):
                    raise ValueError("交接确认应指向当前已通过预审的同一在线主题")
                approval["capture_hash"] = report["capture_hash"]
            if purpose == "publish":
                from .qa import fresh
                from .facts import confirmed
                from .rules import require_identity_clear
                require_identity_clear(store)
                if confirmed(store.read("store-facts.json")).get("payment.live_enabled") is not True:
                    raise ValueError("发布受限：需要实际在线收款，测试模式可交付草稿")
                if not store.file("qa-draft.json").exists():
                    raise ValueError("发布受限：先完成当前草稿的预审")
                report = store.read("qa-draft.json")
                if (not report["passed"] or report["theme_id"] != target or report["facts_version"] != revision
                        or report.get("content_generation") != run.get("content_generation", 0)
                        or not fresh(report["completed_at"])):
                    raise ValueError("发布受限：确认应指向当前已通过预审的同一草稿")
                from .approvals import require_release
                approval["release_artifacts"] = require_release(store, run, store.read("store-facts.json"), target)
                approval["capture_hash"] = report["capture_hash"]
            approval["purpose"] = purpose
        run["approvals"][gate] = approval
        store.write("run-state.json", run)


def phase(store, key, status, actor, evidence=(), actions=(), issues=(), next_action="", binding_id=None):
    if key not in dict(PHASES) or status not in STATUS or not actor:
        raise ValueError("阶段、状态或执行人无效")
    with store.locked():
        run = store.read("run-state.json")
        public_check = key == "check" and binding_id is None and run["menu"] in {"1", "2"}
        if run["mode"] == "live" and not public_check:
            require_binding(store, run, binding_id)
        for item in evidence:
            store.evidence(item)
        data = store.read("store-facts.json")
        revision = data["version"]
        if run["paused"] and status in DONE | {"running"}:
            raise ValueError("当前任务已暂停")
        if status in DONE:
            if not evidence:
                raise ValueError("完成需要证据")
            if key == "check" and run["mode"] == "live":
                store.evidence("research-report.json")
            if key in GATES and not approval_current(run, data, GATES[key], store):
                raise ValueError("此阶段需要针对当前事实版本的员工确认")
            if run["mode"] == "live" and key == "facts":
                from .facts import missing
                without_later_fields = [field for field in missing(data, live=True, for_build=True) if not field.startswith(("brand.", "payment."))]
                if without_later_fields:
                    raise ValueError("经营事实还缺：" + "、".join(without_later_fields))
            if run["mode"] == "live" and key == "setup":
                pending = {item.get("kind") for item in prepared_actions(store)}
                if "shipping" in pending:
                    raise ValueError("检测到物流/运费修改任务尚未完成刷新读回（verify），请先确认 Shopify 后台运费已保存并读回后再完成第 2 步")
                if pending & {"settings", "returns"}:
                    raise ValueError("第 2 步还有基础设置或退货设置未刷新读回")
                if run.get("shop_use") == "new_store":
                    from .actions import require_setup_readback
                    require_setup_readback(store, data)
            if run["mode"] == "live" and (key == "build" or key == "sample" and run.get("shop_use") == "new_store"):
                from .goods import require_catalog_complete
                require_catalog_complete(store)
            if run["mode"] == "live" and key == "build":
                from .pages import require_market_policies
                require_market_policies(store, data)
            if run["mode"] == "live" and key == "publish":
                approval_d = run["approvals"]["D"]
                if approval_d.get("purpose") != "live_ready":
                    target = approval_d["target"]
                    writes = [store.read(f"actions/{item.name}") for item in (store.path / "actions").glob("*.json")]
                    if not any(item["kind"] == "publish" and item["target"] == target and item["status"] == "verified"
                               and item.get("verified_facts_version") == revision for item in writes):
                        raise ValueError("需要此主题的实际发布回读")
            if key == "gmc":
                for name in ("GMC_一键复制填写卡.html", "GMC_商家资料.json", "GMC_填写指引.md", "GMC_预审报告.md"):
                    store.evidence(f"delivery/v{revision}/{name}")
                if run["mode"] == "live" and (not phase_complete(store, run, data, "public")
                                              or not delivery_matches_review(store, data)):
                    raise ValueError("请按本次公开复查重新生成 GMC 资料")
                if store.read(f"delivery/v{revision}/GMC_商家资料.json").get("status") == "gmc_fields_pending":
                    status = "done_with_warning"
            if key in {"public", "qa"}:
                if not review_current(store, run, data, key):
                    raise ValueError("需要当前实际复查且无阻断的问题报告")
        prior = run["phases"].get(key, {})
        started = prior.get("started_at") if prior.get("facts_version") == revision else None
        run["phases"][key] = dict(phase_id=key, shop_domain=store.shop, facts_version=revision,
            status=status, actor=actor, started_at=started or now(),
            completed_at=now() if status in DONE else None,
            actions=list(actions), evidence_paths=list(evidence), issues=list(issues), next_action=next_action)
        if run["mode"] == "live" and key in {"qa", "public"} and status in DONE:
            run["phases"][key]["content_generation"] = run.get("content_generation", 0)
        store.write("run-state.json", run)
        sequence = _menu_sequence(run)
        active = key
        if status in DONE:
            done = completed_phases(store, run, data, sequence)
            active = next(iter(sequence[len(done):]), None)
        return dict(run["phases"][key], handoff=handoff(
            run, active, completed=status in DONE, pending=prepared_actions(store), store=store),
            progress=progress_map(store, run, data))
