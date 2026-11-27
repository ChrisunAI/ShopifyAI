import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import actions, facts, qa, rules, state
from shared.storage import now


class StorefrontHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = demo.make_shop(Path(temp.name), "FR")
        self.data = demo.install_facts(self.store, "FR")

    def test_no_feed_needed_through_registration_handoff(self):
        self.assertEqual(state.route(self.store, "资料审核")["next_phase"], "check")
        state.route(self.store, "开始建站")
        self.assertEqual(len(demo.rehearsal(self.store, "FR")), 11)
        capture = self.store.read("capture-public.json")
        rows = capture["offers"] + capture["observations"] + capture["checks"]
        self.assertFalse(any(r.get("surface") == "feed" or r.get("check") == "feed_images" for r in rows))
        bundle = self.store.read("delivery/v1/GMC_商家资料.json")
        self.assertEqual(bundle["handoff_stage"], "registration_materials")
        self.assertEqual(bundle["feed_sync_owner"], "employee")

    def test_retired_feed_issue_does_not_block_new_website_review(self):
        capture = demo.capture(self.store, "FR", "draft")
        report = qa.scan_and_save(self.store, capture)
        report.pop("review_scope")
        key = hashlib.sha256(b"FR/feed_images").hexdigest()[:12]
        report["issues"].append(dict(issue_id=key, reason="old feed check", status="not_checked", severity="P1"))
        self.store.write("qa-draft.json", report)
        self.assertTrue(qa.scan_and_save(self.store, capture)["passed"])

    def test_real_identity_requires_current_operator_and_domain(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        with self.assertRaisesRegex(ValueError, "报告"):
            rules.require_identity_clear(self.store)
        values = facts.confirmed(self.data)
        identity = dict(primary_domain=run["primary_domain"], legal_name=values["company.legal_name"],
                        registration_id=values["company.registration_id"])
        findings = [dict(scope=scope, result="verified") for scope in ("registry", "domain")]
        for invalid in ({}, dict(identity, legal_name="Other"), dict(identity, primary_domain="other.example")):
            self.store.write("research-report.json", dict(result="review", findings=findings, identity=invalid))
            with self.assertRaisesRegex(ValueError, "主体"):
                rules.require_identity_clear(self.store)
        self.store.write("research-report.json", dict(result="pass", findings=findings, identity=identity))
        rules.require_identity_clear(self.store)

    def test_existing_product_can_be_verified_at_new_facts_version(self):
        proof = "evidence/merchant-fixture.txt"
        state.approve(self.store, "C", "employee", proof, 1, "demo selection")
        desired = {"title": "Bol"}
        def prepare(before):
            return actions.prepare(self.store, "product_content", "42", before, desired, "product", proof)
        old = prepare({"title": "Before"})
        actions.verify(self.store, old["id"], desired, proof, now())
        facts.update(self.store, {"market.FR.returns.window_days": facts.make_record(
            21, "merchant", "confirmed", proof, actor="employee")}, 1)
        new = prepare(desired)
        self.assertNotEqual(old["id"], new["id"])
        self.assertEqual(actions.verify(self.store, new["id"], desired, proof, now())["verified_facts_version"], 2)
        self.assertEqual(prepare(desired)["id"], new["id"])

    def test_setting_values_and_search_must_match_actual_store(self):
        actions.check_settings(self.data, dict(currency="EUR", market_settings={"FR": {"currency": "EUR"}}))
        for invalid in (dict(currency="USD"), dict(market_settings={"PL": {"currency": "EUR"}})):
            with self.assertRaises(ValueError):
                actions.check_settings(self.data, invalid)
        capture = demo.capture(self.store, "FR", "public")
        next(r for r in capture["checks"] if r["check"] == "search")["result_variant_id"] = "wrong-sku"
        self.assertFalse(qa.compare(self.store, capture)["passed"])


class PublicAuditTest(unittest.TestCase):
    def test_association_count_and_missing_safety(self):
        queries = rules.research_queries("US", "KY", "company", [], None, None, "Fixture Inc", "123", "shop.example")
        def finding(scope):
            return dict(scope=scope, url="https://registry.example/", authority="fixture", checked_at=now(),
                        confidence="high", finding="fixture observation", action="retain", gmc_impact="reviewed", result="verified")
        entry = dict(domain="other.example", url="https://other.example/legal", status="confirmed",
                     matched_fields=["registration_id"], basis="fixture registration match")
        entries = [entry, dict(entry, domain="www.other.example"), dict(entry, domain="shop.example"),
                   dict(entry, status="candidate", domain="possible.example")]
        make = lambda rows, links: rules.source_report(queries, rows, links, dict(primary_domain="shop.example"))
        report = make([finding("registry"), finding("operator_sites")], entries)
        self.assertEqual(report["other_sites"]["confirmed_count"], 1)
        self.assertEqual(report["other_sites"]["candidates"], ["possible.example"])
        self.assertIn("domain_safety", report["unresolved"])
        self.assertEqual(report["result"], "review")
        self.assertIsNone(make([], [])["other_sites"]["confirmed_count"])
        self.assertEqual(make([finding("operator_sites")], [])["other_sites"]["confirmed_count"], 0)
        with self.assertRaises(ValueError):
            make([], [dict(entry, matched_fields=["registered_address"])])

    def test_menu_numbers_and_legacy_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            store = demo.make_shop(Path(folder), "US")
            demo.install_facts(store, "US")
            self.assertEqual(state.route(store, "资料审核")["next_phase"], "check")
            self.assertEqual(state.route(store, "2")["menu"], "check")
            self.assertEqual(state.route(store, "1")["next_phase"], "connect")
            self.assertEqual(state.route(store, "2")["menu"], "1")
