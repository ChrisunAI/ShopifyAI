import re
import tempfile
from html import unescape
import unittest
from pathlib import Path

from approval_fixture import complete_catalog, install_design, install_sample_selection
from test_policy_pages import install_live_policies
from scripts import demo
from shared import actions, delivery, facts, goods, qa, state
from shared.storage import now


class LiveReadinessTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = demo.make_shop(Path(temp.name), "FR")
        demo.install_facts(self.store, "FR")
        data = self.store.read("run-state.json")
        data["mode"] = "live"
        self.store.write("run-state.json", data)
        self.proof = "evidence/merchant-fixture.txt"
        values = facts.confirmed(self.store.read("store-facts.json"))
        self.store.write("research-report.json", dict(result="pass",
            identity=dict(primary_domain=data["primary_domain"], legal_name=values["company.legal_name"],
                          registration_id=values["company.registration_id"]),
            findings=[dict(scope=scope, result="verified") for scope in ("registry", "domain")]))
        self.observation_number = 0
        self.binding_id = state.bind(self.store, self.admin_check())["id"]

    def admin_check(self):
        self.observation_number += 1
        ref = f"evidence/admin-{self.observation_number}.txt"
        self.store.text(ref, f"Observed {self.store.shop}")
        return dict(shop_domain=self.store.shop, checked_at=now(), evidence=ref)

    def prepare(self, *args, **kwargs):
        return actions.prepare(self.store, *args, binding_id=self.binding_id, admin_check=self.admin_check(), **kwargs)

    def verify(self, *args, **kwargs):
        return actions.verify(self.store, *args, binding_id=self.binding_id, admin_check=self.admin_check(), **kwargs)

    def save_draft(self):
        capture = demo.capture(self.store, "FR", "draft")
        if self.store.file("goods-plan.json").exists():
            variants = [v for p in self.store.read("goods-plan.json")["products"] for v in p["variant_ids"]]
            capture["catalog"]["FR"].update(variants=variants, total=len(variants))
            capture["offers"] = [dict(row, variant_id=v) for v in variants for row in capture["offers"]]
            for row in capture["checks"]:
                if "result_variant_id" in row:
                    row["result_variant_id"] = variants[0]
        if self.store.file("pages/FR.json").exists():
            approved = self.store.read("pages/FR.json")["pages"]
            for row in capture["pages"]:
                row["raw"] = unescape(re.sub("<[^>]+>", " ", approved[row["page"]]["body_html"]))
        capture["mode"] = "live"
        capture["theme_snapshot"] = "observed-draft-revision"
        capture["content_generation"] = self.store.read("run-state.json").get("content_generation", 0)
        report = qa.scan_and_save(self.store, capture)
        self.assertTrue(report["passed"], report["issues"])
        return capture

    def test_draft_cannot_target_current_theme_and_global_needs_approval(self):
        with self.assertRaisesRegex(ValueError, "未发布"):
            self.prepare("theme_draft", "live-42", {"role": "main"}, {"role": "main"},
                            "Shopify 后台 / 主题", self.proof)
        with self.assertRaisesRegex(ValueError, "全局"):
            self.prepare("pages", "returns", {"text": "Before"}, {"text": "After"},
                            "Shopify 后台 / 政策", self.proof)
        after = self.prepare("pages", "returns", {"text": "Before"}, {"text": "After"},
                                "Shopify 后台 / 政策", self.proof, live_impact_evidence=self.proof)
        self.assertEqual(after["status"], "prepared")

    def test_live_settings_reject_sensitive_or_unrelated_updates(self):
        state.approve(self.store, "A", "employee", self.proof, 1, "facts")
        with self.assertRaisesRegex(ValueError, "设置范围"):
            self.prepare("settings", "shop", {}, {"payments": True, "password_enabled": False},
                            "Shopify 后台 / 设置", self.proof, live_impact_evidence=self.proof)

    def prepare_full_build(self):
        install_live_policies(self.store)
        install_design(self.store, self.proof, "demo-FR", "observed-draft-revision")
        ids = install_sample_selection(self.store, self.proof)
        complete_catalog(self, ids)

    def test_published_policy_body_must_include_approved_terms(self):
        install_live_policies(self.store)
        observed = self.save_draft()
        next(row for row in observed["pages"] if row["page"] == "returns")["raw"] = "Retours"
        report = qa.compare(self.store, observed)
        self.assertTrue(any("政策章节" in issue["reason"] for issue in report["issues"]))

    def test_broken_home_missing_footer_and_checkout_error_block_release(self):
        capture = self.save_draft()
        checks = {row["check"]: row for row in capture["checks"]}
        checks["homepage"]["destination_status"] = 404
        checks["footer"]["email_link_ok"] = False
        checks["checkout"]["blocking_errors"] = ["There was a problem processing your order"]
        report = qa.compare(self.store, capture)
        self.assertFalse(report["passed"])
        for key in ("homepage", "footer", "checkout"):
            self.assertTrue(any(row["area"] == key for row in report["issues"]), report["issues"])

    def test_full_build_to_registration_pack_without_feed(self):
        self.prepare_full_build()
        draft = self.save_draft()
        target = draft["theme_id"]
        state.approve(self.store, "D", "employee", self.proof, 1, target)
        publish = self.prepare("publish", target, {"theme_snapshot": draft["theme_snapshot"]},
                               {"role": "main"}, "Shopify 后台 / 主题", self.proof)
        self.verify(publish["id"], {"role": "main"}, self.proof, now())
        state.phase(self.store, "publish", "done_verified", "Codex", evidence=[self.proof], binding_id=self.binding_id)
        observed = now()
        capture = dict(draft, scope="public", unauthenticated_public=True, started_at=observed,
                       completed_at=observed, content_generation=self.store.read("run-state.json")["content_generation"])
        for rows in (capture["checks"], capture["offers"], capture["pages"], capture["observations"], capture["catalog"].values()):
            for row in rows:
                row["checked_at"] = observed
        demo.fixture_browser_audit(self.store, capture)
        self.assertTrue(qa.scan_and_save(self.store, capture)["passed"])
        state.phase(self.store, "public", "done_verified", "Codex", evidence=[self.proof], binding_id=self.binding_id)
        readbacks = self.store.read("qa-public.json")["policy_readbacks"]["FR"]
        official = {page["url"]: page["text"] for page in readbacks.values()}
        with self.assertRaisesRegex(ValueError, "上次复查后有变化"):
            delivery.export(self.store, read_public_policies=lambda urls: dict.fromkeys(urls, "Published new policy"))
        directory = delivery.export(self.store, read_public_policies=lambda urls: official)
        handoff = state.phase(self.store, "gmc", "done_verified", "Codex", evidence=[self.proof], binding_id=self.binding_id)
        self.assertEqual(handoff["status"], "done_with_warning")
        self.assertEqual(len(list(directory.iterdir())), 4)
        self.assertTrue((directory / "GMC_一键复制填写卡.html").exists())
        guide_text = (directory / "GMC_填写指引.md").read_text(encoding="utf-8")
        self.assertIn("将 Shopify 店铺与 GMC 关联并同步产品", guide_text)
        self.assertNotIn("Google Shopping Feed", guide_text)
        (directory / "GMC_一键复制填写卡.html").write_text("Old or hand-edited card", encoding="utf-8")
        self.assertFalse(state.delivery_matches_review(self.store, self.store.read("store-facts.json")))

    def test_final_approval_and_publish_are_bound_to_same_revision(self):
        self.prepare_full_build()
        capture = self.save_draft()
        target = capture["theme_id"]
        state.approve(self.store, "D", "employee", self.proof, 1, target)
        with self.assertRaisesRegex(ValueError, "发布回读"):
            state.phase(self.store, "publish", "done_verified", "Codex", evidence=[self.proof], binding_id=self.binding_id)
        changed = self.prepare("theme_draft", target, {"role": "unpublished", "edit": "before"},
                                  {"role": "unpublished", "edit": "after"}, "Shopify 后台 / 主题", self.proof)
        self.verify(changed["id"], {"role": "unpublished", "edit": "after"}, self.proof, now())
        with self.assertRaisesRegex(ValueError, "发布受限"):
            self.prepare("publish", target, {"theme_snapshot": capture["theme_snapshot"]},
                            {"role": "main"}, "Shopify 后台 / 主题", self.proof)

    def test_public_capture_rejects_missing_context_and_duplicate_policy(self):
        capture = demo.capture(self.store, "FR", "public")
        capture["mode"] = "live"
        capture["theme_snapshot"] = "observed-live-revision"
        capture["content_generation"] = 0
        capture["unauthenticated_public"] = False
        self.assertFalse(qa.scan_and_save(self.store, capture)["passed"])
        capture["unauthenticated_public"] = True
        capture["pages"][1]["url"] = capture["pages"][0]["url"]
        self.assertFalse(qa.scan_and_save(self.store, capture)["passed"])

    def test_capture_does_not_persist_preview_or_checkout_token(self):
        capture = self.save_draft()
        row = next(item for item in capture["checks"] if item["check"] == "checkout")
        row["location"] = "https://atelier-rivage.example/checkouts/cn/secret-checkout-id?preview_theme_id=123&token=SECRET"
        qa.scan_and_save(self.store, capture)
        saved = self.store.read("capture-draft.json")
        url = next(item["location"] for item in saved["checks"] if item["check"] == "checkout")
        self.assertEqual(url, "https://atelier-rivage.example/checkout")

    def test_qa_rejects_browser_blockers_even_if_structured_checks_are_green(self):
        capture = self.save_draft()
        ref = capture["browser_audit"]
        report = self.store.read(ref)
        report["passed"] = False
        report["blocking_issues"] = [{"market": "FR", "severity": "P0", "area": "seo-robots", "reason": "Visible noindex"}]
        self.store.write(ref, report)
        result = qa.scan_and_save(self.store, capture)
        self.assertFalse(result["passed"])
        self.assertTrue(any(item["reason"] == "Visible noindex" for item in result["issues"]))
        self.assertTrue(any(task["reason"] == "Visible noindex" for task in result["repair_queue"]))
        demo.fixture_browser_audit(self.store, capture)
        verified = qa.scan_and_save(self.store, capture)
        self.assertTrue(verified["passed"], verified["issues"])
        self.assertTrue(any(item["reason"] == "Visible noindex" and item["status"] == "verified_fixed"
                            for item in verified["issues"]))

    def test_qa_rejects_refund_conflict_in_the_browser_body(self):
        capture = self.save_draft()
        audit = self.store.read(capture["browser_audit"])
        page_file = audit["markets"][0]["report_json"]
        published = self.store.read(page_file)
        refunds = next(p for p in published["pages"] if p["url"].endswith("/refund-policy"))
        refund = facts.confirmed(self.store.read("store-facts.json"))["market.FR.returns.refund_timeline"]
        refunds["policy_text"] = f"Remboursements sans délai garanti. Return request window: {refund}."
        self.store.write(page_file, published)
        result = qa.compare(self.store, capture)
        self.assertFalse(result["passed"])
        self.assertTrue(any("退款" in item["reason"] for item in result["issues"]))

    def test_checkout_pass_requires_both_brand_and_policy_evidence(self):
        capture = self.save_draft()
        checkout = next(row for row in capture["checks"] if row["check"] == "checkout")
        for missing in ("checkout_logo_ok", "checkout_policies_verified"):
            with self.subTest(missing=missing):
                value = checkout.pop(missing)
                report = qa.compare(self.store, capture)
                self.assertFalse(report["passed"])
                self.assertTrue(any("结账至付款前" in item["reason"] for item in report["issues"]))
                checkout[missing] = value

    def test_menu_five_can_attest_already_live_without_publishing(self):
        state.route(self.store, menu="4", binding_id=self.binding_id)
        state.approve(self.store, "D", "employee", self.proof, 1, "demo-FR", purpose="existing_public")
        capture = demo.capture(self.store, "FR", "public")
        capture.update(mode="live", unauthenticated_public=True, content_generation=0,
                       theme_snapshot="already-live")
        report = qa.scan_and_save(self.store, capture)
        self.assertTrue(report["passed"], report["issues"])
        state.phase(self.store, "public", "done_verified", "Codex", evidence=[self.proof], binding_id=self.binding_id)
        result = delivery.export(self.store)
        self.assertEqual(result.name, "v1")
        self.assertNotIn("publish", self.store.read("run-state.json")["phases"])

    def test_pending_action_can_be_reconciled_after_fact_refresh(self):
        install_sample_selection(self.store, self.proof)
        before = {"description_html": "old"}
        desired = {"description_html": goods.require_product_sample(self.store, "42")["listing"]["description_html"]}
        task = self.prepare("product_content", "42", before, desired,
                               "Shopify 后台 / 商品", self.proof, live_impact_evidence=self.proof)
        key = "market.FR.returns.window_days"
        facts.update(self.store, {key: facts.make_record(20, "merchant", "confirmed", self.proof, actor="employee")}, 1)
        with self.assertRaises(ValueError):
            self.verify(task["id"], desired, self.proof, now())
        result = self.verify(task["id"], desired, self.proof, now(), reconcile=True)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["verified_facts_version"], 2)


    def test_unreconciled_shared_page_write_holds_release(self):
        self.prepare_full_build()
        capture = self.save_draft()
        state.approve(self.store, "D", "employee", self.proof, 1, capture["theme_id"])
        self.prepare("pages", "FR:returns", {"title": "Old"}, {"title": "New"},
                        "Shopify 后台 / 政策", self.proof, live_impact_evidence=self.proof)
        with self.assertRaisesRegex(ValueError, "发布受限"):
            self.prepare("publish", capture["theme_id"], {"theme_snapshot": capture["theme_snapshot"]},
                            {"role": "main"}, "Shopify 后台 / 主题", self.proof)

    def test_changed_private_return_address_blocks_unchanged_public_capture(self):
        self.store.text("evidence/private-return-address.txt", "replaced without confirmation")
        capture = demo.capture(self.store, "FR", "public")
        capture.update(mode="live", unauthenticated_public=True, content_generation=0, theme_snapshot="already-live")
        report = qa.scan_and_save(self.store, capture)
        self.assertFalse(report["passed"])
        self.assertTrue(any("退货地址" in item["reason"] for item in report["issues"]))

    def test_test_mode_may_pass_draft_but_cannot_approve_publication(self):
        record = facts.make_record(False, "shopify", "confirmed", self.proof, actor="employee")
        facts.update(self.store, {"payment.live_enabled": record}, 1)
        capture = self.save_draft()
        with self.assertRaisesRegex(ValueError, "测试模式"):
            state.approve(self.store, "D", "employee", self.proof, 2, capture["theme_id"])


if __name__ == "__main__":
    unittest.main()
