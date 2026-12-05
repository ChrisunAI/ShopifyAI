import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import demo, factory
from shared import appeal, state
from shared.storage import Store


def _iso(delta_seconds=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)).replace(microsecond=0).isoformat()


class TestV10GmcAppeal(unittest.TestCase):
    def test_classify_violations_cn_and_en(self):
        r1 = appeal.classify_violations("您的账号因虚假陈述（Misrepresentation）已被暂停，同时存在 Inaccurate shipping cost。")
        self.assertIn("misrepresentation", r1["violation_types"])
        self.assertIn("shipping_or_returns_mismatch", r1["violation_types"])
        self.assertFalse(r1["fallback"])

        r2 = appeal.classify_violations("Mismatched value (page crawl): [price] & Promotional overlay on image")
        self.assertIn("price_or_availability_mismatch", r2["violation_types"])
        self.assertIn("image_policy", r2["violation_types"])

        r3 = appeal.classify_violations("未知审核通知")
        self.assertEqual(r3["violation_types"], ["misrepresentation"])
        self.assertTrue(r3["fallback"])

    def test_menu_5_and_natural_language_routing(self):
        with tempfile.TemporaryDirectory() as folder:
            store = demo.make_shop(Path(folder), "US")
            demo.install_facts(store, "US")
            self.assertIn("5. GMC 拒审排查与申诉整改", factory.MENU)

            r5 = state.route(store, menu="5")
            self.assertEqual(r5["menu"], "5")
            self.assertEqual(r5["next_phase"], "connect")

            r_cn = state.route(store, menu="虚假陈述")
            self.assertEqual(r_cn["menu"], "5")
            self.assertEqual(r_cn["next_phase"], "connect")

            # Verify existing menu 1-4 backward compatibility
            self.assertEqual(state.route(store, menu="1")["menu"], "1")
            self.assertEqual(state.route(store, menu="4")["menu"], "4")

    def test_end_to_end_diagnosis_hard_gate_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            store = demo.make_shop(Path(folder), "US")
            demo.install_facts(store, "US")
            store.text("evidence/gmc-rejection.md", "Account suspended due to Misrepresentation")

            # 1. Intake case
            case = appeal.create_case(
                store,
                {
                    "raw_notice": "Account suspended due to Misrepresentation and missing return policy",
                    "evidence_refs": ["evidence/gmc-rejection.md"],
                    "affected_markets": ["US"],
                    "appeal_attempt": 1,
                },
            )
            self.assertEqual(case["case_id"], "appeal-001")
            self.assertIn("misrepresentation", case["violation_types"])
            self.assertIn("shipping_or_returns_mismatch", case["violation_types"])

            # 2. Seed a live audit summary with blocking P0/P1 issues
            store.write(
                "evidence/audit/us/storefront-audit.json",
                {
                    "issues": [
                        {"severity": "P0", "area": "seo-robots", "reason": "首页检测到 meta robots=\"noindex\""},
                        {"severity": "P1", "area": "footer-social", "reason": "页脚社媒图标指向默认占位页：https://facebook.com/shopify"},
                    ]
                },
            )
            store.write(
                "evidence/audit/audit-summary.json",
                {
                    "shop_domain": store.shop,
                    "checked_at": _iso(-10),
                    "markets_total": 1,
                    "markets_verified": 1,
                    "all_markets_verified": True,
                    "passed": False,
                    "markets": [
                        {
                            "market": "US",
                            "actual_home_url": "https://atelier-us.example/",
                            "report_json": "evidence/audit/us/storefront-audit.json",
                        }
                    ],
                    "blocking_issues": [
                        {"market": "US", "severity": "P0", "area": "seo-robots", "reason": "首页检测到 meta robots=\"noindex\""},
                        {"market": "US", "severity": "P1", "area": "footer-social", "reason": "页脚社媒图标指向默认占位页：https://facebook.com/shopify"},
                    ],
                },
            )

            # 3. Diagnose with extra hidden-trap signals
            diag = appeal.diagnose(
                store,
                case["case_id"],
                extra_signals={
                    "guest_checkout_enabled": False,
                    "fake_urgency_detected": True,
                    "storewide_discount_ratio": 0.85,
                },
            )
            self.assertGreaterEqual(diag["counts"]["site_p0"], 2)
            self.assertGreaterEqual(diag["counts"]["site_p1"], 3)
            self.assertTrue(store.file(diag["diagnosis_md"]).is_file())
            self.assertIn("在界面开放时", diag["recommended_wait_window"])

            # 4. Hard gate: cannot export while P0/P1 audit is still failing
            with self.assertRaises(ValueError):
                appeal.export_pack(
                    store,
                    case["case_id"],
                    {
                        "confirmed_by": "员工A",
                        "fix_log": [{"id": "FIX-01", "area": "seo-robots", "action": "清理 noindex"}],
                    },
                )

            # 5. Simulate clean post-fix public storefront re-audit
            store.write(
                "evidence/audit/audit-summary.json",
                {
                    "shop_domain": store.shop,
                    "checked_at": _iso(5),
                    "markets_total": 1,
                    "markets_verified": 1,
                    "all_markets_verified": True,
                    "passed": True,
                    "markets": [
                        {
                            "market": "US",
                            "actual_home_url": "https://atelier-us.example/",
                            "report_json": "evidence/audit/us/storefront-audit.json",
                        }
                    ],
                    "blocking_issues": [],
                },
            )
            exported = appeal.export_pack(
                store,
                case["case_id"],
                {
                    "confirmed_by": "员工A",
                    "fix_log": [
                        {
                            "id": "FIX-01",
                            "area": "seo-robots",
                            "before": "首页含 noindex",
                            "action": "已移除 theme.liquid 中的 noindex 元标签并重新发布",
                            "action_en": "Removed the accidental noindex meta tag from theme.liquid and verified full crawlability.",
                        },
                        {
                            "id": "FIX-02",
                            "area": "checkout",
                            "before": "未开启访客结账",
                            "action": "已在 Shopify 后台开启免注册访客结账（Guest Checkout）",
                            "action_en": "Enabled Guest Checkout in Shopify Checkout settings for transparent checkout access.",
                        },
                    ],
                },
            )
            self.assertEqual(exported["status"], "ready_to_submit")
            for rel in exported["deliverables"].values():
                self.assertTrue(store.file(rel).is_file())
            statement_md = store.file(exported["deliverables"]["statement"]).read_text(encoding="utf-8")
            self.assertIn("Removed the accidental noindex meta tag", statement_md)
            self.assertIn("https://atelier-us.example/", statement_md)

    def test_external_store_without_store_facts_supported(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder), "legacy-shop.myshopify.com")
            store.write(
                "evidence/audit/audit-summary.json",
                {
                    "shop_domain": store.shop,
                    "checked_at": _iso(-5),
                    "markets_total": 1,
                    "markets_verified": 1,
                    "all_markets_verified": True,
                    "passed": False,
                    "markets": [{"market": "DEFAULT", "actual_home_url": "https://legacy-brand.com/"}],
                    "blocking_issues": [
                        {"market": "DEFAULT", "severity": "P1", "area": "/pages/about-us", "reason": "About Us 缺少公开客服邮箱或电话"}
                    ],
                },
            )
            case = appeal.create_case(store, {"raw_notice": "Website needs improvement", "appeal_attempt": 2})
            diag = appeal.diagnose(store, case["case_id"])
            self.assertEqual(diag["counts"]["site_p1"], 1)
            self.assertTrue(any("第 2 次申诉" in w for w in diag["account_risk_warnings"]))
            self.assertIn("冷却期与复审资格", diag["recommended_wait_window"])

    def test_cross_page_email_mismatch_auto_detected_and_clean_site_export(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder), "email-check.myshopify.com")
            store.write(
                "evidence/audit/us/storefront-audit.json",
                {
                    "viewports": {"1440": {"footer_emails": ["support@newbrand.com"]}},
                    "pages": [
                        {"path": "/pages/contact", "emails": ["support@newbrand.com"]},
                        {"path": "/pages/refund-policy", "emails": ["help@oldbrand.com"]},
                    ],
                    "issues": [],
                },
            )
            store.write(
                "evidence/audit/audit-summary.json",
                {
                    "shop_domain": store.shop,
                    "checked_at": _iso(-5),
                    "markets_total": 1,
                    "markets_verified": 1,
                    "all_markets_verified": True,
                    "passed": True,
                    "markets": [
                        {
                            "market": "US",
                            "actual_home_url": "https://newbrand.com/",
                            "report_json": "evidence/audit/us/storefront-audit.json",
                        }
                    ],
                    "blocking_issues": [],
                },
            )
            case = appeal.create_case(store, {"raw_notice": "Misrepresentation"})
            diag = appeal.diagnose(store, case["case_id"])
            self.assertEqual(diag["counts"]["site_p0"], 1)
            self.assertTrue(any("不一致的客服邮箱" in f["finding"] for f in diag["site_auto_fixes"]))

            # Clean store with 0 site blockers can export immediately without redundant re-audit
            store.write(
                "evidence/audit/us/storefront-audit.json",
                {
                    "viewports": {"1440": {"footer_emails": ["support@newbrand.com"]}},
                    "pages": [{"path": "/pages/refund-policy", "emails": ["support@newbrand.com"]}],
                    "issues": [],
                },
            )
            case2 = appeal.create_case(store, {"raw_notice": "Misrepresentation"})
            diag2 = appeal.diagnose(store, case2["case_id"])
            self.assertEqual(diag2["counts"]["site_p0"], 0)
            self.assertEqual(diag2["counts"]["site_p1"], 0)
            res2 = appeal.export_pack(store, case2["case_id"], {"confirmed_by": "员工B"})
            self.assertEqual(res2["status"], "ready_to_submit")


if __name__ == "__main__":
    unittest.main()
