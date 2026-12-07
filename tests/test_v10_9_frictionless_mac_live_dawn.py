import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import demo, factory, release
from shared import actions, approvals, audit, delivery, design, facts, goods, pages, qa, rules, state
from shared.storage import now

try:
    from tests.approval_fixture import install_design
    from tests.test_media_quality import install_product_samples, write_png
except ImportError:
    from approval_fixture import install_design
    from test_media_quality import install_product_samples, write_png

ROOT = Path(__file__).resolve().parents[1]


class V109FrictionlessMacLiveDawnTest(unittest.TestCase):
    def test_online_theme_writes_require_a_bound_new_store_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, _, binding_id = self._make_new_live_store(tmp)
            args = factory.parser().parse_args(["theme-ensure-dawn", store.shop])
            with patch.object(factory, "PRIVATE", Path(tmp)), patch.object(factory.subprocess, "run") as cli:
                with self.assertRaisesRegex(ValueError, "绑定"):
                    factory.run(args)
                args.binding_id = binding_id
                saved = store.read("run-state.json")
                store.write("run-state.json", dict(saved, shop_use="existing"))
                with self.assertRaisesRegex(ValueError, "授权整改"):
                    factory.run(args)
                cli.assert_not_called()
                store.write("run-state.json", saved)
                cli.return_value = subprocess.CompletedProcess([], 0, '{"live_is_dawn": true}', "")
                self.assertTrue(factory.run(args)["live_is_dawn"])

    def test_new_store_starts_public_checks_before_any_admin_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = demo.make_shop(Path(tmp), "US")
            demo.install_facts(store, "US")
            run = store.read("run-state.json")
            store.write("run-state.json", dict(run, mode="live", shop_use="new_store"))
            self.assertEqual(state.route(store, menu="  开始建站  ")["next_phase"], "check")
            proof = "evidence/merchant-fixture.txt"
            store.text(proof, "public research")
            store.write("research-report.json", {"result": "review"})
            result = state.phase(store, "check", "done_with_warning", "Codex", evidence=[proof])
            self.assertEqual(result["handoff"]["next_phase"], "connect")
            with self.assertRaisesRegex(ValueError, "绑定"):
                state.route(store, menu="1")

    def test_progress_requires_fresh_qa_after_a_verified_local_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_new_live_store(tmp)
            run = store.read("run-state.json")
            revision = store.read("store-facts.json")["version"]
            verified = {"status": "done_verified", "facts_version": revision, "content_generation": 0}
            run["phases"] = {k: dict(verified) for k in ("qa", "public", "gmc")}
            run["content_generation"] = 1
            store.write("run-state.json", run)
            store.write("qa-public.json", dict(verified, passed=True, completed_at=now()))
            progress = state.progress_map(store)
            self.assertNotIn("✅ 第 6 步", progress["markdown"])
            self.assertNotIn("✅ 第 7 步", progress["markdown"])

    def test_gmc_does_not_guess_return_options_or_round_decimal_fees_to_zero(self):
        fields = {
            "returns.method": "Return in store",
            "returns.conditions": "Opened items in good condition",
        }
        options = delivery._return_setup_choices(fields)
        self.assertIn("Return in store", options["method"])
        self.assertIn("Opened items", options["condition"])
        self.assertIn("核对", options["exchanges"])
        self.assertEqual(delivery._restocking_choice("0.50 USD"), "0.50 USD")
        self.assertIn("分别", delivery._return_label_choice("Merchant provides a prepaid label for defects", "Buyer pays for change-of-mind returns"))
        self.assertIn('data-copy="0"', delivery._render_copy_row("处理时间", 0))

    @unittest.skipIf(sys.platform == "win32", "POSIX Chrome SingletonLock uses symlinks")
    def test_stale_chrome_symlink_can_be_cleaned_without_an_active_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "店铺 [A]"
            profile.mkdir()
            lock = profile / "SingletonLock"
            lock.symlink_to(profile / "no-longer-running")
            module = (ROOT / "scripts/admin-session.mjs").as_uri()
            program = (
                f"import {{ cleanupStaleProfileLocks }} from {json.dumps(module)};"
                "console.log(await cleanupStaleProfileLocks(process.argv[1]));"
            )
            output = subprocess.check_output(["node", "--input-type=module", "-e", program, str(profile)], text=True)
            self.assertEqual(output.strip(), "true")
            self.assertFalse(lock.is_symlink())

    def _make_new_live_store(self, tmp):
        store = demo.make_shop(Path(tmp), "US")
        demo.install_facts(store, "US")
        run = store.read("run-state.json")
        run["mode"] = "live"
        run["shop_use"] = "new_store"
        store.write("run-state.json", run)
        proof = "evidence/proof.txt"
        store.text(proof, "verified evidence")
        binding = state.bind(store, {
            "shop_domain": store.shop,
            "checked_at": now(),
            "evidence": proof,
        })
        return store, proof, binding["id"]

    def test_step1_unknown_registry_due_to_captcha_never_blocks_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, _, _ = self._make_new_live_store(tmp)
            values = facts.confirmed(store.read("store-facts.json"))
            run = store.read("run-state.json")
            # Simulate US Secretary of State portal behind Cloudflare/CAPTCHA: registry=unknown, domain=verified
            store.write("research-report.json", {
                "result": "review",
                "identity": {
                    "primary_domain": run["primary_domain"],
                    "legal_name": values["company.legal_name"],
                    # Intentionally no registration_id scraped from CAPTCHA-gated registry
                },
                "findings": [
                    {"scope": "registry", "result": "unknown"},
                    {"scope": "domain", "result": "verified"},
                ],
            })
            # Must NOT block release/QA/GMC
            rules.require_identity_clear(store)

            # Explicit stop still blocks
            store.write("research-report.json", {
                "result": "stop",
                "identity": {
                    "primary_domain": run["primary_domain"],
                    "legal_name": values["company.legal_name"],
                },
                "findings": [
                    {"scope": "registry", "result": "stop"},
                ],
            })
            with self.assertRaisesRegex(ValueError, "阻断"):
                rules.require_identity_clear(store)

    def test_new_store_direct_live_dawn_allows_live_edits_retina_2x_and_direct_gmc_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, binding_id = self._make_new_live_store(tmp)
            values = facts.confirmed(store.read("store-facts.json"))
            run = store.read("run-state.json")
            store.write("research-report.json", {
                "result": "pass",
                "identity": {
                    "primary_domain": run["primary_domain"],
                    "legal_name": values["company.legal_name"],
                },
                "findings": [
                    {"scope": "registry", "result": "unknown"},
                    {"scope": "domain", "result": "verified"},
                ],
            })

            # 1. Direct live Dawn editing (role="main") is allowed on new_store without draft duplication
            act = actions.prepare(
                store, "theme_live", "live-dawn-999",
                {"role": "main", "section": "before"},
                {"role": "main", "section": "after"},
                "Shopify 在线 Dawn 主题", proof, binding_id=binding_id,
            )
            self.assertEqual(act["status"], "prepared")
            actions.verify(store, act["id"], {"role": "main", "section": "after"}, proof, now(), binding_id=binding_id)

            # 2. Design selection with role="main" AND macOS Retina 2x screenshots (2880px / 780px) passes!
            store.write("design/proposals.json", {"shop_domain": store.shop, "proposals": ["B1", "B2"]})
            install_design(store, proof, "live-dawn-999", "live-snap-1")
            sel = store.read("design/selection.json")
            sel["role"] = "main"
            write_png(store.file("evidence/home-2880.png"), width=2880, height=1600, color=(20, 40, 60))
            write_png(store.file("evidence/home-780.png"), width=780, height=1200, color=(30, 50, 70))
            write_png(store.file("evidence/product-2880.png"), width=2880, height=1400, color=(40, 60, 80))
            write_png(store.file("evidence/product-780.png"), width=780, height=1100, color=(50, 70, 90))
            sel["previews"] = {
                "home_1440": "evidence/home-2880.png",
                "home_390": "evidence/home-780.png",
                "product_1440": "evidence/product-2880.png",
                "product_390": "evidence/product-780.png",
            }
            store.write("design/selection.json", sel)
            rec = approvals.design_record(store, "live-dawn-999")
            self.assertEqual(rec["selection"]["role"], "main")

            # 3. A legacy live_ready approval cannot substitute for an unfinished new-store workflow.
            capture = demo.capture(store, "US", "public")
            capture["mode"] = "live"
            capture["theme_id"] = "live-dawn-999"
            capture["theme_snapshot"] = "live-snap-1"
            capture["unauthenticated_public"] = True
            capture["content_generation"] = store.read("run-state.json")["content_generation"]
            report = qa.scan_and_save(store, capture)
            self.assertTrue(report["passed"], report["issues"])

            state.approve(store, "D", "Codex", proof, 1, "live-dawn-999", purpose="live_ready")
            state.phase(store, "public", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            with self.assertRaisesRegex(ValueError, "全店落地"):
                delivery.export(store)

    def test_existing_untouched_store_can_upgrade_to_new_store_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = demo.make_shop(Path(tmp), "US")
            state.initialize(store, "shop.example", "live", "existing")
            upgraded = state.initialize(store, "shop.example", "live", "new_store")
            self.assertEqual(upgraded["shop_use"], "new_store")

    def test_admin_session_and_theme_cli_node_helpers_and_exports(self):
        admin_script = ROOT / "scripts/admin-session.mjs"
        theme_script = ROOT / "scripts/theme-cli.mjs"
        self.assertTrue(admin_script.is_file())
        self.assertTrue(theme_script.is_file())
        for script in (admin_script, theme_script):
            chk = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, chk.stderr)

        # Test pure logic helpers in both JS modules via node -e
        probe = (
            f"import * as adm from {json.dumps(admin_script.as_uri())};"
            f"import * as thm from {json.dumps(theme_script.as_uri())};"
            "const out = {"
            "  ua: adm.cleanHeadlessUserAgent('Mozilla/5.0 HeadlessChrome/134.0.0.0 Safari/537.36'),"
            "  challengeLogin: adm.isShopifyChallengeUrl('https://accounts.shopify.com/lookup'),"
            "  challengeCaptcha: adm.isShopifyChallengeUrl('https://admin.shopify.com/store/demo/challenge'),"
            "  loggedInOk: adm.isAdminLoggedInUrl('https://admin.shopify.com/store/demo/products', 'demo.myshopify.com'),"
            "  loggedInBlocked: adm.isAdminLoggedInUrl('https://admin.shopify.com/store/demo/challenge', 'demo.myshopify.com'),"
            "  wrongStore: adm.detectWrongStoreInAdminUrl('https://admin.shopify.com/store/other-shop/products', 'demo.myshopify.com'),"
            "  rightStore: adm.detectWrongStoreInAdminUrl('https://admin.shopify.com/store/demo/products', 'demo.myshopify.com'),"
            "  authErr: thm.isAuthOrPermissionError(\"You don't have permission to access this store\"),"
            "  authAlias: thm.authAliasForShop('my-brand-us.myshopify.com'),"
            "  dawnName: thm.isDawnThemeName('Dawn 15.4.1'),"
            "  parsed: thm.parseThemeListJson('warning\\n[{\"id\":123,\"name\":\"Dawn\",\"role\":\"live\"}]'),"
            "};"
            "console.log(JSON.stringify(out));"
        )
        res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        self.assertNotIn("HeadlessChrome", data["ua"])
        self.assertIn("Chrome/134.0.0.0", data["ua"])
        self.assertTrue(data["challengeLogin"])
        self.assertTrue(data["challengeCaptcha"])
        self.assertTrue(data["loggedInOk"])
        self.assertFalse(data["loggedInBlocked"])
        self.assertTrue(data["wrongStore"]["wrongStore"])
        self.assertEqual(data["wrongStore"]["actualHandle"], "other-shop")
        self.assertFalse(data["rightStore"]["wrongStore"])
        self.assertTrue(data["authErr"])
        self.assertEqual(data["authAlias"], "my-brand-us")
        self.assertTrue(data["dawnName"])
        self.assertEqual(data["parsed"], [{"id": "123", "name": "Dawn", "role": "live"}])

        admin_src = admin_script.read_text(encoding="utf-8")
        theme_src = theme_script.read_text(encoding="utf-8")
        self.assertIn("--headless=new", admin_src)
        self.assertIn("ignoreDefaultArgs: ['--enable-automation']", admin_src)
        self.assertIn("ensureAdminSession", admin_src)
        self.assertIn("startAdminDaemon", admin_src)
        self.assertIn("cleanupStaleProfileLocks", admin_src)
        self.assertNotIn("osascript", admin_src)
        self.assertIn("startDaemonAfter && settledLoggedIn", admin_src)
        self.assertIn("--auth-alias", theme_src)
        self.assertIn("--publish", theme_src)
        self.assertIn("input: '\\n'", theme_src)

    def test_mac_path_augmentation_doctor_skills_and_release_bundle(self):
        env = audit.augmented_path_env({"PATH": "/usr/bin:/bin"})
        if sys.platform == "darwin":
            self.assertIn("/opt/homebrew/bin", env["PATH"])

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/factory.py"), "doctor"],
            capture_output=True, text=True, encoding="utf-8", check=True,
        )
        doc = json.loads(proc.stdout)
        version_str = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(doc["version"], version_str)
        self.assertTrue(doc["direct_live_dawn_supported"])
        self.assertTrue(doc["theme_cli_helper"])
        self.assertTrue(doc["admin_session_helper"])

        agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        check_md = (ROOT / ".agents/skills/sf-check/SKILL.md").read_text(encoding="utf-8")
        setup_md = (ROOT / ".agents/skills/sf-setup/SKILL.md").read_text(encoding="utf-8")
        design_md = (ROOT / ".agents/skills/sf-design/SKILL.md").read_text(encoding="utf-8")
        install_sh = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        mac_guide = (ROOT / "docs/MAC-MINI-GUIDE.md").read_text(encoding="utf-8")

        self.assertIn("零命令行 / 零 PowerShell", agents_md)
        self.assertIn("theme-ensure-dawn", agents_md)
        self.assertIn("严禁要求员工手动打开美国/海外政府企业查询网站", agents_md)
        self.assertIn("严禁要求员工自己打开美国/海外政府网站去查询", check_md)
        self.assertIn("admin-ensure", setup_md)
        self.assertIn("theme-ensure-dawn", setup_md)
        self.assertIn("theme-push-live", design_md)
        self.assertIn("严禁让员工手动上传 ZIP", design_md)
        self.assertIn("/opt/homebrew/bin", install_sh)
        self.assertIn("Mac mini M4", mac_guide)

        rel_paths = {p.relative_to(ROOT).as_posix() for p in release.sources()}
        self.assertIn("scripts/theme-cli.mjs", rel_paths)
        self.assertIn("docs/MAC-MINI-GUIDE.md", rel_paths)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / f"v{version_str}.zip"
            with ZipFile(archive, "w") as zf:
                for src_file in release.sources():
                    zf.write(src_file, f"{release.PROJECT_NAME}/{src_file.relative_to(ROOT).as_posix()}")
            with ZipFile(archive) as zf:
                names = set(zf.namelist())
                self.assertIn(f"{release.PROJECT_NAME}/scripts/theme-cli.mjs", names)
                self.assertIn(f"{release.PROJECT_NAME}/docs/MAC-MINI-GUIDE.md", names)
                self.assertEqual(zf.read(f"{release.PROJECT_NAME}/VERSION").decode("utf-8").strip(), version_str)

    def test_payment_icon_matching_shopify_payments_paypal_cards_and_paypal_only(self):
        # 1. Shopify Payments -> cards + shop_pay
        sp_types = design._confirmed_payment_types({
            "payment.enabled_methods": ["Shopify Payments", "Apple Pay"],
            "market.US.payment_methods": ["Shopify Payments", "Apple Pay"],
        })
        self.assertIn("visa", sp_types)
        self.assertIn("master", sp_types)
        self.assertIn("american_express", sp_types)
        self.assertIn("shopify_pay", sp_types)
        self.assertIn("apple_pay", sp_types)
        self.assertNotIn("paypal", sp_types)

        # 2. PayPal + PayPal Credit/Debit Cards -> paypal + cards
        pp_card_types = design._confirmed_payment_types({
            "payment.enabled_methods": ["PayPal", "Credit/Debit Cards via PayPal"],
            "market.US.payment_methods": ["PayPal", "Credit/Debit Cards via PayPal"],
        })
        self.assertIn("paypal", pp_card_types)
        self.assertIn("visa", pp_card_types)
        self.assertIn("master", pp_card_types)

        # 3. PayPal-ONLY -> strictly paypal ONLY, no fabricated card badges in patched footer!
        pp_only_types = design._confirmed_payment_types({
            "payment.enabled_methods": ["PayPal"],
            "market.US.payment_methods": ["PayPal"],
        })
        self.assertEqual(pp_only_types, ["paypal"])
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "sections").mkdir()
            (base / "sections/footer.liquid").write_text(
                "{%- for type in shop.enabled_payment_types -%}{{ type | payment_type_svg_tag }}{%- endfor -%}",
                encoding="utf-8",
            )
            patched_only = design._patch_footer_liquid(base, {"payment.enabled_methods": ["PayPal"], "market.US.payment_methods": ["PayPal"]})
            self.assertIn("assign sf_payment_types = 'paypal' | split: ',' | uniq", patched_only)
            self.assertNotIn("shop.enabled_payment_types", patched_only)

            patched_sp = design._patch_footer_liquid(base, {"payment.enabled_methods": ["Shopify Payments"], "market.US.payment_methods": ["Shopify Payments"]})
            self.assertIn("visa,master,american_express,discover,shopify_pay", patched_sp)

        # 4. Audit plan passes --expect-paypal / --no-cards accurately for PayPal-only store
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_new_live_store(tmp)
            rec = facts.make_record(["PayPal"], "shopify", "confirmed", proof, actor="employee")
            facts.update(store, {
                "payment.enabled_methods": rec,
                "market.US.payment_methods": rec,
            }, 1)
            plan = audit.build_audit_plan(store)
            mkt = plan["markets"][0]
            self.assertTrue(mkt["expect_paypal"])
            self.assertFalse(mkt["expect_cards"])
            self.assertTrue(mkt["no_cards"])
            self.assertIn("--expect-paypal", mkt["command"])
            self.assertIn("--no-cards", mkt["command"])

    def test_native_contact_policy_in_nav_plan_and_faq_guide_without_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_new_live_store(tmp)
            draft = pages.auto_draft(store, "US")
            pol_names = {item["policy_name"] for item in draft["navigation_plan"]["shopify_policies"]}
            self.assertIn("Contact information", pol_names)
            self.assertIn("Shipping policy", pol_names)
            self.assertIn("Refund policy", pol_names)
            self.assertIn("Privacy policy", pol_names)
            self.assertIn("Terms of service", pol_names)

            # faq_guide with faqs (no body text) should NOT fail check_home
            entries = [
                {"role": "hero", "image": "shopify://shop_images/hero.jpg", "links": [{"label": "Shop", "url": "/collections/all"}], "scope_evidence": proof},
                {"role": "collection", "collection": "all", "scope_evidence": proof},
                {"role": "faq_guide", "heading": "Buying Guide", "faqs": [{"question": "Size?", "answer": "Fits standard."}], "scope_evidence": proof},
            ]
            design.check_home(store, entries)

    def test_single_free_standard_shipping_and_auto_announcement_logo_favicon_og(self):
        for origin, market, cur in (("US", "US", "USD"), ("DE", "DE", "EUR"), ("CN", "GB", "GBP")):
            prop = rules.shipping_proposal(origin, market, cur)
            self.assertEqual(prop["rate_name"], "Standard Shipping")
            self.assertTrue(prop["single_rate_only"])
            self.assertEqual(prop["fee_amount"], "0")
            self.assertEqual(prop["shopify_rate_spec"]["amount"], "0")
            self.assertEqual(prop["shopify_rate_spec"]["currency"], cur)
            self.assertTrue(prop["shopify_rate_spec"]["cleanup_extra_rates"])

        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_new_live_store(tmp)
            base = Path(tmp) / "dawn-base"
            (base / "config").mkdir(parents=True)
            (base / "layout").mkdir()
            (base / "sections").mkdir()
            (base / "templates").mkdir()
            (base / "config/settings_schema.json").write_text(json.dumps([{"name": "theme_info", "theme_name": "Dawn", "theme_version": "15.4.1"}]), encoding="utf-8")
            (base / "config/settings_data.json").write_text(json.dumps({"current": {}}), encoding="utf-8")
            (base / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
            (base / "sections/main-product.liquid").write_text("<div>product</div>", encoding="utf-8")
            (base / "sections/footer.liquid").write_text("{%- for type in shop.enabled_payment_types -%}{%- endfor -%}", encoding="utf-8")
            (base / "sections/footer-group.json").write_text(json.dumps({"type": "footer", "sections": {"footer": {"type": "footer", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["footer"]}), encoding="utf-8")
            (base / "sections/header-group.json").write_text(json.dumps({
                "type": "header",
                "sections": {
                    "announcement-bar": {"type": "announcement-bar", "blocks": {"a1": {"type": "announcement", "settings": {"text": "Welcome to our store"}}}, "block_order": ["a1"]},
                    "header": {"type": "header", "settings": {"logo_position": "middle-left", "menu": "main-menu"}},
                },
                "order": ["announcement-bar", "header"],
            }), encoding="utf-8")
            (base / "templates/product.json").write_text(json.dumps({"sections": {"main": {"type": "main-product", "blocks": {"buy": {"type": "buy_buttons"}}, "block_order": ["buy"], "settings": {}}}, "order": ["main"]}), encoding="utf-8")
            (base / "templates/collection.json").write_text(json.dumps({"sections": {"grid": {"type": "main-collection-product-grid", "settings": {}}}, "order": ["grid"]}), encoding="utf-8")
            (base / "templates/search.json").write_text(json.dumps({"sections": {"grid": {"type": "main-search", "settings": {}}}, "order": ["grid"]}), encoding="utf-8")

            blueprint = {
                "shop_domain": store.shop,
                "facts_version": 1,
                "mode": "original",
                "storefront": True,
                "product_gallery": "thumbnail_slider",
                "logo": "shopify://shop_images/brand-logo.png",
                "favicon": "shopify://shop_images/brand-favicon.png",
                "social_sharing_image": "shopify://shop_images/brand-og.jpg",
                "header_menu": "main-menu",
                "visual_system": {
                    "archetype": "flagship_immersive",
                    "paper": "#FFFFFF", "surface": "#F5F5F3", "ink": "#161917",
                    "accent": "#1E3A2F", "on_accent": "#FFFFFF",
                },
                "home": [
                    {"role": "hero", "layout": "full", "heading": "Refined Everyday", "image": "shopify://shop_images/hero.jpg",
                     "background": "#161917", "foreground": "#FFFFFF",
                     "links": [{"label": "Shop All", "url": "/collections/all"}], "scope_evidence": proof},
                    {"role": "collection", "collection": "all", "heading": "Featured", "scope_evidence": proof},
                    {"role": "faq_guide", "heading": "Guide", "faqs": [{"question": "Q", "answer": "A"}], "scope_evidence": proof},
                ],
                "discovery": {"columns_desktop": 4, "columns_mobile": "2", "image_ratio": "square"},
            }
            manifest = design.build(store, base, blueprint)
            self.assertEqual(manifest["purpose"], "live_dawn")
            self.assertEqual(manifest["brand_assets_wired"], {"logo": True, "favicon": True, "social_sharing_image": True})
            settings_out = store.read("dawn-patch/config/settings_data.json")["current"]
            self.assertEqual(settings_out["logo"], "shopify://shop_images/brand-logo.png")
            self.assertEqual(settings_out["favicon"], "shopify://shop_images/brand-favicon.png")
            self.assertEqual(settings_out["share_image"], "shopify://shop_images/brand-og.jpg")
            header_out = store.read("dawn-patch/sections/header-group.json")
            ann_text = header_out["sections"]["announcement-bar"]["blocks"]["a1"]["settings"]["text"]
            self.assertNotIn("Welcome to our store", ann_text)
            self.assertIn("Free Standard Shipping", ann_text)

            # An employee changes fulfillment terms after the previous announcement went live.
            ann_path = base / "sections/header-group.json"
            ann_path.write_text(json.dumps(header_out), encoding="utf-8")
            facts.update(store, {
                "market.US.shipping.fee": facts.make_record({"amount": "5", "currency": "USD"}, "merchant", "confirmed", proof, actor="employee"),
                "market.US.returns.window_days": facts.make_record(14, "merchant", "confirmed", proof, actor="employee"),
            }, 1)
            design.build(store, base, dict(blueprint, facts_version=2))
            header_out = store.read("dawn-patch/sections/header-group.json")
            ann_text = header_out["sections"]["announcement-bar"]["blocks"]["a1"]["settings"]["text"]
            self.assertEqual(ann_text, "14-Day Returns")

        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        self.assertIn("welcome to our store", browser_src)

    def test_employee_chaos_scenarios_webp_logo_version_bump_fake_ip_and_pasted_urls(self):
        # 1. WebP product images (VP8X) parse cleanly without crashing
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, binding_id = self._make_new_live_store(tmp)
            # Minimal valid RIFF WEBP VP8X header for 1200x1200 image
            w_m1 = (1200 - 1).to_bytes(3, "little")
            h_m1 = (1200 - 1).to_bytes(3, "little")
            webp_bytes = b"RIFF" + (26).to_bytes(4, "little") + b"WEBPVP8X" + (10).to_bytes(4, "little") + b"\x00\x00\x00\x00" + w_m1 + h_m1
            webp_path = store.file("media/source-item.webp")
            webp_path.parent.mkdir(parents=True, exist_ok=True)
            webp_path.write_bytes(webp_bytes)
            info = goods.inspect_media(store, "media/source-item.webp")
            self.assertEqual(info["dimensions"], [1200, 1200])

            # 2. Saving brand.logo_asset in Step 4 (bumping facts_version 1 -> 2) MUST NOT invalidate Step 3 completed products!
            fr_store = demo.make_shop(Path(tmp), "FR")
            demo.install_facts(fr_store, "FR")
            fr_proof = "evidence/merchant-fixture.txt"
            install_product_samples(fr_store, ids=("42",))
            version_before = fr_store.read("store-facts.json")["version"]
            sample = goods.require_product_sample(fr_store, "42")
            desired = dict(sample["listing"], media=sample["approved_media"], replace_media=True)
            state.approve(fr_store, "C", "employee", fr_proof, version_before, "sample-1")
            act = actions.prepare(fr_store, "product_content", "42", {"title": "Old", "media": []}, desired, "product", fr_proof)
            actions.verify(fr_store, act["id"], desired, fr_proof, now())
            goods.complete_product(fr_store, {
                "shop_domain": fr_store.shop,
                "facts_version": version_before,
                "product_id": "42",
                "action_id": act["id"],
                "after": desired,
                "variant_evidence": {"v-42": fr_proof},
            })
            # Now bump facts_version by adding brand.logo_asset (Step 4!)
            facts.update(fr_store, {
                "brand.logo_asset": facts.make_record("shopify://shop_images/logo.png", "merchant", "confirmed", fr_proof, actor="employee"),
            }, version_before)
            self.assertEqual(fr_store.read("store-facts.json")["version"], version_before + 1)
            # Step 3 completed product MUST remain valid!
            self.assertEqual(goods.require_catalog_complete(fr_store), ["42"])

        # 3. Clash/Surge Fake-IP 198.18.x.x detected accurately
        self.assertTrue(rules._is_fake_ip_proxy("198.18.0.42"))
        self.assertTrue(rules._is_fake_ip_proxy("198.19.12.1"))
        self.assertFalse(rules._is_fake_ip_proxy("127.0.0.1"))
        self.assertFalse(rules._is_fake_ip_proxy("23.227.38.65"))

        # 4. Early GMC fact risk warnings catch gmail, P.O. Box, and Chinese brand name on US store
        risks = facts.audit_fact_risks({
            "company.support_email": "owner@gmail.com",
            "company.public_contact_address": "P.O. Box 123, Austin, TX 78701",
            "brand.display_name": "测试家居",
            "market.US.language": "en",
        })
        self.assertEqual(len(risks), 3)

        # 5. normalizeShop accepts pasted Shopify admin URLs and full https URLs
        admin_script = ROOT / "scripts/admin-session.mjs"
        theme_script = ROOT / "scripts/theme-cli.mjs"
        probe = (
            f"import * as adm from {json.dumps(admin_script.as_uri())};"
            f"import * as thm from {json.dumps(theme_script.as_uri())};"
            "console.log(JSON.stringify({"
            "  a1: adm.normalizeShop('https://admin.shopify.com/store/my-cool-store/products'),"
            "  a2: adm.normalizeShop('https://MY-COOL-STORE.myshopify.com/admin'),"
            "  t1: thm.normalizeShop('https://admin.shopify.com/store/my-cool-store/themes'),"
            "}));"
        )
        res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
        parsed = json.loads(res.stdout)
        self.assertEqual(parsed["a1"], "my-cool-store.myshopify.com")
        self.assertEqual(parsed["a2"], "my-cool-store.myshopify.com")
        self.assertEqual(parsed["t1"], "my-cool-store.myshopify.com")

    def test_backtracking_from_step5_to_step3_preserves_later_steps_and_no_cascade_invalidation(self):
        """V10.9.5: Going back from Step 5 to fix a Step 3 omission (or saving logo/payment facts)
        must NEVER wipe out or regress already-completed Step 4 / Step 5 progress."""
        from approval_fixture import install_product_samples
        from scripts.demo import install_facts, make_shop
        from test_policy_pages import install_live_policies
        from shared import actions, facts, goods, pages, state
        from shared.storage import now

        with tempfile.TemporaryDirectory() as tmp:
            store = make_shop(Path(tmp), "FR")
            install_facts(store, "FR")
            proof = "evidence/merchant-fixture.txt"
            rec = lambda val: facts.make_record(val, "merchant", "confirmed", proof, actor="employee")
            v1 = store.read("store-facts.json")["version"]

            # Complete Steps 1 -> 5 at facts_version = v1
            store.write("research-report.json", {"result": "pass"})
            state.phase(store, "connect", "done_verified", "Codex", evidence=[proof])
            state.phase(store, "check", "done_verified", "Codex", evidence=[proof])
            state.approve(store, "A", "employee", proof, v1, "facts")
            state.phase(store, "facts", "done_verified", "Codex", evidence=[proof])
            state.phase(store, "setup", "done_verified", "Codex", evidence=[proof])

            # Step 3: 2 products (42 and 43), both completed at v1
            install_product_samples(store, ids=("42", "43"))
            state.approve(store, "C", "employee", proof, v1, "sample-1")
            for pid in ("42", "43"):
                sample = goods.require_product_sample(store, pid)
                desired = dict(sample["listing"], media=sample["approved_media"], replace_media=True)
                act = actions.prepare(store, "product_content", pid, {"title": "Old", "media": []}, desired, "product", proof)
                actions.verify(store, act["id"], desired, proof, now())
                goods.complete_product(store, {
                    "shop_domain": store.shop,
                    "facts_version": v1,
                    "product_id": pid,
                    "action_id": act["id"],
                    "after": desired,
                    "variant_evidence": {f"v-{pid}": proof},
                })
            state.phase(store, "sample", "done_verified", "Codex", evidence=[proof])

            # Step 4: design proposals + selection + Gate B at v1
            store.write("design/proposals.json", {"shop_domain": store.shop, "facts_version": v1, "options": []})
            store.write("design/selection.json", {"shop_domain": store.shop, "facts_version": v1})
            state.approve(store, "B", "employee", proof, v1, "theme-live-1")
            state.phase(store, "design", "done_verified", "Codex", evidence=[proof])

            # Step 5: compile live-grade market policies + mark build done at v1
            run_saved = store.read("run-state.json")
            store.write("run-state.json", dict(run_saved, mode="live"))
            install_live_policies(store, "FR")
            store.write("run-state.json", run_saved)
            state.phase(store, "build", "done_verified", "Codex", evidence=[proof])
            self.assertEqual(state.route(store)["next_phase"], "qa")

            # 1) Adding brand.logo_asset and toggling payment.live_enabled bumps facts_version v1 -> v1+1 -> v1+2
            #    MUST NOT invalidate Steps 1–5 or compiled policies!
            facts.update(store, {
                "brand.logo_asset": rec("shopify://shop_images/luma-logo.png"),
            }, v1)
            facts.update(store, {
                "payment.live_enabled": rec(False),
            }, v1 + 1)
            data_v3 = store.read("store-facts.json")
            self.assertEqual(data_v3["version"], v1 + 2)
            for key in ("check", "facts", "setup", "sample", "design", "build"):
                self.assertTrue(state.current(data_v3, key, v1), f"Phase {key} must stay current after logo/payment update")
            self.assertEqual(state.route(store)["next_phase"], "qa")
            self.assertIn("FR", pages.require_market_policies(store, data_v3))

            # 2) Employee goes back from Step 5/6 to Step 3 (re-opens `sample` as running) to fix product 43
            state.phase(store, "sample", "running", "Codex", next_action="补修商品 43")
            pm = state.progress_map(store)
            self.assertEqual(pm["next_required_phase"], "sample")
            self.assertEqual(pm["preserved_completed_steps"], [4, 5])
            self.assertIn("👉 第 3 步", pm["markdown"])
            self.assertIn("✅ 第 4 步", pm["markdown"])
            self.assertIn("已完成，已保留无需重做", pm["markdown"])
            self.assertIn("✅ 第 5 步", pm["markdown"])

            # Fixing product 43 with an action prepared at v3 against a v1 listing MUST succeed!
            sample43 = goods.require_product_sample(store, "43")
            desired43 = dict(sample43["listing"], media=sample43["approved_media"], replace_media=True)
            act43 = actions.prepare(store, "product_content", "43", {"title": "Old-v2", "media": []}, desired43, "product", proof)
            self.assertEqual(act43["facts_version"], v1 + 2)
            actions.verify(store, act43["id"], desired43, proof, now())
            goods.complete_product(store, {
                "shop_domain": store.shop,
                "facts_version": v1,
                "product_id": "43",
                "action_id": act43["id"],
                "after": desired43,
                "variant_evidence": {"v-43": proof},
            })

            # Mark Step 3 done again -> MUST jump directly back to Step 6 (qa), skipping already-done Steps 4 & 5!
            state.phase(store, "sample", "done_verified", "Codex", evidence=[proof])
            self.assertEqual(state.route(store)["next_phase"], "qa")
            pm_after = state.progress_map(store)
            self.assertEqual(pm_after["next_required_phase"], "qa")
            self.assertEqual(pm_after["preserved_completed_steps"], [])

            # 3) Modifying a genuinely impactful field (company.support_email) ONLY invalidates affected phases
            #    (facts, setup, design, build) while preserving Step 1 (check) and Step 3 (sample)!
            facts.update(store, {
                "company.support_email": rec("help@northbound-gear.example"),
            }, v1 + 2)
            data_v4 = store.read("store-facts.json")
            self.assertTrue(state.current(data_v4, "check", v1))
            self.assertTrue(state.current(data_v4, "sample", v1 + 2))
            self.assertFalse(state.current(data_v4, "setup", v1))
            self.assertFalse(state.current(data_v4, "design", v1))
            self.assertFalse(state.current(data_v4, "build", v1))
            pm_email = state.progress_map(store)
            self.assertEqual(pm_email["next_required_phase"], "facts")
            self.assertEqual(pm_email["preserved_completed_steps"], [3])

    def test_v10_9_6_real_cli_flags_browser_cdn_not_blackholed_and_cdp_bridge(self):
        """V10.9.6: Prevent real-world production crashes on Shopify CLI 4.9.4, live cdn.shopify.com
        DNS blackholing in browser.mjs, and SingletonLock collisions on the warm admin Chrome daemon."""
        theme_src = (ROOT / "scripts/theme-cli.mjs").read_text(encoding="utf-8")
        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        admin_src = (ROOT / "scripts/admin-session.mjs").read_text(encoding="utf-8")

        # 1. `shopify theme pull` has NO `--force` flag in CLI v4; `theme publish` MUST pass `--path stubDir`
        pull_block = theme_src[theme_src.index("export async function pullLiveTheme"):theme_src.index("export function pushLiveTheme")]
        self.assertNotIn("'--force'", pull_block)
        self.assertIn("ensureMinimalThemeStubDir", theme_src)
        self.assertIn("'--path', stubDir", theme_src)

        # 2. Live `audit` and `verify-variants` MUST NOT blackhole cdn.shopify.com via `MAP * ~NOTFOUND`
        self.assertIn("command === 'reference' ? pin : null", browser_src)
        self.assertIn("node_modules', 'playwright', 'index.mjs'", browser_src)
        self.assertIn("--headless=new", browser_src)

        # 3. Warm daemon exposes cdp_url + exec + filechooser upload fallback
        self.assertIn("export async function getAdminCdpUrl", admin_src)
        self.assertIn("export async function execAdminScript", admin_src)
        self.assertIn("waitForEvent('filechooser'", admin_src)

        # 4. Real Node check of ensureMinimalThemeStubDir + exported helpers
        with tempfile.TemporaryDirectory() as tmp:
            probe = (
                f"import * as thm from {json.dumps((ROOT / 'scripts/theme-cli.mjs').as_uri())};"
                f"import * as adm from {json.dumps((ROOT / 'scripts/admin-session.mjs').as_uri())};"
                f"const stub = await thm.ensureMinimalThemeStubDir('real-shop.myshopify.com', {json.dumps(tmp)});"
                "console.log(JSON.stringify({ stub, hasCdp: typeof adm.getAdminCdpUrl === 'function', hasExec: typeof adm.execAdminScript === 'function' }));"
            )
            res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
            parsed = json.loads(res.stdout)
            self.assertTrue(parsed["hasCdp"])
            self.assertTrue(parsed["hasExec"])
            stub = Path(parsed["stub"])
            self.assertTrue((stub / "layout/theme.liquid").is_file())
            self.assertTrue((stub / "config/settings_schema.json").is_file())
            self.assertTrue((stub / "sections").is_dir())

    def test_v10_9_7_keychain_parity_partial_patch_staging_and_dawn16_theme_check(self):
        """V10.9.7: Verify macOS Keychain cookie parity in warm daemon, partial dawn-patch staging,
        Dawn 16.2 UnknownFilter tolerance, bracketed theme list JSON, and Fake-IP proxy resilience."""
        admin_src = (ROOT / "scripts/admin-session.mjs").read_text(encoding="utf-8")
        theme_src = (ROOT / "scripts/theme-cli.mjs").read_text(encoding="utf-8")
        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")

        # 1. Warm daemon matches Playwright's exact macOS mock keychain flags so saved cookies decrypt!
        self.assertIn("'--password-store=basic'", admin_src)
        self.assertIn("'--use-mock-keychain'", admin_src)
        self.assertIn("findNpxPlaywrightEntry", admin_src)
        self.assertIn("findNpxPlaywrightEntry", browser_src)
        self.assertIn("waitForFunction", browser_src)
        self.assertNotIn('button:has-text("Add"),', admin_src)

        # 2. Verify JS pure helpers via real Node execution
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            shop = "stage-test.myshopify.com"
            shop_dir = tmp_path / shop
            base_dir = shop_dir / "dawn-base"
            patch_dir = shop_dir / "dawn-patch"
            for sub in ("assets", "config", "layout", "locales", "sections", "snippets", "templates"):
                (base_dir / sub).mkdir(parents=True, exist_ok=True)
            (base_dir / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
            (base_dir / "config/settings_schema.json").write_text("[]", encoding="utf-8")
            (base_dir / "locales/en.default.json").write_text("{}", encoding="utf-8")
            (patch_dir / "assets").mkdir(parents=True, exist_ok=True)
            (patch_dir / "assets/sf-brand.css").write_text(":root{}", encoding="utf-8")
            (shop_dir / "dawn-patch-manifest.json").write_text(json.dumps({"base_dir": str(base_dir)}), encoding="utf-8")
            fake_npm = tmp_path / "npm path"
            entry = fake_npm / "node_modules/@shopify/cli/bin/run.js"
            entry.parent.mkdir(parents=True)
            entry.touch()

            probe = (
                f"import * as adm from {json.dumps((ROOT / 'scripts/admin-session.mjs').as_uri())};"
                f"import * as thm from {json.dumps((ROOT / 'scripts/theme-cli.mjs').as_uri())};"
                f"import * as brw from {json.dumps((ROOT / 'scripts/browser.mjs').as_uri())};"
                f"const staged = thm.stageThemeForPush({json.dumps(shop)}, {json.dumps(str(patch_dir))}, {{ privateRoot: {json.dumps(str(tmp_path))} }});"
                f"const stagedAgain = thm.stageThemeForPush({json.dumps(shop)}, {json.dumps(str(patch_dir))}, {{ privateRoot: {json.dumps(str(tmp_path))} }});"
                f"const winEntry = thm.windowsShopifyEntry({json.dumps(str(fake_npm))});"
                "const info = {live_theme: {id: '777'}, live_is_dawn: true};"
                "let changedThemeRejected = false;"
                "try { thm.resolveLivePushTarget(info, '776'); } catch (error) { changedThemeRejected = error.message.includes('777'); }"
                "const bracketList = thm.parseThemeListJson('[INFO] CLI notice\\n[{\"id\":777,\"name\":\"Dawn\",\"role\":\"live\"}]');"
                "const fakeOffenses = JSON.stringify(["
                "  { path: staged.pushDir + '/snippets/product-disclosures.liquid', offenses: [{ severity: 'error', check: 'UnknownFilter', message: \"Unknown filter 'applicable_disclosures' used.\", start_row: 12 }] },"
                "  { path: staged.pushDir + '/assets/sf-brand.css', offenses: [{ severity: 'warning', check: 'AssetSizeCSS', message: 'warn', start_row: 1 }] }"
                "]);"
                "const blockedAfterFilter = thm.filterBlockingThemeCheckOffenses(fakeOffenses, staged.pushDir, staged.onlyFiles);"
                "const badPatchOffenses = JSON.stringify(["
                "  { path: staged.pushDir + '/assets/sf-brand.css', offenses: [{ severity: 'error', check: 'LiquidSyntaxError', message: 'bad syntax', start_row: 3 }] }"
                "]);"
                "const blockedBad = thm.filterBlockingThemeCheckOffenses(badPatchOffenses, staged.pushDir, staged.onlyFiles);"
                "const pinFakeIp = await brw.referencePin(new URL('https://example-shop.com/'), {"
                "  lookupFn: async () => [{ address: '198.18.0.42', family: 4 }],"
                "  publicResolveFn: async () => { throw new Error('UDP 53 blocked by Clash TUN'); },"
                "  allowFakeIpFallback: true,"
                "});"
                "let localhostRejected = false;"
                "try { await brw.referencePin(new URL('https://localhost/')); } catch { localhostRejected = true; }"
                "console.log(JSON.stringify({"
                "  settingsVerifyOk: !adm.isShopifyChallengeUrl('https://admin.shopify.com/store/demo/settings/domains/verify'),"
                "  challengeBlocked: adm.isShopifyChallengeUrl('https://admin.shopify.com/store/demo/challenge'),"
                "  staged: staged.staged,"
                "  isolatedStages: staged.pushDir !== stagedAgain.pushDir && thm.isCompleteThemeDir(staged.pushDir),"
                "  winEntry, changedThemeRejected, liveId: thm.resolveLivePushTarget(info, '777'),"
                "  onlyFiles: staged.onlyFiles,"
                "  hasLocalesInStage: thm.isCompleteThemeDir(staged.pushDir),"
                "  bracketList,"
                "  blockedAfterFilter,"
                "  blockedBadLen: blockedBad.length,"
                "  emptyStdoutIsNull: thm.filterBlockingThemeCheckOffenses('', staged.pushDir, staged.onlyFiles) === null,"
                "  pinFakeIp,"
                "  localhostRejected,"
                "}));"
            )
            res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
            data = json.loads(res.stdout)
            self.assertTrue(data["settingsVerifyOk"])
            self.assertTrue(data["challengeBlocked"])
            self.assertTrue(data["staged"])
            self.assertTrue(data["isolatedStages"])
            self.assertTrue(data["changedThemeRejected"])
            self.assertEqual(data["liveId"], "777")
            self.assertEqual(Path(data["winEntry"]), entry)
            self.assertEqual(data["onlyFiles"], ["assets/sf-brand.css"])
            self.assertTrue(data["hasLocalesInStage"])
            self.assertEqual(data["bracketList"], [{"id": "777", "name": "Dawn", "role": "live"}])
            self.assertEqual(data["blockedAfterFilter"], [])
            self.assertEqual(data["blockedBadLen"], 1)
            self.assertTrue(data["emptyStdoutIsNull"])
            self.assertTrue(data["pinFakeIp"]["viaProxy"])
            self.assertTrue(data["localhostRejected"])

    def test_v10_9_7_paypal_only_payment_policy_clean_across_all_7_languages(self):
        """V10.9.7: PayPal-only stores MUST NOT emit card/carte/tarjeta/carta/Kartendaten copy in
        auto-drafted Payment Policy (which previously triggered browser.mjs --no-cards P1 blocker!)."""
        import re
        card_leak_re = re.compile(
            r"\b(?:credit|debit|visa|mastercard|card|carte|kreditkarte|kartendaten|tarjeta|carta|creditcard|kaartgegevens)\b|信用卡|借记卡|\bkart\b",
            re.I,
        )
        lang_markets = [
            ("US", "en-US", "USD"),
            ("FR", "fr-FR", "EUR"),
            ("DE", "de-DE", "EUR"),
            ("PL", "pl-PL", "PLN"),
            ("ES", "es-ES", "EUR"),
            ("IT", "it-IT", "EUR"),
            ("NL", "nl-NL", "EUR"),
        ]
        for country, lang, cur in lang_markets:
            with tempfile.TemporaryDirectory() as tmp:
                store = demo.make_shop(Path(tmp), "US")
                demo.install_facts(store, "US")
                proof = "evidence/merchant-fixture.txt"
                rec = lambda val: facts.make_record(val, "shopify", "confirmed", proof, actor="employee")
                v = store.read("store-facts.json")["version"]
                updates = {
                    "payment.enabled_methods": rec(["PayPal"]),
                    f"market.{country}.language": rec(lang),
                    f"market.{country}.currency": rec(cur),
                    f"market.{country}.payment_methods": rec(["PayPal"]),
                    f"market.{country}.shipping.origin_country": rec("CN"),
                    f"market.{country}.shipping.carriers": rec(["YunExpress"]),
                    f"market.{country}.shipping.handling_days": rec([1, 2]),
                    f"market.{country}.shipping.transit_days": rec([7, 14]),
                    f"market.{country}.shipping.business_days": rec(["Mon", "Tue", "Wed", "Thu", "Fri"]),
                    f"market.{country}.shipping.cutoff": rec({"time": "14:00", "timezone": "UTC"}),
                    f"market.{country}.shipping.fee": rec({"amount": "0", "currency": cur}),
                    f"market.{country}.shipping.duties": rec("DDP included"),
                    f"market.{country}.returns.window_days": rec(30),
                    f"market.{country}.returns.starts_from": rec("Delivery"),
                    f"market.{country}.returns.method": rec("By mail"),
                    f"market.{country}.returns.shipping_payer": rec("Customer for remorse; seller for defective"),
                    f"market.{country}.returns.conditions": rec("Unused in original packaging"),
                    f"market.{country}.returns.exclusions": rec("Final sale"),
                    f"market.{country}.returns.refund_timeline": rec("5 business days"),
                    f"market.{country}.returns.refund_method": rec("Original payment method"),
                }
                facts.update(store, updates, v)
                draft = pages.auto_draft(store, country)
                pay_html = draft["pages"]["payment"]["body_html"]
                pay_text = re.sub(r"<[^>]+>", " ", pay_html)
                self.assertIn("PayPal", pay_text)
                self.assertIsNone(
                    card_leak_re.search(pay_text),
                    f"PayPal-only {country} ({lang}) Payment Policy leaked card words: {pay_text}",
                )

    def test_v10_9_7_new_store_3_gate_route_delivery_address_parser_and_jpeg_trailer(self):
        """V10.9.7: Verify 3-gate (A/C/B) new_store routing skips publish & exports GMC without D,
        5-part US Suite address parsing, pasted shop URL normalization, and JPEG trailing bytes."""
        from scripts import factory as factory_cli
        # 1. Pasted admin URL normalization in factory.py
        self.assertEqual(
            factory_cli._normalize_shop_arg("https://admin.shopify.com/store/luma-home/products"),
            "luma-home.myshopify.com",
        )
        self.assertEqual(
            factory_cli._normalize_shop_arg("https://LUMA-HOME.myshopify.com/admin/themes"),
            "luma-home.myshopify.com",
        )

        # 2. Address parser handles 5-part US Suite/Ste addresses & 3-part US addresses cleanly
        us5 = delivery._split_address_hint("30 N Gould St, Ste R, Sheridan, WY 82801, United States")
        self.assertEqual(us5["street"], "30 N Gould St")
        self.assertEqual(us5["street2"], "Ste R")
        self.assertEqual(us5["city"], "Sheridan")
        self.assertEqual(us5["state"], "WY")
        self.assertEqual(us5["postal_code"], "82801")
        self.assertEqual(us5["country"], "United States")

        us3 = delivery._split_address_hint("1209 Orange St, Wilmington, DE 19801")
        self.assertEqual(us3["city"], "Wilmington")
        self.assertEqual(us3["state"], "DE")
        self.assertEqual(us3["postal_code"], "19801")

        pl3 = delivery._split_address_hint("ul. Marszałkowska 1, 00-001 Warszawa, Poland")
        self.assertEqual(pl3["postal_code"], "00-001")
        self.assertEqual(pl3["city"], "Warszawa")

        # 3. JPEG with trailing null padding bytes after EOI (\xff\xd9\x00\x00) parses cleanly
        minimal_jpg = (
            b"\xff\xd8"
            b"\xff\xc0\x00\x0b\x08\x03\x20\x04\xb0\x01\x01\x11\x00"  # 1200x800 SOF0
            b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x00"
            b"\xff\xd9\x00\x00"  # trailing padding after EOI
        )
        size, _ = goods._binary_image(minimal_jpg)
        self.assertEqual(size, (1200, 800))

        # 4. New store live Dawn skips `publish` in route() and exports GMC with only A/C/B (no D!)
        with tempfile.TemporaryDirectory() as tmp:
            store = demo.make_shop(Path(tmp), "FR")
            demo.install_facts(store, "FR")
            run = store.read("run-state.json")
            run["mode"] = "live"
            run["shop_use"] = "new_store"
            store.write("run-state.json", run)
            proof = "evidence/merchant-fixture.txt"
            binding = state.bind(store, {"shop_domain": store.shop, "checked_at": now(), "evidence": proof})
            binding_id = binding["id"]
            values = facts.confirmed(store.read("store-facts.json"))
            v1 = store.read("store-facts.json")["version"]
            store.write("research-report.json", {
                "result": "pass",
                "identity": {"primary_domain": run["primary_domain"], "legal_name": values["company.legal_name"]},
                "findings": [{"scope": "registry", "result": "verified"}, {"scope": "domain", "result": "verified"}],
                "account_entity_notes": [{"scope": "shopify_account_entity", "entity_name": "Secret CN Co Ltd"}],
            })
            # Verify audit._auto_forbidden_terms extracts account_entity_notes!
            forbidden = audit._auto_forbidden_terms(store, values["company.legal_name"])
            self.assertIn("Secret CN Co Ltd", forbidden)

            # Complete all phases up to qa on new_store
            state.phase(store, "connect", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            state.phase(store, "check", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            state.approve(store, "A", "employee", proof, v1, "facts")
            state.phase(store, "facts", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            setup_proof = "evidence/setup-readback.txt"
            store.text(setup_proof, "Fixture readback of public contacts and the single free rate in Shopify.")
            actions.setup_plan(store, {
                "shop_domain": store.shop, "evidence": setup_proof,
                "admin_check": {"shop_domain": store.shop, "checked_at": now(), "evidence": setup_proof},
                "contacts": {field: values[key] for field, key in actions.CONTACT_FIELDS.items()},
                "markets": actions.standard_shipping(values),
            }, binding_id)
            state.phase(store, "setup", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)

            install_product_samples(store, ids=("42",))
            store.write("goods/sample-selection.json", {
                "shop_domain": store.shop, "facts_version": v1,
                "selection_id": "sample-1", "product_ids": ["42"],
            })
            state.approve(store, "C", "employee", proof, v1, "sample-1")
            sample = goods.require_product_sample(store, "42")
            desired = dict(sample["listing"], media=sample["approved_media"], replace_media=True)
            act = actions.prepare(store, "product_content", "42", {"title": "Old", "media": []}, desired, "product", proof, binding_id=binding_id)
            actions.verify(store, act["id"], desired, proof, now(), binding_id=binding_id)
            goods.complete_product(store, {
                "shop_domain": store.shop, "facts_version": v1, "product_id": "42",
                "action_id": act["id"], "after": desired, "variant_evidence": {"v-42": proof},
            })
            state.phase(store, "sample", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)

            store.write("design/proposals.json", {"shop_domain": store.shop, "proposals": ["B1", "B2"]})
            install_design(store, proof, "live-dawn-888", "live-snap-888")
            sel = store.read("design/selection.json")
            sel["role"] = "main"
            store.write("design/selection.json", sel)
            state.approve(store, "B", "employee", proof, v1, "live-dawn-888")
            state.phase(store, "design", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)

            pages.auto_draft(store, "FR", evidence_ref=proof)
            state.phase(store, "build", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)

            from html import unescape
            import re as _re
            capture = demo.capture(store, "FR", "public")
            capture["mode"] = "live"
            capture["theme_id"] = "live-dawn-888"
            capture["theme_snapshot"] = "live-snap-888"
            capture["unauthenticated_public"] = True
            capture["content_generation"] = store.read("run-state.json")["content_generation"]
            # Align demo fixture variant ID to installed product sample variant v-42
            capture["catalog"]["FR"]["variants"] = ["v-42"]
            for offer in capture["offers"]:
                offer["variant_id"] = "v-42"
            for chk in capture["checks"]:
                if "result_variant_id" in chk:
                    chk["result_variant_id"] = "v-42"
            # Match rendered auto_draft policy visible text into capture pages
            rendered_pages = store.read("pages/FR.json")["pages"]
            to_visible = lambda html_str: unescape(_re.sub(r"<[^>]+>", " ", html_str))
            for row in capture["pages"]:
                if row["page"] in rendered_pages:
                    row["raw"] = to_visible(rendered_pages[row["page"]]["body_html"])
            existing_pg_keys = {(r["page"], r["market"]) for r in capture["pages"]}
            base_pg = dict(capture["pages"][0])
            for extra_key in ("legal", "withdrawal"):
                if extra_key in rendered_pages and (extra_key, "FR") not in existing_pg_keys:
                    capture["pages"].append(dict(
                        base_pg,
                        page=extra_key,
                        url=f"https://{run['primary_domain']}{rendered_pages[extra_key]['path']}",
                        location=f"https://{run['primary_domain']}{rendered_pages[extra_key]['path']}",
                        raw=to_visible(rendered_pages[extra_key]["body_html"]),
                    ))
            report = qa.scan_and_save(store, capture)
            self.assertTrue(report["passed"], report["issues"])

            res_qa = state.phase(store, "qa", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            # MUST jump directly to `public` (skipping redundant `publish`!)
            self.assertEqual(res_qa["handoff"]["next_phase"], "public")
            state.phase(store, "public", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            waiting = actions.prepare(store, "pages", "FR:returns", {"title": "Old"}, {"title": "New"},
                                      "Policies", proof, binding_id=binding_id)
            with self.assertRaisesRegex(ValueError, "读回"):
                delivery.export(store)
            actions.verify(store, waiting["id"], {"title": "Old"}, proof, now(), abandon=True, binding_id=binding_id)
            # Export GMC directly with ONLY A / C / B approvals (NO D gate required!)
            out_dir = delivery.export(store)
            self.assertTrue((out_dir / "GMC_一键复制填写卡.html").is_file())
            state.phase(store, "gmc", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
            self.assertIn("✅ 第 7 步", state.progress_map(store)["markdown"])

    def test_first_time_login_skips_headless_uses_clean_chrome_stops_on_429_and_hardens_store2(self):
        """Regression for Store #2 stall bugs:
        1. Brand-new or unsettled store profile skips headless pre-flight and launches clean native Chrome
           with ZERO automation warning flags.
        2. Existing settled or legacy Store #1 profiles keep silent headless reuse.
        3. HTTP 429 rate-limit stops auto-retry immediately across admin-session, theme-cli, and browser.mjs.
        4. theme-cli strips --auth-alias on isolated profile reuse and cleans failed temp sessions.
        5. state.initialize upgrades default existing->new_store cleanly after read-only Step 1 check.
        """
        admin_src = (ROOT / "scripts/admin-session.mjs").read_text(encoding="utf-8")
        theme_src = (ROOT / "scripts/theme-cli.mjs").read_text(encoding="utf-8")
        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        factory_src = (ROOT / "scripts/factory.py").read_text(encoding="utf-8")

        self.assertIn("hasSavedProfileSession", admin_src)
        self.assertIn("buildInteractiveBrowserArgs", admin_src)
        self.assertIn("isRateLimitSignal", admin_src)
        self.assertIn("stopped_on_rate_limit", admin_src)
        self.assertIn("direct_first_time_login", admin_src)
        self.assertIn("Browser.close", admin_src)
        self.assertIn("lockfile", admin_src)
        self.assertNotIn("'--disable-infobars'", admin_src)
        self.assertIn("isRateLimitError", theme_src)
        self.assertIn("rate_limited: rateLimited", browser_src)
        self.assertIn("timeout=admin_timeout", factory_src)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Store 2: brand-new empty profile -> hasSavedProfileSession MUST be false
            shop2 = "store-two-new.myshopify.com"
            # Store 2b: failed/unsettled login with empty Cookies file -> MUST be false
            shop2b = "store-two-unsettled.myshopify.com"
            p2b = tmp_path / shop2b / ".chrome-profile"
            (p2b / "Default" / "Network").mkdir(parents=True)
            (p2b / "Default" / "Network" / "Cookies").write_bytes(b"SQLite format 3\x00")
            (p2b / ".session-meta.json").write_text(json.dumps({"channel": "chrome", "session_settled": False}), encoding="utf-8")
            # Store 1a: settled login -> MUST be true
            shop1a = "store-one-settled.myshopify.com"
            p1a = tmp_path / shop1a / ".chrome-profile"
            (p1a / "Default").mkdir(parents=True)
            (p1a / "Default" / "Cookies").write_bytes(b"SQLite format 3\x00")
            (p1a / ".session-meta.json").write_text(json.dumps({"channel": "chrome", "session_settled": True}), encoding="utf-8")
            # Store 1b: legacy v11.1.0 profile (no session_settled key) with Cookies + UA -> MUST be true
            shop1b = "store-one-legacy.myshopify.com"
            p1b = tmp_path / shop1b / ".chrome-profile"
            (p1b / "Default").mkdir(parents=True)
            (p1b / "Default" / "Cookies").write_bytes(b"SQLite format 3\x00")
            (p1b / ".session-meta.json").write_text(json.dumps({"channel": "chrome", "user_agent": "Mozilla/5.0 Chrome/136.0.0.0"}), encoding="utf-8")
            # Store 1c: legacy profile whose last status evidence explicitly recorded logged_in=false -> MUST be false
            shop1c = "store-one-legacy-failed.myshopify.com"
            p1c = tmp_path / shop1c / ".chrome-profile"
            (p1c / "Default").mkdir(parents=True)
            (p1c / "Default" / "Cookies").write_bytes(b"SQLite format 3\x00")
            (p1c / ".session-meta.json").write_text(json.dumps({"channel": "chrome", "user_agent": "Mozilla/5.0 Chrome/136.0.0.0"}), encoding="utf-8")
            (tmp_path / shop1c / "evidence").mkdir(parents=True)
            (tmp_path / shop1c / "evidence" / "admin-session-status.json").write_text(json.dumps({"logged_in": False}), encoding="utf-8")

            probe = (
                f"import * as adm from {json.dumps((ROOT / 'scripts/admin-session.mjs').as_uri())};"
                f"import * as thm from {json.dumps((ROOT / 'scripts/theme-cli.mjs').as_uri())};"
                f"const root = {json.dumps(str(tmp_path))};"
                "const macArgs = adm.buildInteractiveBrowserArgs('/tmp/p', 9222, 'https://admin.shopify.com/store/demo', { platform: 'darwin' });"
                "const winArgs = adm.buildInteractiveBrowserArgs('C:\\\\p', 9222, 'https://admin.shopify.com/store/demo', { platform: 'win32' });"
                "const calls = [];"
                "const fakeRun = (argv, opts) => {"
                "  calls.push({ argv, profileDir: opts.profileDir || '' });"
                "  if (opts.profileDir) return { status: 0, stdout: '[]', stderr: '', error: '' };"
                "  return { status: 1, stdout: '', stderr: 'Run `shopify auth login` first.', error: '' };"
                "};"
                "const recovered = thm.runShopifyWithAuthRecovery(['theme', 'list', '--store', 'shop2.myshopify.com', '--json', '--auth-alias', 'shop2'], { shop: 'shop2.myshopify.com', privateRoot: root, privateEntry: '/fake/run.js' }, fakeRun);"
                "const reused = thm.runShopifyWithAuthRecovery(['theme', 'list', '--store', 'shop2.myshopify.com', '--json', '--auth-alias', 'shop2'], { shop: 'shop2.myshopify.com', privateRoot: root, privateEntry: '/fake/run.js' }, fakeRun);"
                "const rateLimitedCalls = [];"
                "const rateLimitedRun = (argv) => { rateLimitedCalls.push(argv); return { status: 1, stdout: '', stderr: 'HTTP 429 Too Many Requests', error: '' }; };"
                "const rl = thm.runShopifyWithAuthRecovery(['theme', 'list', '--store', 'shop3.myshopify.com', '--json'], { shop: 'shop3.myshopify.com', privateRoot: root, privateEntry: '/fake/run.js' }, rateLimitedRun);"
                "console.log(JSON.stringify({"
                f"  savedNew: await adm.hasSavedProfileSession({json.dumps(shop2)}, root),"
                f"  savedUnsettled: await adm.hasSavedProfileSession({json.dumps(shop2b)}, root),"
                f"  savedSettled: await adm.hasSavedProfileSession({json.dumps(shop1a)}, root),"
                f"  savedLegacy: await adm.hasSavedProfileSession({json.dumps(shop1b)}, root),"
                f"  savedLegacyFailed: await adm.hasSavedProfileSession({json.dumps(shop1c)}, root),"
                "  macArgs, winArgs,"
                "  rlStatus: adm.isRateLimitSignal({ status: 429 }),"
                "  rlTitle: adm.isRateLimitSignal({ title: '429 Too Many Requests' }),"
                "  rlNormal: adm.isRateLimitSignal({ status: 200, title: 'Shopify Admin', text: 'Home Orders Products' }),"
                "  googleOauthChallenge: adm.isShopifyChallengeUrl('https://accounts.google.com/o/oauth2/v2/auth'),"
                "  storePickerChallenge: adm.isShopifyChallengeUrl('https://admin.shopify.com/'),"
                "  themeAuthLoginMatch: thm.isAuthOrPermissionError('Run `shopify auth login` first.'),"
                "  theme429NotAuth: !thm.isAuthOrPermissionError('HTTP 429 Too Many Requests') && thm.isRateLimitError('HTTP 429 Too Many Requests'),"
                "  recoveredOk: recovered.status === 0 && recovered.auth_recovered === true,"
                "  reusedOk: reused.status === 0 && reused.auth_recovered === false,"
                "  reusedHadAuthAlias: calls.at(-1).argv.includes('--auth-alias'),"
                "  rateLimitStoppedWithoutRetry: rl.status === 1 && rateLimitedCalls.length === 1,"
                "}));"
            )
            res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
            data = json.loads(res.stdout)
            self.assertFalse(data["savedNew"])
            self.assertFalse(data["savedUnsettled"])
            self.assertTrue(data["savedSettled"])
            self.assertTrue(data["savedLegacy"])
            self.assertFalse(data["savedLegacyFailed"])
            for forbidden_flag in (
                "--enable-automation",
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars",
                "--unsafely-disable-devtools-self-xss-warnings",
            ):
                self.assertNotIn(forbidden_flag, data["macArgs"])
                self.assertNotIn(forbidden_flag, data["winArgs"])
            self.assertIn("--password-store=basic", data["macArgs"])
            self.assertIn("--use-mock-keychain", data["macArgs"])
            self.assertNotIn("--password-store=basic", data["winArgs"])
            self.assertNotIn("--use-mock-keychain", data["winArgs"])
            self.assertTrue(data["rlStatus"])
            self.assertTrue(data["rlTitle"])
            self.assertFalse(data["rlNormal"])
            self.assertTrue(data["googleOauthChallenge"])
            self.assertTrue(data["storePickerChallenge"])
            self.assertTrue(data["themeAuthLoginMatch"])
            self.assertTrue(data["theme429NotAuth"])
            self.assertTrue(data["recoveredOk"])
            self.assertTrue(data["reusedOk"])
            self.assertFalse(data["reusedHadAuthAlias"])
            self.assertTrue(data["rateLimitStoppedWithoutRetry"])

            # Verify state.initialize smoothly upgrades default existing -> new_store after read-only Step 1 check
            store2 = demo.make_shop(tmp_path, "US")
            state.initialize(store2, "shop-two.example", "live")
            proof2 = "evidence/check.txt"
            store2.text(proof2, "entity ok")
            store2.write("research-report.json", {"result": "pass"})
            state.phase(store2, "check", "done_verified", "Codex", evidence=[proof2])
            upgraded = state.initialize(store2, "shop-two.example", "live", "new_store")
            self.assertEqual(upgraded["shop_use"], "new_store")
            # Once an approval exists, changing shop_use must still be rejected
            state.approve(store2, "A", "employee", proof2, store2.read("store-facts.json")["version"], "facts")
            with self.assertRaisesRegex(ValueError, "另一店铺用途"):
                state.initialize(store2, "shop-two.example", "live", "existing")

    def test_mac_multistore_daemon_reaper_isolated_cli_oauth_and_dawn_cache(self):
        """Verify simultaneous multi-store builds on Mac/Windows:
        1. reapCompletedStoreDaemons ONLY stops genuinely completed (Step 7 done + idle) or >12h abandoned
           daemons, NEVER disrupting active/in-progress stores or locked stores.
        2. shopify-cli-profile.cjs routes `open https://accounts.shopify.com/...` directly to that store's
           own isolated Chrome profile (never the shared default browser).
        3. theme-cli.mjs caches official Dawn locally in `.dawn-cache` so Store #2/#3/#4/#5 avoid GitHub stalls.
        4. admin-session.mjs includes macOS anti-throttling flags and exact `ps` path matching.
        """
        admin_src = (ROOT / "scripts/admin-session.mjs").read_text(encoding="utf-8")
        factory_src = (ROOT / "scripts/factory.py").read_text(encoding="utf-8")
        self.assertIn("--disable-background-timer-throttling", admin_src)
        self.assertIn("--disable-renderer-backgrounding", admin_src)
        self.assertIn("pruneStaleBlankDaemonTabs", admin_src)
        self.assertIn("reapCompletedStoreDaemons", admin_src)
        self.assertIn("daemon-stop", factory_src)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            now_ms = 1_800_000_000_000

            def make_store_daemon(shop, *, completed=False, idle_ms=0, locked=False):
                sdir = tmp_path / shop
                pdir = sdir / ".chrome-profile"
                pdir.mkdir(parents=True, exist_ok=True)
                phases = (
                    {"public": {"status": "done_verified"}, "gmc": {"status": "done_verified"}}
                    if completed else {"setup": {"status": "done_verified"}, "sample": {"status": "running"}}
                )
                (sdir / "run-state.json").write_text(json.dumps({"shop_domain": shop, "phases": phases}), encoding="utf-8")
                iso_ts = __import__("datetime").datetime.fromtimestamp((now_ms - idle_ms) / 1000, __import__("datetime").timezone.utc).isoformat()
                # Use current Python process PID so processAlive(info.pid) returns true safely!
                (pdir / ".daemon.json").write_text(json.dumps({
                    "shop_domain": shop, "pid": __import__("os").getpid(), "port": 59999,
                    "started_at": iso_ts, "last_activity_at": iso_ts,
                }), encoding="utf-8")
                if locked:
                    (sdir / ".admin-startup-lock").mkdir(exist_ok=True)

            make_store_daemon("in-progress-a.myshopify.com", completed=False, idle_ms=20 * 60 * 1000)
            make_store_daemon("completed-b.myshopify.com", completed=True, idle_ms=10 * 60 * 1000)
            make_store_daemon("completed-grace-c.myshopify.com", completed=True, idle_ms=60 * 1000)
            make_store_daemon("completed-locked-d.myshopify.com", completed=True, idle_ms=30 * 60 * 1000, locked=True)
            make_store_daemon("abandoned-e.myshopify.com", completed=False, idle_ms=15 * 60 * 60 * 1000)
            make_store_daemon("current-f.myshopify.com", completed=True, idle_ms=60 * 60 * 1000)

            # Prepare a valid fake Dawn source dir to test local `.dawn-cache` reuse
            dawn_src = tmp_path / "upstream-dawn"
            for sub in ("layout", "locales", "config", ".git"):
                (dawn_src / sub).mkdir(parents=True, exist_ok=True)
            (dawn_src / "layout" / "theme.liquid").write_text("<html></html>", encoding="utf-8")
            (dawn_src / "config" / "settings_schema.json").write_text("[]", encoding="utf-8")
            (dawn_src / "locales" / "en.default.json").write_text("{}", encoding="utf-8")
            (dawn_src / ".git" / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")
            dawn_dest = tmp_path / "store3.myshopify.com" / "dawn-source"

            probe = (
                f"import * as adm from {json.dumps((ROOT / 'scripts/admin-session.mjs').as_uri())};"
                f"import * as thm from {json.dumps((ROOT / 'scripts/theme-cli.mjs').as_uri())};"
                f"const root = {json.dumps(str(tmp_path))};"
                "const stoppedCalls = [];"
                f"const reaped = await adm.reapCompletedStoreDaemons({{ excludeShop: 'current-f.myshopify.com', privateRoot: root, nowMs: {now_ms}, stopFn: async (s) => {{ stoppedCalls.push(s); }} }});"
                f"const cached = thm.saveDawnToCache({json.dumps(str(dawn_src))}, root);"
                f"const populated = thm.populateDawnFromCache({json.dumps(str(dawn_dest))}, root);"
                "console.log(JSON.stringify({ reaped, stoppedCalls, cached, populated }));"
            )
            res = subprocess.run(["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True)
            data = json.loads(res.stdout)
            self.assertEqual(sorted(data["stoppedCalls"]), ["abandoned-e.myshopify.com", "completed-b.myshopify.com"])
            skipped_map = {item["shop"]: item["reason"] for item in data["reaped"]["skipped"]}
            self.assertEqual(skipped_map["in-progress-a.myshopify.com"], "in_progress")
            self.assertEqual(skipped_map["completed-grace-c.myshopify.com"], "completed_in_grace_window")
            self.assertEqual(skipped_map["completed-locked-d.myshopify.com"], "active_lock")
            self.assertEqual(skipped_map["current-f.myshopify.com"], "current_store")
            self.assertTrue(data["cached"])
            self.assertTrue(data["populated"])
            self.assertTrue((dawn_dest / "layout" / "theme.liquid").is_file())
            self.assertFalse((dawn_dest / ".git").exists())

            # Test shopify-cli-profile.cjs routes `open https://accounts.shopify.com/...` to store's isolated Chrome!
            if sys.platform != "win32":
                fake_chrome = tmp_path / "fake-chrome.sh"
                capture_file = tmp_path / "captured-args.txt"
                fake_chrome.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {json.dumps(str(capture_file))}\n", encoding="utf-8")
                fake_chrome.chmod(0o755)
                shop_profile = tmp_path / "shop3.myshopify.com" / ".chrome-profile"
                meta_file = tmp_path / "auth-meta.json"
                env = dict(__import__("os").environ)
                env.update({
                    "SHOPIFYAI_THEME_PROFILE_DIR": str(tmp_path / "cli-prof"),
                    "SHOPIFYAI_AUTH_BROWSER_BIN": str(fake_chrome),
                    "SHOPIFYAI_AUTH_PROFILE_DIR": str(shop_profile),
                    "SHOPIFYAI_AUTH_META_FILE": str(meta_file),
                    "SHOPIFYAI_AUTH_DEBUG_PORT": "45678",
                })
                cli_probe = (
                    "import { spawn } from 'node:child_process';"
                    "const c = spawn('open', ['https://accounts.shopify.com/activate-with-code?device_code%5Buser_code%5D=TEST-1234']);"
                    "await new Promise((r) => c.on('close', r));"
                )
                subprocess.run(
                    ["node", "--require", str(ROOT / "scripts/shopify-cli-profile.cjs"), "--input-type=module", "-e", cli_probe],
                    cwd=ROOT, env=env, check=True, timeout=10,
                )
                captured = capture_file.read_text(encoding="utf-8").splitlines()
                self.assertIn(f"--user-data-dir={shop_profile}", captured)
                self.assertIn("--remote-debugging-port=45678", captured)
                self.assertIn("--password-store=basic", captured)
                self.assertIn("--use-mock-keychain", captured)
                self.assertIn("https://accounts.shopify.com/activate-with-code?device_code%5Buser_code%5D=TEST-1234", captured)
                self.assertNotIn("--enable-automation", captured)
                self.assertNotIn("--disable-blink-features=AutomationControlled", captured)
                self.assertTrue(meta_file.is_file())


if __name__ == "__main__":
    unittest.main()
