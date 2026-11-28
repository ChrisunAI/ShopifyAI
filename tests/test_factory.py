import tempfile
import unittest
from pathlib import Path

from shared import facts, state, qa, rules, delivery, design, goods
from shared.storage import Store


class FactoryTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.store = Store(Path(self.home.name), "test-fixture.myshopify.com")

    def test_store_isolation_and_binding(self):
        one = self.store
        state.initialize(one, "fixture.example", "demo")
        two = Store(Path(self.home.name), "test-another.myshopify.com")
        state.initialize(two, "another.example", "demo")
        self.assertNotEqual(one.path, two.path)
        self.assertEqual(one.read("run-state.json")["primary_domain"], "fixture.example")
        with self.assertRaises(ValueError):
            state.initialize(one, "changed.example", "demo")
        with self.assertRaises(ValueError):
            Store(Path(self.home.name), "../../escape")

    def test_rules_proposal_separates_origin_and_market(self):
        result = rules.shipping_proposal("CN", "FR", "EUR")
        self.assertEqual(result["handling_days"], [1, 2])
        self.assertEqual(result["transit_days"], [7, 14])
        self.assertEqual(result["carriers"], ["YunExpress"])
        self.assertEqual(result["status"], "proposed")
        self.assertIsNone(rules.shipping_proposal("US", "FR", "EUR")["fee_amount"])
        query = rules.research_queries("IS", "North Region", "limited company", ["FR"], "CN", "ceramics")
        self.assertIn("North Region", query[0]["query"])

    def test_semantic_values(self):
        self.assertEqual(qa.normalize("market.FR.shipping.transit_days", "7 à 12 jours ouvrés"), (7, 12))
        self.assertEqual(qa.normalize("market.FR.shipping.fee", {"amount": "0,00", "currency": "eur"}), ("0", "EUR"))
        self.assertNotEqual(qa.normalize("market.FR.shipping.origin_country", "USA"), qa.normalize("market.FR.shipping.origin_country", "CN"))

    def test_no_invented_extra_views(self):
        result = goods.plan({"sku": "A1", "title": "Bowl", "source_images": [{"file": "front.jpg", "view": "front"}]})
        self.assertEqual([item["kind"] for item in result["shots"]], ["main"])
        self.assertIn("背面", result["request_if_needed"])

    def test_reference_only_keeps_generic_structure(self):
        raw = {"url": "https://fixture.example/", "regions": [{"role": "hero", "layout": "split", "text": "copy me", "assets": ["logo.png"]}, {"role": "collection", "layout": "grid"}]}
        result = design.adapt_reference(raw, "reference")
        self.assertEqual(result["order"], ["hero", "collection"])
        self.assertNotIn("copy me", str(result))
        self.assertNotIn("logo.png", str(result))
        with self.assertRaises(ValueError):
            design.adapt_reference(raw, "owned-clone")

    def test_ai_suggestion_cannot_be_public_fact(self):
        with self.assertRaises(ValueError):
            facts.make_record("CN", "ai", "confirmed", "demo")


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        from scripts import demo
        self.demo = demo
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name)
        self.store = demo.make_shop(self.root, "FR")
        self.data = demo.install_facts(self.store, "FR")

    def test_t01_t04_t05_t20_two_demo_markets_export(self):
        for market, origin in (("FR", "CN"), ("US", "US")):
            store = self.demo.make_shop(self.root, market)
            phases = self.demo.rehearsal(store, market)
            self.assertEqual(len(phases), 11)
            self.assertEqual(store.read("run-state.json")["approvals"].keys(), {"A", "B", "C", "D"})
            bundle = store.read("delivery/v1/GMC_商家资料.json")
            self.assertEqual(bundle["mode"], "demo")
            self.assertEqual(bundle["markets"][market]["shipping.origin_country"], origin)
            self.assertEqual(bundle["company"]["registration_country"], market)
            self.assertNotIn("shipping.warehouse_ref", bundle["markets"][market])

    def test_t02_t03_source_unknown_and_multiple_domains(self):
        from shared.storage import now
        query = rules.research_queries("Poland", "Mazowieckie", "sole trader", [], None, None)
        self.assertIn("sole trader", query[0]["query"])
        finding = dict(scope="registry", authority="Polish Ministry fixture",
                       url="https://www.gov.pl/web/gov/uzyskaj-informacje-z-krajowego-rejestru-sadowego",
                       checked_at=now(), confidence="high", finding="模拟：只定位登记系统，未验证此公司",
                       action="按主体查 CEIDG", gmc_impact="主体未核实", result="unknown")
        links = [{"domain": f"{domain}.example", "url": f"https://{domain}.example/"} for domain in ("a", "b")]
        report = rules.source_report(query, [finding], links)
        self.assertEqual(report["result"], "review")
        self.assertEqual(len(report["related_domains"]), 2)

    def test_t07_product_types_have_different_structure(self):
        second = self.demo.make_shop(self.root, "US")
        self.demo.install_facts(second, "US")
        first = self.demo.blueprint(self.store, "FR")
        other = self.demo.blueprint(second, "US")
        self.assertNotEqual([x["role"] for x in first["home"]], [x["role"] for x in other["home"]])
        self.assertNotEqual(first["product_gallery"], other["product_gallery"])

    def test_t08_reference_reorders_layout_not_brand_content(self):
        blueprint = self.demo.blueprint(self.store, "FR")
        raw = dict(url="https://external.example", regions=[
            dict(role="hero", layout="grid", text="source mark"), dict(role="story", layout="split"),
            dict(role="collection", layout="grid"),
        ])
        aligned = design.align_reference(blueprint["home"], design.adapt_reference(raw, "reference")["regions"])
        self.assertEqual([x["role"] for x in aligned], ["hero", "story", "collection"])
        self.assertEqual(aligned[0]["layout"], "grid")
        self.assertEqual(aligned[0]["heading"], blueprint["home"][0]["heading"])

    def test_t10_repair_requires_proof_then_preserves_evidence(self):
        previous = qa.scan_and_save(self.store, self.demo.capture(self.store, "FR", "draft", corrupt=True))
        conflict = next(x for x in previous["issues"] if x["current"] == "USA")
        self.assertEqual(conflict["desired"], "CN")
        fresh = self.demo.capture(self.store, "FR", "draft")
        self.assertFalse(qa.scan_and_save(self.store, fresh)["passed"])
        fresh["repairs"] = {conflict["issue_id"]: ["修改发货原文后刷新"]}
        final = qa.scan_and_save(self.store, fresh)
        self.assertTrue(final["passed"])
        self.assertEqual(next(x for x in final["issues"] if x["issue_id"] == conflict["issue_id"])["status"], "verified_fixed")

    def test_t12_t16_resume_keeps_unrelated_checkpoints(self):
        proof = "evidence/merchant-fixture.txt"
        for key in ("connect", "check"):
            state.phase(self.store, key, "done_verified", "Codex", evidence=[proof])
        state.approve(self.store, "A", "测试员工", proof, 1, "operating facts")
        state.phase(self.store, "facts", "done_verified", "Codex", evidence=[proof])
        state.phase(self.store, "setup", "blocked", "Codex")
        state.route(self.store, command="暂停")
        self.assertTrue(state.route(self.store)["paused"])
        self.assertEqual(state.route(self.store, menu="2", command="继续")["next_phase"], "setup")
        key = "market.FR.shipping.origin_country"
        facts.update(self.store, {key: facts.make_record("PL", "merchant", "confirmed", proof, actor="员工")}, 1)
        info = state.route(self.store)
        self.assertEqual(info["next_phase"], "facts")
        self.assertTrue(state.current(self.store.read("store-facts.json"), "check", 1))
        self.assertIn("product", self.store.read("store-facts.json")["pending_sync"][key])

    def test_t13_write_readback_and_retry_preserve_human_change(self):
        from shared import actions
        from shared.storage import now
        proof = "evidence/merchant-fixture.txt"
        state.approve(self.store, "C", "测试员工", proof, 1, "sample-set")
        before, desired = {"title": "Original"}, {"title": "Updated"}
        params = ["product_content", "sku-42", before, desired, "Shopify 后台 / 商品", proof]
        item = actions.prepare(self.store, *params)
        with self.assertRaises(ValueError):
            actions.verify(self.store, item["id"], before, proof, now())
        actions.verify(self.store, item["id"], desired, proof, now())
        params[2] = desired
        self.assertEqual(actions.prepare(self.store, *params)["status"], "verified")
        params[2] = {"title": "Human edit"}
        with self.assertRaises(ValueError):
            actions.prepare(self.store, *params)
        params[3] = {"inventory": 55}
        with self.assertRaises(ValueError):
            actions.prepare(self.store, *params)

    def test_t14_t17_p0_p1_block_and_p2_can_remain(self):
        capture = self.demo.capture(self.store, "FR", "draft")
        self.assertTrue(qa.compare(self.store, capture)["passed"])
        checkout = next(x for x in capture["checks"] if x["check"] == "checkout")
        checkout["passed"] = False
        report = qa.compare(self.store, capture)
        self.assertFalse(report["passed"])
        self.assertEqual(report["counts"]["P0"], 1)
        self.assertEqual(report["counts"]["P2"], 1)

    def test_t19_cross_store_and_off_domain_evidence_rejected(self):
        capture = self.demo.capture(self.store, "FR", "public")
        capture["observations"][0]["location"] = "https://unrelated.example/anything"
        self.assertFalse(qa.compare(self.store, capture)["passed"])
        capture["shop_domain"] = "different.myshopify.com"
        with self.assertRaises(ValueError):
            qa.compare(self.store, capture)

    def test_t20_stale_gmc_bundle_rejected(self):
        self.demo.rehearsal(self.store, "FR")
        ref = "evidence/merchant-fixture.txt"
        key = "market.FR.returns.window_days"
        facts.update(self.store, {key: facts.make_record(60, "merchant", "confirmed", ref, actor="测试员工")}, 1)
        with self.assertRaises(ValueError):
            delivery.export(self.store)

    def test_out_of_stock_variants_require_disabled_purchase_evidence(self):
        capture = self.demo.capture(self.store, "FR", "draft")
        for offer in capture["offers"]:
            offer["availability"] = "out of stock"
            if offer["surface"] in {"cart", "checkout"}:
                offer.pop("price")
                offer["not_purchasable"] = True
        self.assertTrue(qa.compare(self.store, capture)["passed"])
        offer = next(o for o in capture["offers"] if o["surface"] == "cart")
        offer["not_purchasable"] = False
        self.assertFalse(qa.compare(self.store, capture)["passed"])

    def test_publish_approval_cannot_use_a_different_draft_report(self):
        from shared.storage import now
        store = self.store
        run = store.read("run-state.json")
        run["mode"] = "live"
        store.write("run-state.json", run)
        proof = "evidence/merchant-fixture.txt"
        store.write("qa-draft.json", dict(passed=True, theme_id="draft-1", facts_version=1, completed_at=now()))
        with self.assertRaisesRegex(ValueError, "发布受限"):
            state.approve(store, "D", "工程测试", proof, 1, "draft-2")
