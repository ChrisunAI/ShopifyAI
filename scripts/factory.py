#!/usr/bin/env python3
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared import actions, appeal, audit, blog, delivery, design, facts, goods, pages, qa, rules, state
from shared.storage import LOCK_BACKEND, Store, dump, now, read_json

EXPECTED_SKILLS = tuple(f"sf-{name}" for name in ("guide", "check", "setup", "brand", "goods", "design", "pages", "qa", "gmc", "appeal"))

PRIVATE = ROOT / "stores-private"
MENU = """欢迎使用 ShopifyAI建站助手。
1. 开始建站（新建站点：自动先做企业与域名审核，再走经营资料、商品原创套图、多版本视觉设计、页面导航、GMC 预审与资料交付）
2. 继续未完成的店铺（查看 7 步进度地图并从断点续做）
3. 检查或整改现有网站
4. 生成或更新 GMC 注册资料
5. GMC 拒审排查与申诉整改（账号/商品触发 GMC 违规审核时，自动排查定位网站问题、确认后自动修站复验，并给出申诉说明与提交时间建议）
回复数字 1–5 或选项名称即可。如仅需单独排雷查公司/域名，直接发公司资料和域名说「资料审核」即可；遇 GMC 拒审也可直接回复「申诉」。"""


def parser():
    top = argparse.ArgumentParser(description="ShopifyAI建站助手的本地工具，由 Codex 操作。")
    sub = top.add_subparsers(dest="job", required=True)
    definitions = {
        "menu": [], "list": [], "capabilities": [], "doctor": [],
        "init": ["shop", "primary", "mode"], "bind": ["shop", "input"], "sync": ["shop", "input"],
        "progress": ["shop"], "reset": ["shop"],
        "route": ["shop"], "facts": ["shop"], "update-facts": ["shop", "input", "revision"],
        "approve": ["shop", "gate", "actor", "evidence", "revision", "target"],
        "phase": ["shop", "phase", "status", "actor", "input"],
        "research": ["shop", "input"], "source-report": ["shop", "input"], "domain": ["hostname"],
        "research-public": ["input"], "source-report-public": ["input"],
        "propose-shipping": ["origin", "market", "currency"], "setup-plan": ["shop", "input"],
        "category-profile": ["category"],
        "product-attrs": ["category"],
        "listing-review": ["shop", "input"], "product-complete": ["shop", "input"],
        "catalog-check": ["shop"], "catalog-status": ["shop"], "goods": ["shop", "input"],
        "media-plan": ["shop"], "media-gallery": ["shop"],
        "media-review": ["shop", "input"], "media-inspect": ["shop", "file"],
        "admin-status": ["shop"], "admin-login": ["shop"], "admin-ensure": ["shop"],
        "admin-daemon-start": ["shop"], "admin-daemon-stop": ["shop"], "admin-cdp-url": ["shop"],
        "admin-exec": ["shop", "script_file"],
        "admin-upload-files": ["shop", "target_url"],
        "admin-capture": ["shop", "target_url", "out_dir"],
        "verify-variants": ["product_url", "out_dir"],
        "theme-list": ["shop"], "theme-ensure-dawn": ["shop"],
        "theme-pull-live": ["shop", "out_dir"], "theme-push-live": ["shop", "theme_dir"],
        "brand-proposals": ["shop", "input"], "brand-choice": ["shop", "input"],
        "design-proposals": ["shop", "input"], "design-choice": ["shop", "input"], "reference": ["shop", "input", "mode"],
        "dawn": ["shop", "base", "input"], "pages": ["shop", "country", "input"],
        "pages-draft": ["shop", "country"],
        "blog-check": ["shop", "input"],
        "prepare": ["shop", "input"], "verify": ["shop", "input"],
        "audit-plan": ["shop"], "audit": ["shop"],
        "qa": ["shop", "input"], "gmc": ["shop"],
        "appeal-init": ["shop", "input"],
        "appeal-diagnose": ["shop", "case_id"],
        "appeal-export": ["shop", "case_id", "input"],
    }
    for job, fields in definitions.items():
        cmd = sub.add_parser(job)
        for key in fields:
            cmd.add_argument(key, type=int if key == "revision" else str)
        if job == "doctor":
            cmd.add_argument("--require-ready", action="store_true")
        if job == "init":
            cmd.add_argument("--shop-use", choices=["new_store", "existing", "trial"])
        if job == "pages-draft":
            cmd.add_argument("--market-path", default="")
            cmd.add_argument("--assortment", default="")
            cmd.add_argument("--category", default="")
            cmd.add_argument("--voice", default="")
            cmd.add_argument("--brand-story", default="")
            cmd.add_argument("--evidence", default=None)
        if job in {"audit-plan", "audit"}:
            cmd.add_argument("--preview-theme-id", default="")
            cmd.add_argument("--base-url", default="")
            cmd.add_argument("--market", default="")
            cmd.add_argument("--password", default="")
            cmd.add_argument("--forbidden", default="")
            cmd.add_argument("--use-myshopify", action="store_true")
        if job == "approve":
            cmd.add_argument("--purpose", choices=["publish", "existing_public", "live_ready"], default="publish")
        if job == "route":
            cmd.add_argument("--menu", metavar="数字或名称")
            cmd.add_argument("--command")
            cmd.add_argument("--binding-id")
        if job == "reference":
            cmd.add_argument("--rights")
        if job == "product-attrs":
            cmd.add_argument("--title", default="")
            cmd.add_argument("--brand", default="")
            cmd.add_argument("--market", default="US")
            cmd.add_argument("--sequence", type=int, default=1)
            cmd.add_argument("--variant", default="")
        if job == "appeal-diagnose":
            cmd.add_argument("--input", default="")
        if job in {"admin-login", "admin-ensure"}:
            cmd.add_argument("--timeout", type=int, default=300)
        if job == "admin-exec":
            cmd.add_argument("--no-auto-login", action="store_true")
        if job == "admin-upload-files":
            cmd.add_argument("files", nargs="+")
            cmd.add_argument("--auto-login", action="store_true")
        if job == "admin-capture":
            cmd.add_argument("--auto-login", action="store_true")
        if job == "verify-variants":
            cmd.add_argument("--password", default="")
            cmd.add_argument("--variant-ids", default="")
        if job == "theme-ensure-dawn":
            cmd.add_argument("--dawn-dir", default="")
        if job in {"theme-ensure-dawn", "theme-push-live"}:
            cmd.add_argument("--binding-id")
        if job in {"theme-pull-live", "theme-push-live"}:
            cmd.add_argument("--theme", default="")
        if job == "theme-push-live":
            cmd.add_argument("--skip-check", action="store_true")
        if job == "blog-check":
            cmd.add_argument("--allow-single", action="store_true")
    return top


