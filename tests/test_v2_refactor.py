import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import design, facts, goods, pages, qa, rules, state
from shared.storage import dump, now
from test_media_quality import write_png


class V2RefactorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = demo.make_shop(Path(temp.name), "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def test_shopify_account_entity_does_not_block_operating_entity(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        values = facts.confirmed(self.store.read("store-facts.json"))
        queries = rules.research_queries("US", "KY", "corporation", [], "US", "home",
                                         values["company.legal_name"], values["company.registration_id"],
                                         run["primary_domain"], "DemoBrand")
        self.assertIn("brand_trademark", {q["scope"] for q in queries})
        stamp = now()
        findings = [
            dict(scope="registry", url="https://sos.ky.example/1", authority="KY SOS", checked_at=stamp,
                 confidence="high", finding="Active", action="keep", gmc_impact="verified", result="verified"),
            dict(scope="domain", url="https://admin.shopify.com/store/x/settings/domains", authority="Admin",
                 checked_at=stamp, confidence="high", finding="Connected", action="keep", gmc_impact="ok", result="verified"),
            dict(scope="operator_sites", url="https://search.example/", authority="Public", checked_at=stamp,
                 confidence="high", finding="0 other sites", action="keep", gmc_impact="ok", result="verified"),
            dict(scope="domain_safety", url="https://transparencyreport.google.com/safe-browsing/search",
                 authority="Google", checked_at=stamp, confidence="high", finding="Clean", action="keep", gmc_impact="ok", result="verified"),
            dict(scope="domain_history", url="https://rdap.example/domain", authority="RDAP", checked_at=stamp,
                 confidence="high", finding="New domain", action="keep", gmc_impact="ok", result="verified"),
            dict(scope="shopify_account_entity", url="https://admin.shopify.com/store/x/settings/general",
                 authority="Admin", checked_at=stamp, confidence="high",
                 finding="后台注册主体为国内公司，对外经营与 GMC 使用美国肯塔基主体", action="前台防泄露即可",
                 gmc_impact="不阻断", result="info"),
        ]
        identity = dict(primary_domain=run["primary_domain"], legal_name=values["company.legal_name"],
                        registration_id=values["company.registration_id"])
        report = rules.source_report(queries, findings, [], identity)
        self.assertEqual(report["result"], "pass")
        self.assertEqual(len(report["account_entity_notes"]), 1)
        self.store.write("research-report.json", report)
        rules.require_identity_clear(self.store)

    def test_qa_blocks_backend_registration_entity_and_cjk_leak_in_live_mode(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        capture = demo.capture(self.store, "US", "draft")
        capture["mode"] = "live"
        capture["forbidden_registration_terms"] = ["太原市某测试商贸有限公司"]
        capture["pages"][0]["raw"] = "About us operated by 太原市某测试商贸有限公司."
        report = qa.compare(self.store, capture)
        reasons = [item["reason"] for item in report["issues"]]
        self.assertIn("前台页面意外泄露了 Shopify 后台注册主体或私人资料", reasons)
        self.assertIn("非中文市场页面发现中文残留文字或未本地化内容", reasons)

    def test_goods_media_blocks_chinese_watermark_and_temp_filename_and_supports_category_benchmark(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        src = "media/curtain-orig.png"
        bad = "media/curtain-test.png"
        clean = "media/curtain-clean.png"
        for f, col in ((src, (40, 40, 40)), (bad, (50, 50, 50)), (clean, (60, 60, 60))):
            write_png(self.store.file(f), color=col)
        goods.catalog(self.store, dict(shop_domain=self.store.shop, facts_version=1,
            inventory_evidence=self.proof, inventory_count=1,
            products=[dict(product_id="101", sku="DV-101", title="Blackout Curtain", category="window-coverings",
                           variant_ids=["v1"], source_images=[dict(file=src, view="front", variant_id="v1",
                           source_kind="supplier_photo", rights_evidence=self.proof)])]))
        # Temp -test filename rejected in live mode
        with self.assertRaisesRegex(ValueError, "临时测试标记"):
            goods.review_media(self.store, dict(shop_domain=self.store.shop, facts_version=1, product_id="101",
                images=[dict(file=bad, source=src, variant_id="v1", view="front", operation="composite",
                             alt="Blackout curtain", comparison_evidence=self.proof,
                             checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True))]))
        # Missing no_foreign_text fails review -> keep_original
        res = goods.review_media(self.store, dict(shop_domain=self.store.shop, facts_version=1, product_id="101",
            images=[dict(file=clean, source=src, variant_id="v1", view="front", operation="composite",
                         alt="Blackout curtain", comparison_evidence=self.proof,
                         checks=dict(shape=True, color=True, details=True, quantity=True, view=True, crop=True,
                                     no_foreign_text=False, no_watermark=True))]))
        self.assertEqual(res["images"][0]["status"], "keep_original")
        # Category-level Amazon Top-1000 standard works without ASIN scraping
        bench = goods.listing_benchmark(self.store, dict(
            key_selling_points=["No-drill install", "True room darkening", "Clear sizing guide"],
            application="Use bullet highlights, sizing specs, and mounting guide.",
        ))
        self.assertEqual(bench["mode"], "category")

    def test_design_proposals_and_modern_dawn_sections(self):
        options = [
            dict(id=f"option-{i}", name=f"Direction {i}", style_summary="Editorial warm",
                 typography="Georgia + System Sans", logo_concept="Minimal wordmark",
                 palette=dict(paper="#faf8f3", ink="#1e2320", accent="#1f3328", on_accent="#ffffff"),
                 modules=[
                     dict(role="hero", title="Hero Banner", purpose="Main value prop", image_plan="ImageGen bedroom hero banner"),
                     dict(role="value_bar", title="Trust Bar", purpose="Shipping & returns"),
                     dict(role="collection", title="Best Sellers", purpose="Featured products"),
                     dict(role="faq_guide", title="Sizing & FAQ", purpose="Measurement guide", image_plan="ImageGen measuring visual"),
                 ])
            for i in (1, 2)
        ]
        saved = design.propose_designs(self.store, dict(shop_domain=self.store.shop, facts_version=1,
                                                        dawn_detected=True, options=options))
        self.assertEqual(len(saved["options"]), 2)
        # Build full modern Dawn 2.0 patch with hero, value_bar, collection, compare, faq_guide
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for name in ("config", "sections", "layout", "templates"):
                (base / name).mkdir()
            (base / "config/settings_schema.json").write_text(dump([dict(name="theme_info", theme_name="Dawn", theme_version="15.4.1")]), encoding="utf-8")
            (base / "sections/main-product.liquid").touch()
            (base / "sections/footer-group.json").write_text(dump(dict(name="Footer", type="footer", sections=dict(footer=dict(type="footer")), order=["footer"])), encoding="utf-8")
            (base / "layout/theme.liquid").write_text("<head></head>", encoding="utf-8")
            (base / "templates/product.json").write_text(dump(dict(sections=dict(main=dict(type="main-product")), order=["main"])), encoding="utf-8")
            (base / "templates/collection.json").write_text(dump(dict(sections=dict(main=dict(type="main-collection-product-grid")), order=["main"])), encoding="utf-8")
            (base / "templates/search.json").write_text(dump(dict(sections=dict(main=dict(type="main-search")), order=["main"])), encoding="utf-8")
            blueprint = dict(
                shop_domain=self.store.shop, facts_version=1, mode="original", storefront=True,
                visual_system=dict(paper="#faf8f3", ink="#1e2320", accent="#1f3328", on_accent="#ffffff",
                                   heading_font="editorial-serif", body_font="system-sans", spacing="generous", button_shape="soft"),
                discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
                home=[
                    dict(role="hero", layout="split", eyebrow="No-Drill Comfort", heading="Darker rooms.",
                         body="Block light cleanly without tools.", background="#1f3328", foreground="#f8f5ec",
                         cta_background="#f5ead3", cta_foreground="#1e2a23",
                         image="shopify://shop_images/hero-banner.png", image_rights_ref=self.proof, scope_evidence=self.proof,
                         links=[dict(label="Shop now", url="/collections/all")]),
                    dict(role="value_bar", scope_evidence=self.proof, items=[
                        dict(label="No-drill setup", subtext="Installs in minutes"),
                        dict(label="Free U.S. shipping", url="/pages/shipping-policy"),
                        dict(label="30-day returns", url="/pages/return-refund-policy"),
                    ]),
                    dict(role="collection", heading="Best Sellers", collection="all", columns=3, scope_evidence=self.proof),
                    dict(role="compare", heading="Compare Styles", scope_evidence=self.proof, cards=[
                        dict(tag="Best for bedrooms", heading="Hook-and-Loop Curtain", product="hook-and-loop",
                             body="Soft fabric panel.", link_label="View curtain", url="/products/hook-and-loop"),
                        dict(tag="Best for travel", heading="Portable Curtain", product="portable-curtain",
                             body="Cut-to-fit coverage.", link_label="View portable", url="/products/portable-curtain"),
                    ]),
                    dict(role="faq_guide", heading="Measure Before You Order", body="Measure full window width and height.",
                         cta_label="Contact support", cta_url="/pages/contact", scope_evidence=self.proof,
                         faqs=[dict(question="Do I need a drill?", answer="No drill required.")]),
                ],
                product_gallery="thumbnail",
            )
            manifest = design.build(self.store, base, blueprint)
            self.assertIn("sections/sf-hero.liquid", manifest["files"])
            self.assertIn("sections/sf-value-bar.liquid", manifest["files"])
            self.assertIn("sections/sf-compare-grid.liquid", manifest["files"])
            self.assertIn("sections/sf-faq-guide.liquid", manifest["files"])
            self.assertIn("assets/sf-sections.css", manifest["files"])
            index = self.store.read("dawn-patch/templates/index.json")
            self.assertEqual([s["type"] for s in index["sections"].values()],
                             ["sf-hero", "sf-value-bar", "featured-collection", "sf-compare-grid", "sf-faq-guide"])

    def test_sync_snapshot_writes_summary_with_dawn_detection(self):
        snap = state.sync_snapshot(self.store, dict(active_theme="Horizon", draft_themes=["Dawn"],
                                                    has_dawn=True, products=["p1", "p2"],
                                                    pages=["about-us", "contact", "payment-policy"],
                                                    menus=["main-menu", "footer"]))
        self.assertTrue(snap["has_dawn"])
        summary = self.store.file("status-summary.md").read_text(encoding="utf-8")
        self.assertIn("已安装 Dawn：是", summary)
        self.assertIn("main-menu", summary)

    def test_progress_map_blocks_skipping_to_publish_and_reset_preserves_check(self):
        state.phase(self.store, "check", "done_verified", "Codex", evidence=[self.proof])
        self.store.write("research-report.json", {"result": "pass"})
        # Simulate stale old run that had publish=running without sample/design/qa completed
        state.phase(self.store, "publish", "running", "Codex", next_action="stale publish")
        pm = state.progress_map(self.store)
        self.assertEqual(pm["next_required_phase"], "connect")
        self.assertIn("✅ 第 1 步", pm["markdown"])
        self.assertIn("👉 第 2 步", pm["markdown"])
        res = state.reset_workflow(self.store, keep_check=True)
        self.assertTrue(res["kept_check"])
        self.assertEqual(list(self.store.read("run-state.json")["phases"].keys()), ["check"])
        self.assertEqual(res["progress"]["next_required_phase"], "connect")

    def test_default_image_rights_and_multi_variant_gallery_without_deadlock(self):
        """6 color variants (6 main shots) + 4 shared lifestyle/detail shots = 10 images with zero rights_evidence files."""
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        variants = [f"v-{i}" for i in range(1, 7)]
        sources = []
        for idx, vid in enumerate(variants, start=1):
            src = f"media/shade-orig-{idx}.png"
            write_png(self.store.file(src), color=(20 * idx, 30, 40))
            # 模拟真实测试：无 rights_evidence，直接标记 supplier_photo 或省略 source_kind
            sources.append(dict(file=src, view="front", variant_id=vid, source_kind="supplier_photo"))
        cat = goods.catalog(self.store, dict(
            shop_domain=self.store.shop, facts_version=1,
            inventory_evidence=self.proof, inventory_count=1,
            products=[dict(product_id="901", sku="SHADE-01", title="Pleated Window Shade",
                           category="window-coverings", variant_ids=variants, source_images=sources)],
        ))
        self.assertEqual(cat["products"][0]["rights_pending"], [])
        briefs = goods.SHOT_GUIDES["window-coverings"]
        images = []
        # 6 个变体各自拥有 1 张洁净原创主图（共享主图 shot_brief）
        for idx, vid in enumerate(variants, start=1):
            out = f"media/shade-main-{idx}.png"
            write_png(self.store.file(out), color=(100 + idx * 10, 110, 120))
            images.append(dict(
                file=out, source=f"media/shade-orig-{idx}.png", variant_id=vid, view="front",
                operation="composite", generator="ImageGen", generation_evidence=self.proof,
                shot_brief=briefs[0], alt=f"Pleated shade color {idx}",
                comparison_evidence=self.proof,
                checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True),
            ))
        # 4 张全商品公共场景/细节/安装/尺寸图（variant_id=None，引用变体原图）
        for idx, brief in enumerate(briefs[1:], start=1):
            out = f"media/shade-shared-{idx}.png"
            write_png(self.store.file(out), color=(50, 80 + idx * 15, 160))
            images.append(dict(
                file=out, source="media/shade-orig-1.png", variant_id=None, view="front",
                operation="composite", generator="ImageGen", generation_evidence=self.proof,
                shot_brief=brief, alt=f"Pleated shade {brief}",
                comparison_evidence=self.proof,
                checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True),
            ))
        review = goods.review_media(self.store, dict(shop_domain=self.store.shop, facts_version=1,
                                                     product_id="901", images=images))
        self.assertEqual(len(review["approved_media"]), 10)
        listing = dict(
            title="Peel-and-Stick Pleated Window Shade for Bedrooms",
            description_html="<h2>Key Benefits</h2><p>Easy no-drill install.</p><h2>Specifications</h2><p>Nonwoven fabric.</p><h2>Shipping & Returns</h2><p>30-day returns.</p>",
            seo_title="Peel-and-Stick Pleated Window Shade",
            seo_description="No-drill pleated window shade for bedrooms and rentals.",
        )
        goods.review_listing(self.store, dict(
            shop_domain=self.store.shop, facts_version=1, product_id="901",
            market="US", language="en", listing=listing, all_claims_checked=True,
            benchmark=dict(key_selling_points=["No-drill install", "Light filtering", "Cut to fit"],
                           application="Structured bullets and clear sizing."),
        ))
        sample = goods.require_product_sample(self.store, "901")
        self.assertEqual(len(sample["approved_media"]), 10)

    def test_additive_facts_keep_gate_a_valid_and_new_store_mode_gates(self):
        from shared import actions
        # 初始化 new_store，允许免重复 live_impact_evidence，但强校验 B/C 门禁
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        from shared.storage import Store
        store = Store(Path(temp.name) / "stores-private", "new-shop.myshopify.com")
        state.initialize(store, "new-shop.example", "live", shop_use="new_store")
        proof = "evidence/confirm.txt"
        store.text(proof, "Confirmed by operator")
        admin_obs = dict(shop_domain=store.shop, checked_at=now(), evidence=proof)
        binding_id = state.bind(store, admin_obs)["id"]
        # 写入核心经营事实（暂未填 carriers / cutoff / warehouse_ref）
        core = {
            "company.legal_name": "Demo KY Inc.", "company.jurisdiction": "Kentucky, US",
            "company.registration_country": "US", "company.entity_type": "Corporation",
            "company.registration_id": "123456", "company.registered_address": "100 Main St, KY",
            "company.public_contact_address": "100 Main St, KY", "company.phone": "+12535550100",
            "company.support_email": "support@new-shop.example", "brand.display_name": "NewShop",
            "market.US.language": "en", "market.US.currency": "USD",
            "market.US.shipping.origin_country": "US", "market.US.shipping.handling_days": [1, 2],
            "market.US.shipping.transit_days": [4, 7],
            "market.US.shipping.fee": {"amount": "0", "currency": "USD"},
            "market.US.shipping.duties": "Domestic U.S. orders only",
            "market.US.returns.window_days": 30, "market.US.returns.starts_from": "Delivery",
            "market.US.returns.method": "Email support@new-shop.example",
            "market.US.returns.shipping_payer": "Customer for change of mind",
            "market.US.returns.conditions": "Unused", "market.US.returns.exclusions": "None",
            "market.US.returns.refund_timeline": "5 business days",
            "market.US.returns.refund_method": "Original payment method",
        }
        changes = {k: facts.make_record(v, "merchant", "confirmed", proof, actor="员工") for k, v in core.items()}
        facts.update(store, changes, 0)
        state.approve(store, "A", "员工", proof, 1, "core-facts")
        # for_build=True 允许在未填承运商/截单时间时通过 facts 阶段
        res = state.phase(store, "facts", "done_verified", "Codex", evidence=[proof], binding_id=binding_id)
        self.assertEqual(res["status"], "done_verified")
        # 首次补充原本为空的细项（如 carriers）不作废审批 A
        facts.update(store, {"market.US.shipping.carriers": facts.make_record(["USPS"], "merchant", "confirmed", proof, actor="员工")}, 1)
        self.assertTrue(state.approval_current(store.read("run-state.json"), store.read("store-facts.json"), "A", store))
        # new_store 常规 pages 写入无需逐次传 live_impact_evidence
        prep = actions.prepare(store, "pages", "about", {"html": ""}, {"html": "<p>About</p>"},
                               "Shopify 后台 / 页面", proof, binding_id=binding_id)
        self.assertEqual(prep["status"], "prepared")
        # 修改已确认的核心字段（如退货天数 30 -> 14）依然会作废审批 A
        facts.update(store, {"market.US.returns.window_days": facts.make_record(14, "merchant", "confirmed", proof, actor="员工")}, 2)
        self.assertFalse(state.approval_current(store.read("run-state.json"), store.read("store-facts.json"), "A", store))
        # 未通过 B/C 前禁止 protected_theme_activation
        prev = {"active_theme_id": "111", "target_role": "unpublished", "password_protected": True, "theme_snapshot": "a" * 64}
        with self.assertRaisesRegex(ValueError, "商品样板确认 C"):
            actions.prepare(store, "protected_theme_activation", "222", prev,
                            dict(prev, active_theme_id="222", target_role="live"),
                            "Shopify 后台 / 主题", proof, binding_id=binding_id)

    def test_auto_policy_draft_generates_complete_us_bundle_and_passes_release_check(self):
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        out = pages.auto_draft(self.store, "US", assortment="No-drill blackout window curtains for renters.")
        self.assertEqual(out["country"], "US")
        self.assertIn("about", out["pages"])
        self.assertIn("payment", out["pages"])
        self.assertIn("faq", out["pages"])
        self.assertTrue(out["navigation_plan"]["header_menu"])
        self.assertTrue(out["navigation_plan"]["footer_menus"]["customer_care"])
        hashes = pages.require_market_policies(self.store, self.store.read("store-facts.json"))
        self.assertIn("US", hashes)

    def test_design_without_image_rights_ref_or_logo_rights_passes_in_live_mode(self):
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for name in ("config", "sections", "layout", "templates"):
                (base / name).mkdir()
            (base / "config/settings_schema.json").write_text(dump([dict(name="theme_info", theme_name="Dawn", theme_version="15.4.1")]), encoding="utf-8")
            (base / "sections/main-product.liquid").touch()
            (base / "sections/footer-group.json").write_text(dump(dict(name="Footer", type="footer", sections=dict(footer=dict(type="footer")), order=["footer"])), encoding="utf-8")
            (base / "layout/theme.liquid").write_text("<head></head>", encoding="utf-8")
            (base / "templates/product.json").write_text(dump(dict(sections=dict(main=dict(type="main-product")), order=["main"])), encoding="utf-8")
            (base / "templates/collection.json").write_text(dump(dict(sections=dict(main=dict(type="main-collection-product-grid")), order=["main"])), encoding="utf-8")
            (base / "templates/search.json").write_text(dump(dict(sections=dict(main=dict(type="main-search")), order=["main"])), encoding="utf-8")
            blueprint = dict(
                shop_domain=self.store.shop, facts_version=1, mode="original", storefront=True,
                brief=dict(audience="Homeowners", category="Curtains", art_direction="Clean daylight",
                           navigation="By style", product_focus="Blackout rating", mobile="Clean cards"),
                visual_system=dict(paper="#faf8f3", ink="#1e2320", accent="#1f3328", on_accent="#ffffff",
                                   heading_font="editorial-serif", body_font="system-sans", spacing="generous", button_shape="soft"),
                discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
                home=[
                    dict(role="hero", layout="split", heading="Darker rooms.", body="No tools required.",
                         background="#1f3328", foreground="#f8f5ec",
                         image="shopify://shop_images/hero-banner.png", scope_evidence=self.proof,
                         links=[dict(label="Shop now", url="/collections/all")]),
                    dict(role="collection", heading="Best Sellers", collection="all", columns=3, scope_evidence=self.proof),
                    dict(role="guide", layout="stack", heading="Measure Guide", body="Measure full window frame.",
                         background="#ffffff", foreground="#1e2320", scope_evidence=self.proof),
                ],
                product_gallery="thumbnail",
            )
            manifest = design.build(self.store, base, blueprint)
        previews = {}
        for idx, page in enumerate(("home", "product")):
            for width in (390, 1440):
                ref = f"design/{page}-{width}.png"
                write_png(self.store.file(ref), width, 640, color=(20, 50, 80 + idx))
                previews[f"{page}_{width}"] = ref
        logo = "brand/logo.png"
        write_png(self.store.file(logo), 200, 200)
        # 故意不传 logo_rights 和 image_rights_ref，验证默认授权顺利通过 B 审批
        self.store.write("design/selection.json", dict(
            shop_domain=self.store.shop, facts_version=1, theme_id="999",
            theme_snapshot="snap-1", role="unpublished", direction="Warm editorial",
            logo=logo, product_id="42", product_path="/products/shade",
            blueprint_sha256=manifest["blueprint_sha256"], previews=previews,
        ))
        state.approve(self.store, "B", "employee", self.proof, 1, "999")
        self.assertTrue(state.approval_current(self.store.read("run-state.json"), self.store.read("store-facts.json"), "B", self.store))

    def test_end_to_end_edge_cases_check_without_bind_chinese_original_fallback_and_reference_progress(self):
        # 1) 菜单 1 的纯公开企业/域名核验（check）可在连接 Shopify 后台前完成，无需 binding_id
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live", menu="1", shop_use="new_store"))
        self.store.write("research-report.json", {"result": "pass"})
        res = state.phase(self.store, "check", "done_verified", "Codex", evidence=[self.proof])
        self.assertEqual(res["status"], "done_verified")
        # 2) 参考站模式下，旧 B 审批只有版本号时仍需有效设计证据
        self.store.write("reference-spec.json", {"mode": "reference", "regions": []})
        self.store.write("design/selection.json", {"shop_domain": self.store.shop})
        run = self.store.read("run-state.json")
        run["phases"]["design"] = {"status": "done_verified", "facts_version": 1}
        run["approvals"]["B"] = {"facts_version": 1}
        self.store.write("run-state.json", run)
        pm = state.progress_map(self.store)
        self.assertNotIn("✅ 第 4 步", pm["markdown"])
        # 3) 商品原图文件名带中文时，operation="original" 回退审核不误伤，而新图仍禁止中文文件名
        orig_zh = "media/SKU-01-白色.png"
        bad_zh = "media/新品-白色.png"
        write_png(self.store.file(orig_zh), color=(90, 90, 90))
        write_png(self.store.file(bad_zh), color=(110, 110, 110))
        goods.catalog(self.store, dict(
            shop_domain=self.store.shop, facts_version=1, inventory_evidence=self.proof, inventory_count=1,
            products=[dict(product_id="700", sku="ZH-1", title="White Curtain", category="window-coverings",
                           variant_ids=["v1"], source_images=[dict(file=orig_zh, view="front", variant_id="v1")])],
        ))
        ok_orig = goods.review_media(self.store, dict(
            shop_domain=self.store.shop, facts_version=1, product_id="700",
            images=[dict(file=orig_zh, source=orig_zh, variant_id="v1", view="front", operation="original",
                         alt="White blackout curtain", comparison_evidence=self.proof,
                         checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True))],
        ))
        self.assertEqual(ok_orig["images"][0]["status"], "verified")
        with self.assertRaisesRegex(ValueError, "中文"):
            goods.review_media(self.store, dict(
                shop_domain=self.store.shop, facts_version=1, product_id="700",
                images=[dict(file=bad_zh, source=orig_zh, variant_id="v1", view="front", operation="composite",
                             alt="White blackout curtain", comparison_evidence=self.proof,
                             checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True))],
            ))
        # 4) compare 卡片仅绑定 product handle 时也能支撑 hero 主按钮链接校验
        design.check_home(self.store, [
            dict(role="hero", heading="Shop curtains", image="shopify://shop_images/h.png",
                 scope_evidence=self.proof, links=[dict(label="View curtain", url="/products/blackout-panel")]),
            dict(role="compare", heading="Compare", scope_evidence=self.proof, cards=[
                dict(heading="Blackout Panel", product="blackout-panel"),
                dict(heading="Pleated Shade", product="pleated-shade"),
            ]),
            dict(role="guide", heading="Sizing guide", body="Measure width and height.", scope_evidence=self.proof),
        ])
        # 5) 即使事实库证据全是 https URL，auto_draft 也会自动生成本地记录并在 live 模式下通过发布核验
        fact_data = self.store.read("store-facts.json")
        for rec in fact_data["fields"].values():
            rec["evidence_ref"] = "https://official.example/record"
        self.store.write("store-facts.json", fact_data)
        out = pages.auto_draft(self.store, "US")
        self.assertTrue(self.store.file("evidence/policy-auto-draft-us.md").is_file())
        self.assertIn("about", out["pages"])
        self.assertIn("US", pages.require_market_policies(self.store, self.store.read("store-facts.json")))
