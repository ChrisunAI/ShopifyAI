"""Automatic multi-market storefront audit planner and runner.

Reads enabled markets, storefront domains, market subfolder paths (e.g. /fr-fr),
legal entity name, payment methods, and backend registration exclusion terms directly
from store-facts.json / pages/*.json so employees never have to remember market URLs
or technical CLI flags.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from . import facts
from .storage import now

ROOT = Path(__file__).resolve().parents[1]
BROWSER_MJS = ROOT / "scripts/browser.mjs"

CARD_METHOD_RE = re.compile(
    r"visa|master|amex|american express|discover|credit|debit|card|shopify payments?|stripe|carte|kreditkarte|tarjeta|carta|creditcard|信用卡|借记卡",
    re.I,
)
PAYPAL_METHOD_RE = re.compile(r"\bpaypal\b|贝宝", re.I)


def _normalize_market_path(raw):
    text = str(raw or "").strip()
    if text in {"", "/"}:
        return ""
    if not text.startswith("/"):
        text = "/" + text
    return text.rstrip("/").lower()


def _confirmed_payment_list(confirmed_values, market):
    methods = list(confirmed_values.get(f"market.{market}.payment_methods") or [])
    if not methods:
        methods = list(confirmed_values.get("payment.enabled_methods") or [])
    return [str(item).strip() for item in methods if str(item).strip()]


def _detect_expect_cards(confirmed_values, market):
    return any(CARD_METHOD_RE.search(item) for item in _confirmed_payment_list(confirmed_values, market))


def _detect_expect_paypal(confirmed_values, market):
    return any(PAYPAL_METHOD_RE.search(item) for item in _confirmed_payment_list(confirmed_values, market))


def _auto_forbidden_terms(store, entity_name, extra_terms=None):
    terms = []
    for item in extra_terms or []:
        t = str(item or "").strip()
        if t:
            terms.append(t)
    if store.file("research-report.json").exists():
        report = store.read("research-report.json")
        for key in ("account_entity_name", "shopify_account_entity", "backend_entity_name"):
            val = str(report.get(key) or "").strip()
            if val and val.lower() != str(entity_name or "").lower():
                terms.append(val)
        for note in report.get("account_entity_notes") or []:
            if isinstance(note, dict):
                for key in ("entity_name", "legal_name", "account_entity_name"):
                    val = str(note.get(key) or "").strip()
                    if val and val.lower() != str(entity_name or "").lower():
                        terms.append(val)
    if store.file("goods-plan.json").exists():
        try:
            plan = store.read("goods-plan.json")
            confirmed_brand = ""
            if store.file("store-facts.json").exists():
                confirmed_brand = str(facts.confirmed(store.read("store-facts.json")).get("brand.display_name") or "").strip().lower()
            for prod in plan.get("products", []):
                for fb in prod.get("forbidden_brands", []) or []:
                    val = str(fb or "").strip()
                    if val and val.lower() != confirmed_brand:
                        terms.append(val)
                sv = str(prod.get("source_vendor") or "").strip()
                if sv and confirmed_brand and sv.lower() != confirmed_brand:
                    terms.append(sv)
        except (ValueError, KeyError, OSError):
            pass
    seen = set()
    unique = []
    for t in terms:
        low = t.lower()
        if low not in seen:
            seen.add(low)
            unique.append(t)
    return unique


def augmented_path_env(base_env=None):
    """Ensure macOS Apple Silicon (Mac mini M4 /opt/homebrew/bin) and common Node tool paths are in PATH."""
    env = dict(os.environ if base_env is None else base_env)
    if sys.platform == "darwin":
        home = Path.home()
        extras = [
            "/opt/homebrew/bin",
            "/opt/homebrew/sbin",
            "/usr/local/bin",
            str(home / ".volta/bin"),
            str(home / ".fnm/current/bin"),
            str(home / ".npm-global/bin"),
        ]
        nvm_versions = home / ".nvm/versions/node"
        if nvm_versions.is_dir():
            for ver_dir in sorted(nvm_versions.iterdir(), reverse=True):
                bin_dir = ver_dir / "bin"
                if bin_dir.is_dir():
                    extras.append(str(bin_dir))
                    break
        existing = [p for p in env.get("PATH", "").split(os.pathsep) if p]
        merged = []
        for entry in extras + existing:
            if entry and entry not in merged:
                merged.append(entry)
        env["PATH"] = os.pathsep.join(merged)
    return env


def which_tool(binary, env=None):
    effective_env = augmented_path_env(env)
    return shutil.which(binary, path=effective_env.get("PATH"))


def detect_system_browser_channel():
    """Detect locally installed Google Chrome or Microsoft Edge for Playwright channel fallback."""
    explicit = os.environ.get("FACTORY_CHROME_CHANNEL", "").strip()
    if explicit:
        return explicit
    if sys.platform == "win32":
        program_files = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for base in program_files:
            if base and (Path(base) / "Google/Chrome/Application/chrome.exe").is_file():
                return "chrome"
        for base in program_files:
            if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").is_file():
                return "msedge"
    elif sys.platform == "darwin":
        if Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").is_file():
            return "chrome"
        if Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge").is_file():
            return "msedge"
    else:
        for cmd in ("google-chrome", "google-chrome-stable"):
            if shutil.which(cmd):
                return "chrome"
        for cmd in ("microsoft-edge", "microsoft-edge-stable"):
            if shutil.which(cmd):
                return "msedge"
    return ""


def _playwright_candidates():
    candidates = []
    seen = set()

    def add(path_like):
        if not path_like:
            return
        p = Path(path_like)
        if p.is_file():
            key = str(p.resolve())
            if key not in seen:
                seen.add(key)
                candidates.append(key)

    env_pw = os.environ.get("FACTORY_PLAYWRIGHT", "").strip()
    if env_pw:
        add(env_pw)

    for pkg in ("playwright", "playwright-core"):
        add(ROOT / "node_modules" / pkg / "index.mjs")

    for raw_dir in os.environ.get("NODE_PATH", "").split(os.pathsep):
        raw_dir = raw_dir.strip()
        if raw_dir:
            for pkg in ("playwright", "playwright-core"):
                add(Path(raw_dir) / pkg / "index.mjs")

    search_roots = [
        Path.home() / ".npm/_npx",
        Path.home() / "AppData/Local/npm-cache/_npx",
    ]
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        search_roots.append(Path(local_app_data) / "npm-cache/_npx")
    for npx_dir in search_roots:
        if npx_dir.is_dir():
            for pkg in ("playwright", "playwright-core"):
                for match in sorted(npx_dir.glob(f"*/node_modules/{pkg}/index.mjs")):
                    add(match)

    app_data = os.environ.get("APPDATA", "").strip()
    if app_data:
        for pkg in ("playwright", "playwright-core"):
            add(Path(app_data) / "npm/node_modules" / pkg / "index.mjs")

    npm_bin = which_tool("npm")
    if npm_bin:
        try:
            res = subprocess.run(
                [npm_bin, "root", "-g"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=augmented_path_env(),
                timeout=8,
            )
            if res.returncode == 0:
                groot = res.stdout.strip()
                if groot:
                    for pkg in ("playwright", "playwright-core"):
                        add(Path(groot) / pkg / "index.mjs")
        except (OSError, subprocess.TimeoutExpired):
            pass

    return candidates


def find_playwright_entry():
    node_bin = which_tool("node")
    if not node_bin:
        return ""
    system_channel = detect_system_browser_channel()
    fallback_candidate = ""
    env = augmented_path_env()
    for candidate in _playwright_candidates():
        probe = (
            f"import fs from 'node:fs'; const pw = await import({json.dumps(Path(candidate).as_uri())});"
            "if (!pw.chromium) process.exit(3);"
            "let exe = ''; try { exe = pw.chromium.executablePath() || ''; } catch {}"
            "process.exit(exe && fs.existsSync(exe) ? 0 : 2);"
        )
        try:
            res = subprocess.run(
                [node_bin, "--input-type=module", "-e", probe],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if res.returncode == 0:
            return candidate
        if res.returncode == 2 and system_channel and not fallback_candidate:
            fallback_candidate = candidate
    return fallback_candidate


def build_audit_plan(
    store,
    *,
    preview_theme_id="",
    base_url="",
    market="",
    password="",
    forbidden_terms=None,
    use_myshopify=False,
):
    """Build exact per-market audit targets from confirmed store facts and page drafts."""
    run_state = store.read("run-state.json")
    fact_data = store.read("store-facts.json")
    confirmed = facts.confirmed(fact_data)
    entity_name = str(confirmed.get("company.legal_name") or "").strip()
    forbidden = _auto_forbidden_terms(store, entity_name, forbidden_terms)

    if market:
        markets = [market.upper()]
    else:
        markets = facts.market_countries(confirmed)
        if not markets:
            markets = ["DEFAULT"]

    explicit_origin = ""
    if base_url:
        parsed = urlparse(base_url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"无效的巡检基础网址：{base_url}")
        explicit_origin = f"{parsed.scheme}://{parsed.netloc}"

    targets = []
    for code in markets:
        market_path = ""
        if code != "DEFAULT":
            market_path = _normalize_market_path(confirmed.get(f"market.{code}.market_path", ""))
            if not market_path and store.file(f"pages/{code}.json").exists():
                draft = store.read(f"pages/{code}.json")
                market_path = _normalize_market_path(draft.get("market_path", ""))

        if explicit_origin:
            origin = explicit_origin
        else:
            host = (
                store.shop
                if use_myshopify
                else str(confirmed.get(f"market.{code}.storefront_domain") or run_state["primary_domain"]).strip()
            )
            origin = f"https://{host}"

        entry_url = f"{origin}{market_path or '/'}"
        if preview_theme_id:
            sep = "&" if "?" in entry_url else "?"
            entry_url = f"{entry_url}{sep}preview_theme_id={preview_theme_id}"

        language = str(confirmed.get(f"market.{code}.language") or confirmed.get("shop.language") or "").lower()
        allow_cjk = language.startswith("zh")
        payment_list = _confirmed_payment_list(confirmed, code)
        expect_cards = _detect_expect_cards(confirmed, code)
        expect_paypal = _detect_expect_paypal(confirmed, code)
        no_cards = bool(payment_list) and not expect_cards
        rel_out = f"evidence/audit/{code.lower()}"
        out_dir = store.path / rel_out

        cmd = ["node", str(BROWSER_MJS), "audit", entry_url, str(out_dir)]
        if password:
            cmd.extend(["--password", password])
        if forbidden:
            cmd.extend(["--forbidden", ",".join(forbidden)])
        if entity_name:
            cmd.extend(["--entity", entity_name])
        if expect_cards:
            cmd.append("--expect-cards")
        if expect_paypal:
            cmd.append("--expect-paypal")
        if no_cards:
            cmd.append("--no-cards")
        if allow_cjk:
            cmd.append("--allow-cjk")

        targets.append(
            {
                "market": code,
                "language": language,
                "expected_market": market_path or "default",
                "expected_market_path": market_path,
                "entry_url": entry_url,
                "entity_name": entity_name,
                "forbidden_terms": forbidden,
                "expect_cards": expect_cards,
                "expect_paypal": expect_paypal,
                "no_cards": no_cards,
                "allow_cjk": allow_cjk,
                "output_rel": rel_out,
                "output_dir": str(out_dir),
                "command": cmd,
            }
        )

    return {
        "shop_domain": store.shop,
        "primary_domain": run_state["primary_domain"],
        "facts_version": fact_data["version"],
        "preview_theme_id": str(preview_theme_id or ""),
        "markets": targets,
    }


def render_multi_market_summary(summary):
    lines = [
        f"# {summary['shop_domain']} 全市场自动巡检总报告",
        "",
        f"- **巡检时间**：{summary['checked_at']}",
        f"- **目标市场总数**：{summary['markets_total']}（已完整验证：{summary['markets_verified']} / 未通过或存在跳回：{summary['markets_total'] - summary['markets_verified']}）",
        f"- **全市场总体结果**：{'✅ 全部通过' if summary['passed'] else '❌ 存在未验证页面或 P0/P1 阻断项'}",
        "",
        "## 各市场实际检查对照表",
        "",
        "| 市场 | 目标路径 | 首页实际打开网址 | 首页状态 | 页面验证 | 商品页验证 | P0/P1/P2 | 详细报告 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in summary["markets"]:
        home_status = "✅ 已验证" if item["home_verified"] else "❌ 未验证"
        counts = f"{item['p0_count']} / {item['p1_count']} / {item['p2_count']}"
        lines.append(
            f"| `{item['market']}` | `{item['expected_market']}` | {item['actual_home_url']} | {home_status} | "
            f"{item['pages_verified']}/{item['pages_total']}（未验证 {item['pages_unverified']}） | "
            f"{item['products_verified']}/{item['products_total']}（未验证 {item['products_unverified']}） | "
            f"{counts} | `{item['report_md']}` |"
        )
    lines.append("")
    if summary.get("uncovered_alternate_markets"):
        lines.extend(
            [
                "## ⚠️ 网站额外发现但未纳入巡检的市场入口",
                "",
                "系统在页面中检测到以下在线市场入口，尚未配置在店铺事实库中，请确认是否需要补录并一并巡检：",
                "",
            ]
        )
        for alt in summary["uncovered_alternate_markets"]:
            lines.append(f"- `{alt['market_prefix'] or 'default'}` → {alt['url']}（来源：{alt['source']}）")
        lines.append("")
    if summary.get("blocking_issues"):
        lines.extend(["## 阻断问题汇总（P0 / P1）", ""])
        for iss in summary["blocking_issues"]:
            lines.append(f"- **[{iss['severity']}]** `{iss['market']}` / `{iss['area']}`：{iss['reason']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def run_store_audit(
    store,
    *,
    preview_theme_id="",
    base_url="",
    market="",
    password="",
    forbidden_terms=None,
    use_myshopify=False,
    local_fixture=False,
):
    """Automatically run browser.mjs audit for EVERY configured market and write a unified Chinese report."""
    plan = build_audit_plan(
        store,
        preview_theme_id=preview_theme_id,
        base_url=base_url,
        market=market,
        password=password,
        forbidden_terms=forbidden_terms,
        use_myshopify=use_myshopify,
    )
    pw_entry = find_playwright_entry()
    env = augmented_path_env()
    if pw_entry:
        env["FACTORY_PLAYWRIGHT"] = pw_entry

    audited_entries = []
    blocking_issues = []
    audited_prefixes = set()
    detected_alternates = []

    for target in plan["markets"]:
        Path(target["output_dir"]).mkdir(parents=True, exist_ok=True)
        if local_fixture:
            runner = (
                f"import {{ chromium, auditStorefront }} from {json.dumps(BROWSER_MJS.as_uri())};"
                "const browser = await chromium();"
                "try {"
                f"  await auditStorefront(browser, {json.dumps(target['entry_url'])}, {json.dumps(target['output_dir'])}, {{"
                f"    password: {json.dumps(password)},"
                f"    forbiddenTerms: {json.dumps(target['forbidden_terms'])},"
                f"    entityName: {json.dumps(target['entity_name'])},"
                f"    allowCjk: {json.dumps(target['allow_cjk'])},"
                f"    expectCards: {json.dumps(target['expect_cards'])},"
                f"    expectPayPal: {json.dumps(target['expect_paypal'])},"
                f"    noCards: {json.dumps(target['no_cards'])},"
                "    localFixture: true,"
                "  });"
                "} finally { await browser.close(); }"
            )
            proc = subprocess.run(
                [which_tool("node", env) or "node", "--input-type=module", "-e", runner],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        else:
            cmd = list(target["command"])
            if cmd and cmd[0] == "node":
                cmd[0] = which_tool("node", env) or "node"
            proc = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

        if proc.returncode != 0:
            raise RuntimeError(
                f"市场 {target['market']} 自动巡检失败（{target['entry_url']}）：\n{proc.stderr.strip() or proc.stdout.strip()}"
            )

        report_json_path = Path(target["output_dir"]) / "storefront-audit.json"
        report = json.loads(report_json_path.read_text(encoding="utf-8"))
        ms = report.get("market_summary", {})
        issues = report.get("issues", [])
        p0 = [i for i in issues if i.get("severity") == "P0"]
        p1 = [i for i in issues if i.get("severity") == "P1"]
        p2 = [i for i in issues if i.get("severity") == "P2"]
        for iss in p0 + p1:
            blocking_issues.append({"market": target["market"], **iss})

        audited_prefixes.add(target["expected_market_path"])
        for alt in report.get("detected_alternate_markets", []):
            detected_alternates.append(alt)

        market_verified = (
            bool(ms.get("home_verified"))
            and ms.get("pages_unverified", 0) == 0
            and ms.get("products_unverified", 0) == 0
        )
        audited_entries.append(
            {
                "market": target["market"],
                "expected_market": report.get("expected_market", target["expected_market"]),
                "entry_url": target["entry_url"],
                "actual_home_url": report.get("actual_home_url", target["entry_url"]),
                "actual_home_market": report.get("actual_home_market", target["expected_market"]),
                "home_html_lang": report.get("home_html_lang", ""),
                "home_verified": bool(ms.get("home_verified")),
                "market_fully_verified": market_verified,
                "pages_total": ms.get("pages_total", len(report.get("pages", []))),
                "pages_verified": ms.get("pages_verified", 0),
                "pages_unverified": ms.get("pages_unverified", 0),
                "products_total": ms.get("products_total", len(report.get("products", []))),
                "products_verified": ms.get("products_verified", 0),
                "products_unverified": ms.get("products_unverified", 0),
                "unverified_items": ms.get("unverified_items", []),
                "p0_count": len(p0),
                "p1_count": len(p1),
                "p2_count": len(p2),
                "report_json": f"{target['output_rel']}/storefront-audit.json",
                "report_md": f"{target['output_rel']}/storefront-audit.md",
            }
        )

    # Check if the live storefront exposes alternate markets that were NOT audited in this run
    uncovered = []
    seen_alt = set()
    for alt in detected_alternates:
        prefix = _normalize_market_path(alt.get("market_prefix", ""))
        key = (alt.get("url", ""), prefix)
        if key in seen_alt:
            continue
        seen_alt.add(key)
        if not market and prefix not in audited_prefixes:
            uncovered.append({"market_prefix": prefix, "url": alt.get("url", ""), "source": alt.get("source", "")})
            blocking_issues.append(
                {
                    "market": "MULTI_MARKET",
                    "severity": "P1",
                    "area": prefix or "default",
                    "reason": f"站点页面暴露了未纳入本次自动巡检的在线市场入口 {alt.get('url', '')}（前缀：{prefix or 'default'}），请核对并补跑该市场巡检",
                }
            )

    markets_verified = sum(1 for item in audited_entries if item["market_fully_verified"])
    all_markets_verified = bool(audited_entries) and markets_verified == len(audited_entries) and not uncovered
    summary = {
        "shop_domain": store.shop,
        "facts_version": plan["facts_version"],
        "checked_at": now(),
        "markets_total": len(audited_entries),
        "markets_verified": markets_verified,
        "all_markets_verified": all_markets_verified,
        "passed": all_markets_verified and len(blocking_issues) == 0,
        "markets": audited_entries,
        "uncovered_alternate_markets": uncovered,
        "blocking_issues": blocking_issues,
        "summary_json": "evidence/audit/audit-summary.json",
        "summary_md": "evidence/audit/AUDIT-SUMMARY.md",
    }
    store.write("evidence/audit/audit-summary.json", summary)
    store.text("evidence/audit/AUDIT-SUMMARY.md", render_multi_market_summary(summary))
    return summary
