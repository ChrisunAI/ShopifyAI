#!/usr/bin/env python3
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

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
        "propose-shipping": ["origin", "market", "currency"],
        "category-profile": ["category"],
        "product-attrs": ["category"],
        "listing-review": ["shop", "input"], "product-complete": ["shop", "input"],
        "catalog-check": ["shop"], "catalog-status": ["shop"], "goods": ["shop", "input"],
        "media-plan": ["shop"], "media-gallery": ["shop"],
        "media-review": ["shop", "input"], "media-inspect": ["shop", "file"],
        "admin-status": ["shop"], "admin-login": ["shop"],
        "design-proposals": ["shop", "input"], "reference": ["shop", "input", "mode"],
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
            cmd.add_argument("--purpose", choices=["publish", "existing_public"], default="publish")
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
        if job == "admin-login":
            cmd.add_argument("--timeout", type=int, default=300)
        if job == "blog-check":
            cmd.add_argument("--allow-single", action="store_true")
    return top


def _read_version():
    vfile = ROOT / "VERSION"
    return vfile.read_text(encoding="utf-8").strip() if vfile.is_file() else "unknown"


def _tool_version(binary, args=("--version",), timeout=10):
    path = shutil.which(binary)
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
            timeout=timeout,
        )
        lines = [line.strip() for line in (result.stdout or result.stderr or "").splitlines() if line.strip()]
        info.update(verified=result.returncode == 0, version=lines[0] if lines else "")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return info


def capabilities():
    shopify = _tool_version("shopify", ("version",))
    node = _tool_version("node", ("-v",))
    pw_entry = audit.find_playwright_entry()
    chrome_channel = audit.detect_system_browser_channel()
    return dict(
        version=_read_version(),
        root=str(ROOT),
        os=platform.system(),
        python=sys.version.split()[0],
        lock_backend=LOCK_BACKEND,
        shopify_cli={"found": shopify["found"], "verified": shopify["verified"], "version": shopify["version"]},
        git=bool(shutil.which("git")),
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
    issues = []
    warnings = []
    if sys.version_info < (3, 10):
        issues.append(f"Python 版本过低（当前 {caps['python']}），需 3.10+")
    if not caps["node"]:
        issues.append("未检测到 Node.js，请安装 Node.js 20 LTS 或运行 scripts/install.ps1（Windows）")
    if not caps["playwright"]["ready"]:
        issues.append("未检测到 Playwright 或可用浏览器，请运行 npm install --no-save --no-package-lock playwright（可自动复用本机 Chrome/Edge，无需额外安装 WSL）")
    if not caps["shopify_cli"]["found"]:
        issues.append("未检测到 Shopify CLI，请运行 npm install -g @shopify/cli")
    if missing_skills:
        issues.append("工程 Skill 目录不完整，缺少：" + ", ".join(missing_skills))
    if running_in_wsl:
        warnings.append("检测到当前在 WSL/Ubuntu 中运行：V10.7+ 已支持原生 Windows 直接运行，建议切回原生 Windows PowerShell 执行（本机已装的 WSL 无需卸载，也不会冲突）")
    if legacy_portable_runtime:
        warnings.append("检测到旧版便携环境目录 output/shopifyai-runtime：请勿再激活它，建议删除该旧目录并直接使用原生 Windows Python")
    return dict(
        ready=not issues,
        version=caps["version"],
        os=caps["os"],
        native_windows_supported=True,
        wsl_required=False,
        headless_background_mode=True,
        admin_session_helper=(ROOT / "scripts/admin-session.mjs").is_file(),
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
    if args.job == "category-profile":
        return design.category_profile(args.category)
    if args.job == "product-attrs":
        return goods.recommend_product_attributes(
            args.category, title=args.title, brand=args.brand,
            market=args.market, sequence=args.sequence, variant_label=args.variant,
        )
    store = Store(PRIVATE, args.shop)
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
        return str(delivery.export(store))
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
    if args.job in {"admin-status", "admin-login"}:
        admin_script = ROOT / "scripts/admin-session.mjs"
        subcmd = "status" if args.job == "admin-status" else "login"
        cmd = ["node", str(admin_script), subcmd, args.shop]
        if args.job == "admin-login":
            cmd.extend(["--timeout", str(args.timeout)])
        env = dict(os.environ)
        pw_entry = audit.find_playwright_entry()
        if pw_entry:
            env["FACTORY_PLAYWRIGHT"] = pw_entry
        chrome_channel = audit.detect_system_browser_channel()
        if chrome_channel and not env.get("FACTORY_CHROME_CHANNEL"):
            env["FACTORY_CHROME_CHANNEL"] = chrome_channel
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        if proc.returncode != 0:
            raise ValueError((proc.stderr or proc.stdout or "后台静默会话调用失败").strip())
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
    if args.job == "update-facts":
        return facts.update(store, data, args.revision)
    if args.job == "phase":
        return state.phase(store, args.phase, args.status, args.actor, **data)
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
        output = run(parser().parse_args())
        print(output if isinstance(output, str) else dump(output), end="\n" if isinstance(output, str) else "")
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as error:
        print(f"待处理：{error}", file=sys.stderr)
        sys.exit(1)