def _normalize_shop_arg(raw_shop):
    """Accept bare `shop.myshopify.com` OR pasted admin URLs like `https://admin.shopify.com/store/<handle>/products`."""
    raw = str(raw_shop or "").strip()
    if raw.startswith(("http://", "https://")) or "/" in raw:
        parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
        host = (parsed.hostname or "").lower()
        if host == "admin.shopify.com":
            m = re.match(r"^/store/([a-z0-9-]+)", parsed.path or "", re.I)
            if m:
                return f"{m.group(1).lower()}.myshopify.com"
        elif host.endswith(".myshopify.com"):
            return host
    return raw


def _read_version():
    vfile = ROOT / "VERSION"
    return vfile.read_text(encoding="utf-8").strip() if vfile.is_file() else "unknown"


def _tool_version(binary, args=("--version",), timeout=10):
    env = audit.augmented_path_env()
    path = audit.which_tool(binary, env)
    info = {"found": bool(path), "verified": False, "path": path or "", "version": ""}
    if not path:
        return info
    try:
        result = subprocess.run(
            [path, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
        lines = [line.strip() for line in (result.stdout or result.stderr or "").splitlines() if line.strip()]
        info.update(verified=result.returncode == 0, version=lines[0] if lines else "")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return info


def capabilities():
    local_cli = ROOT / "node_modules/@shopify/cli/bin/run.js"
    shopify = (_tool_version("node", (str(local_cli), "version")) if local_cli.is_file()
               else _tool_version("shopify", ("version",)))
    node = _tool_version("node", ("-v",))
    pw_entry = audit.find_playwright_entry()
    chrome_channel = audit.detect_system_browser_channel()
    return dict(
        version=_read_version(),
        root=str(ROOT),
        os=platform.system(),
        arch=platform.machine(),
        python=sys.version.split()[0],
        lock_backend=LOCK_BACKEND,
        shopify_cli={"found": shopify["found"], "verified": shopify["verified"], "version": shopify["version"]},
        git=bool(audit.which_tool("git")),
        node=node["found"],
        node_version=node["version"],
        playwright={"ready": bool(pw_entry), "entry": pw_entry, "system_browser_channel": chrome_channel},
        browser="由 Codex 实际打开网页并验证授权会话",
        imagegen="由 Codex 实际生成店铺品牌样品，并保留成功文件",
        checked_at=now(),
    )


def doctor():
    caps = capabilities()
    discovered = sorted(item.parent.name for item in (ROOT / ".agents/skills").glob("*/SKILL.md"))
    missing_skills = sorted(set(EXPECTED_SKILLS) - set(discovered))
    running_in_wsl = bool(os.environ.get("WSL_DISTRO_NAME")) or "microsoft" in platform.release().lower()
    legacy_portable_runtime = (ROOT / "output/shopifyai-runtime").exists()
    is_macos_arm = caps["os"] == "Darwin" and caps.get("arch", "").lower() in {"arm64", "aarch64"}
    local_playwright_ready = (ROOT / "node_modules/playwright/index.mjs").is_file()
    issues = []
    warnings = []
    if sys.version_info < (3, 10):
        issues.append(f"Python 版本过低（当前 {caps['python']}），需 3.10+")
    try:
        ZoneInfo("America/Los_Angeles")
    except ZoneInfoNotFoundError:
        issues.append("未安装 IANA 时区数据，需由管理员修复本机安装环境")
    node = re.match(r"^v?(\d+)\.(\d+)", caps.get("node_version", ""))
    if not caps["node"] or node is None or tuple(map(int, node.groups())) < (22, 12):
        issues.append("需要 Node.js 22.12 或更新版本，请由管理员补齐本机环境")
    if not caps["playwright"]["ready"]:
        issues.append("未检测到 Playwright 或本机 Chrome，请运行 bash scripts/install.sh 补齐项目内 Playwright")
    if not caps["shopify_cli"]["verified"] or not re.match(r"^4\.\d+\.\d+\b", caps["shopify_cli"]["version"]):
        issues.append("Shopify CLI 4 未正常运行，请由管理员修复安装环境")
    if missing_skills:
        issues.append("工程 Skill 目录不完整，缺少：" + ", ".join(missing_skills))
    if caps["playwright"]["ready"] and not local_playwright_ready:
        warnings.append("Playwright 当前来自临时缓存，建议运行一次 bash scripts/install.sh 安装至项目 node_modules 以保证常驻稳定")
    if running_in_wsl:
        warnings.append("检测到当前在 WSL/Ubuntu 中运行：建议切回原生系统环境直接运行")
    if legacy_portable_runtime:
        warnings.append("检测到旧版便携环境目录 output/shopifyai-runtime：请勿再激活它，建议删除该旧目录")
    return dict(
        ready=not issues,
        version=caps["version"],
        os=caps["os"],
        arch=caps.get("arch", ""),
        macos_apple_silicon=is_macos_arm,
        native_windows_supported=True,
        wsl_required=False,
        headless_background_mode=True,
        direct_live_dawn_supported=True,
        admin_session_helper=(ROOT / "scripts/admin-session.mjs").is_file(),
        theme_cli_helper=(ROOT / "scripts/theme-cli.mjs").is_file(),
        local_playwright_ready=local_playwright_ready,
        running_in_wsl=running_in_wsl,
        legacy_portable_runtime=legacy_portable_runtime,
        python=caps["python"],
        python_executable=sys.executable,
        lock_backend=caps["lock_backend"],
        node=caps["node_version"] or ("installed" if caps["node"] else "missing"),
        playwright=caps["playwright"],
        shopify_cli=caps["shopify_cli"],
        skills=dict(expected=len(EXPECTED_SKILLS), discovered=len(discovered), missing=missing_skills),
        issues=issues,
        warnings=warnings,
        checked_at=caps["checked_at"],
    )


def run(args):
    if args.job == "menu":
        return MENU
    if args.job == "list":
        rows = []
        for item in sorted(PRIVATE.glob("*.myshopify.com")):
            if not item.is_symlink() and (item / "run-state.json").is_file():
                s = Store(PRIVATE, item.name)
                run_data, store_facts = read_json(item / "run-state.json"), read_json(item / "store-facts.json")
                pm = state.progress_map(s, run_data, store_facts)
                rows.append({"shop": item.name, "brand": store_facts["fields"].get("brand.display_name", {}).get("value"),
                             "primary": run_data["primary_domain"], "mode": run_data["mode"],
                             "shop_use": run_data.get("shop_use", "existing"),
                             "next_required_phase": pm["next_required_phase"],
                             "missing_steps": pm["missing_steps"],
                             "phases": run_data["phases"]})
        return rows
    if args.job == "capabilities":
        return capabilities()
    if args.job == "doctor":
        return doctor()
    if args.job == "domain":
        return rules.domain_probe(args.hostname)
    if args.job == "propose-shipping":
        return rules.shipping_proposal(args.origin, args.market, args.currency)
    if args.job in {"research-public", "source-report-public"}:
        report_input = read_json(args.input)
        return (rules.research_queries(**report_input) if args.job == "research-public"
                else rules.source_report(**report_input))
    if args.job == "category-profile":
        return design.category_profile(args.category)
    if args.job == "product-attrs":
        return goods.recommend_product_attributes(
            args.category, title=args.title, brand=args.brand,
            market=args.market, sequence=args.sequence, variant_label=args.variant,
        )
    if args.job == "verify-variants":
        env = audit.augmented_path_env()
        node_bin = audit.which_tool("node", env) or "node"
        pw_entry = audit.find_playwright_entry()
        if pw_entry:
            env["FACTORY_PLAYWRIGHT"] = pw_entry
        chrome_channel = audit.detect_system_browser_channel()
        if chrome_channel and not env.get("FACTORY_CHROME_CHANNEL"):
            env["FACTORY_CHROME_CHANNEL"] = chrome_channel
        cmd = [node_bin, str(ROOT / "scripts/browser.mjs"), "verify-variants", args.product_url, args.out_dir]
        if args.password:
            cmd.extend(["--password", args.password])
        if args.variant_ids:
            cmd.extend(["--variant-ids", args.variant_ids])
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=240)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("商品变体无头核验超时（240 秒），请检查目标商品页网络连通性后重试") from exc
        if proc.returncode != 0:
            raise ValueError((proc.stderr or proc.stdout or "商品变体无头核验失败").strip())
        report_file = Path(args.out_dir) / "variant-verification.json"
        return read_json(report_file) if report_file.is_file() else proc.stdout.strip()
    clean_shop = _normalize_shop_arg(args.shop)
    store = Store(PRIVATE, clean_shop)
    if args.job == "init":
        return state.initialize(store, args.primary, args.mode, args.shop_use)
    if args.job == "progress":
        return state.progress_map(store)
    if args.job == "reset":
        return state.reset_workflow(store, keep_check=True)
    if args.job == "route":
        return state.route(store, args.menu, args.command, args.binding_id)
    if args.job == "facts":
        return store.read("store-facts.json")
    if args.job == "approve":
        state.approve(store, args.gate, args.actor, args.evidence, args.revision, args.target, args.purpose)
        return {"approval": args.gate}
    if args.job == "gmc":
        return str(delivery.export(store, read_public_policies=audit.public_policy_readbacks))
    if args.job == "media-inspect":
        return goods.inspect_media(store, args.file)
    if args.job == "catalog-check":
        return goods.require_catalog_complete(store)
    if args.job == "catalog-status":
        return goods.catalog_status(store)
    if args.job == "media-plan":
        return goods.media_plan(store)
    if args.job == "media-gallery":
        return goods.render_media_gallery(store)
    if args.job in {
        "admin-status", "admin-login", "admin-ensure",
        "admin-daemon-start", "admin-daemon-stop", "admin-cdp-url",
        "admin-exec", "admin-upload-files", "admin-capture",
    }:
        admin_script = ROOT / "scripts/admin-session.mjs"
        subcmd_map = {
            "admin-status": "status",
            "admin-login": "login",
            "admin-ensure": "ensure",
            "admin-daemon-start": "daemon-start",
            "admin-daemon-stop": "daemon-stop",
            "admin-cdp-url": "cdp-url",
            "admin-exec": "exec",
            "admin-upload-files": "upload-files",
            "admin-capture": "capture",
        }
        env = audit.augmented_path_env()
        node_bin = audit.which_tool("node", env) or "node"
        cmd = [node_bin, str(admin_script), subcmd_map[args.job], store.shop]
        if args.job in {"admin-login", "admin-ensure"}:
            cmd.extend(["--timeout", str(args.timeout)])
        elif args.job == "admin-exec":
            cmd.append(args.script_file)
            if args.no_auto_login:
                cmd.append("--no-auto-login")
        elif args.job == "admin-upload-files":
            cmd.append(args.target_url)
            cmd.extend(args.files)
            if args.auto_login:
                cmd.append("--auto-login")
        elif args.job == "admin-capture":
            cmd.extend([args.target_url, args.out_dir])
            if args.auto_login:
                cmd.append("--auto-login")
        pw_entry = audit.find_playwright_entry()
        if pw_entry:
            env["FACTORY_PLAYWRIGHT"] = pw_entry
        chrome_channel = audit.detect_system_browser_channel()
        if chrome_channel and not env.get("FACTORY_CHROME_CHANNEL"):
            env["FACTORY_CHROME_CHANNEL"] = chrome_channel
        admin_timeout = (max(30, int(getattr(args, "timeout", 300) or 300)) + 120
                         if args.job in {"admin-login", "admin-ensure"} else 300)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=admin_timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"Shopify 后台会话命令超时（{admin_timeout} 秒），已保留现有独立档案，请稍后重试") from exc
        if proc.returncode != 0:
            raise ValueError((proc.stderr or proc.stdout or "后台静默会话调用失败").strip())
        return json.loads(proc.stdout)
    if args.job in {"theme-list", "theme-ensure-dawn", "theme-pull-live", "theme-push-live"}:
        if args.job in {"theme-ensure-dawn", "theme-push-live"}:
            if not store.file("run-state.json").is_file():
                raise ValueError("请先建立新店任务并核对当前 Shopify 店铺")
            run_state = store.read("run-state.json")
            if (run_state["mode"], run_state.get("shop_use"), run_state["menu"]) != ("live", "new_store", "1"):
                raise ValueError("在线 Dawn 安装与直推仅适用于新店任务。现有店铺进入授权整改流程。")
            if run_state["paused"]:
                raise ValueError("当前建站任务已暂停，请先恢复任务")
            state.check_admin(store, run_state, args.binding_id)
            if args.job == "theme-push-live" and store.file("design/blueprint.json").is_file():
                from shared.approvals import chosen_design
                chosen_design(store, store.read("store-facts.json"), store.read("design/blueprint.json"))
        theme_script = ROOT / "scripts/theme-cli.mjs"
        env = audit.augmented_path_env()
        node_bin = audit.which_tool("node", env) or "node"
        subcmd = args.job.removeprefix("theme-")
        cmd = [node_bin, str(theme_script), subcmd, store.shop]
        if args.job == "theme-ensure-dawn" and args.dawn_dir:
            cmd.extend(["--dawn-dir", args.dawn_dir])
        elif args.job == "theme-pull-live":
            cmd.append(args.out_dir)
            if args.theme:
                cmd.extend(["--theme", args.theme])
        elif args.job == "theme-push-live":
            cmd.append(args.theme_dir)
            if args.theme:
                cmd.extend(["--theme", args.theme])
            if args.skip_check:
                cmd.append("--skip-check")
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=360,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("在线 Dawn 主题同步超时（360 秒），请确认 Shopify 授权或网络后重试") from exc
        if proc.returncode != 0:
            raise ValueError((proc.stderr or proc.stdout or "在线 Dawn 主题同步失败").strip())
        return json.loads(proc.stdout)
    if args.job == "pages-draft":
        return pages.auto_draft(store, args.country, market_path=args.market_path,
                                assortment=args.assortment, category=args.category,
                                voice=args.voice, brand_story=args.brand_story, evidence_ref=args.evidence)
    if args.job == "audit-plan":
        terms = [t.strip() for t in args.forbidden.split(",") if t.strip()]
        return audit.build_audit_plan(
            store, preview_theme_id=args.preview_theme_id, base_url=args.base_url,
            market=args.market, password=args.password, forbidden_terms=terms,
            use_myshopify=args.use_myshopify,
        )
    if args.job == "audit":
        terms = [t.strip() for t in args.forbidden.split(",") if t.strip()]
        return audit.run_store_audit(
            store, preview_theme_id=args.preview_theme_id, base_url=args.base_url,
            market=args.market, password=args.password, forbidden_terms=terms,
            use_myshopify=args.use_myshopify,
        )
    if args.job == "appeal-diagnose":
        extra = store.read(args.input) if args.input else {}
        return appeal.diagnose(
            store, args.case_id,
            extra_signals=extra.get("extra_signals") if isinstance(extra, dict) else None,
            gmc_snapshot=extra.get("gmc_snapshot") if isinstance(extra, dict) else None,
        )
    data = store.read(args.input)
    if args.job == "appeal-init":
        return appeal.create_case(store, data)
    if args.job == "appeal-export":
        return appeal.export_pack(store, args.case_id, data)
    if args.job == "bind":
        return state.bind(store, data)
    if args.job == "sync":
        return state.sync_snapshot(store, data, data.get("binding_id"))
    if args.job == "setup-plan":
        return actions.setup_plan(store, data, data.get("binding_id"))
    if args.job == "brand-proposals":
        return design.propose_brand_assets(store, data)
    if args.job == "brand-choice":
        return design.choose_brand_assets(store, data)
    if args.job == "design-choice":
        return design.choose_design(store, data)
    if args.job == "update-facts":
        updated = facts.update(store, data, args.revision)
        risk_warnings = facts.audit_fact_risks(updated)
        if risk_warnings:
            return {**updated, "gmc_risk_warnings": risk_warnings}
        return updated
    if args.job == "phase":
        result = state.phase(store, args.phase, args.status, args.actor, **data)
        # Once Step 7 (`gmc`) is genuinely completed, gracefully stop ONLY this completed store's
        # background headless Chrome daemon to free Mac/Windows RAM while preserving 100% of its
        # saved cookies on disk (never touching any other in-progress store).
        if args.phase == "gmc" and result.get("status") in {"done_verified", "done_with_warning"}:
            daemon_meta = store.file(".chrome-profile/.daemon.json")
            if daemon_meta.is_file():
                try:
                    env = audit.augmented_path_env()
                    node_bin = audit.which_tool("node", env) or "node"
                    subprocess.run(
                        [node_bin, str(ROOT / "scripts/admin-session.mjs"), "daemon-stop", store.shop],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                        env=env, timeout=15,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
        return result
    if args.job == "research":
        return rules.research_queries(**data)
    if args.job == "source-report":
        result = rules.source_report(**data)
        store.write("research-report.json", result)
        return result
    if args.job == "listing-review":
        return goods.review_listing(store, data)
    if args.job == "product-complete":
        return goods.complete_product(store, data)
    if args.job == "goods":
        return goods.catalog(store, data)
    if args.job == "media-review":
        return goods.review_media(store, data)
    if args.job == "design-proposals":
        return design.propose_designs(store, data)
    if args.job == "reference":
        if args.rights:
            store.evidence(args.rights)
        result = design.adapt_reference(data, args.mode, args.rights)
        store.write("reference-spec.json", result)
        return result
    if args.job == "dawn":
        return design.build(store, args.base, data)
    if args.job == "pages":
        return pages.render(store, data, args.country)
    if args.job == "blog-check":
        return blog.validate_blog_pack(store, data, allow_single=args.allow_single)
    if args.job == "prepare":
        return actions.prepare(store, **data)
    if args.job == "verify":
        return actions.verify(store, **data)
    if args.job == "qa":
        return qa.scan_and_save(store, data)
    raise AssertionError(args.job)


if __name__ == "__main__":
    try:
        args = parser().parse_args()
        output = run(args)
        print(output if isinstance(output, str) else dump(output), end="\n" if isinstance(output, str) else "")
        if args.job == "doctor" and args.require_ready and not output["ready"]:
            sys.exit(1)
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as error:
        print(f"待处理：{error}", file=sys.stderr)
        sys.exit(1)
