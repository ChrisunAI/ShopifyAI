import json
import pathlib
import subprocess
import unittest

from shared import pages as pages_mod

ROOT = pathlib.Path(__file__).resolve().parents[1]


class V101CheckoutBlogDnsAndHandoffTest(unittest.TestCase):
    def test_en_and_localized_nav_use_blog_in_both_header_and_footer(self):
        sample_output = {
            "about": {"title": "About Us", "path": "/pages/about-us", "handle": "about-us"},
            "faq": {"title": "FAQ", "path": "/pages/faq", "handle": "faq"},
            "contact": {"title": "Contact", "path": "/pages/contact", "handle": "contact"},
            "privacy": {"title": "Privacy Policy", "path": "/policies/privacy-policy", "handle": "privacy-policy", "shopify_policy": "Privacy Policy"},
            "terms": {"title": "Terms of Service", "path": "/policies/terms-of-service", "handle": "terms-of-service", "shopify_policy": "Terms of Service"},
        }
        en_nav = pages_mod.build_navigation_plan(sample_output, set(sample_output), "", language="en")
        header_titles = [item["title"] for item in en_nav["header_menu"]]
        footer_titles = [item["title"] for item in en_nav["footer_menus"]["company_and_legal"]]

        self.assertEqual(header_titles[:3], ["Home", "Shop All", "Blog"])
        self.assertNotIn("Journal", header_titles)
        self.assertIn("Blog", footer_titles)
        self.assertNotIn("Journal", footer_titles)
        self.assertEqual(en_nav["header_menu"][2]["url"], "/blogs/blog")

        fr_nav = pages_mod.build_navigation_plan(sample_output, set(sample_output), "/fr-fr", language="fr")
        fr_header_titles = [item["title"] for item in fr_nav["header_menu"]]
        fr_footer_titles = [item["title"] for item in fr_nav["footer_menus"]["company_and_legal"]]
        self.assertEqual(fr_header_titles[:3], ["Accueil", "Tous les produits", "Guides & Conseils"])
        self.assertEqual(fr_nav["header_menu"][2]["url"], "/fr-fr/blogs/blog")
        self.assertIn("Guides & Conseils", fr_footer_titles)

    def test_browser_reference_pin_allows_fake_ip_proxy_with_public_dns_and_blocks_private_ip(self):
        script = f"""
import {{ referencePin, isFakeIpProxyAddress }} from '{(ROOT / "scripts/browser.mjs").as_uri()}';

const out = {{}};
out.fakeIpDetected = isFakeIpProxyAddress('198.18.0.42') && !isFakeIpProxyAddress('127.0.0.1');

// 1) Normal public IPv4
out.direct = await referencePin(new URL('https://dozeveil.com'), {{
  lookupFn: async () => [{{ address: '23.227.38.65' }}],
  publicResolveFn: async () => [],
}});

// 2) Fake-IP proxy (198.18.x.x) verified by public DNS
out.proxy = await referencePin(new URL('https://dozeveil.com'), {{
  lookupFn: async () => [{{ address: '198.18.0.42' }}],
  publicResolveFn: async () => ['23.227.38.65'],
}});

// 3) Real private IP (127.0.0.1) must still be blocked
try {{
  await referencePin(new URL('https://localhost.example'), {{
    lookupFn: async () => [{{ address: '127.0.0.1' }}],
    publicResolveFn: async () => ['23.227.38.65'],
  }});
  out.privateBlocked = false;
}} catch (err) {{
  out.privateBlocked = String(err.message).includes('本地地址');
}}

// 4) Fake-IP when public DNS fails must still be blocked
try {{
  await referencePin(new URL('https://internal.invalid'), {{
    lookupFn: async () => [{{ address: '198.18.0.99' }}],
    publicResolveFn: async () => {{ throw new Error('ENOTFOUND'); }},
  }});
  out.fakeIpWithoutPublicDnsBlocked = false;
}} catch (err) {{
  out.fakeIpWithoutPublicDnsBlocked = String(err.message).includes('本地地址');
}}

console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        data = json.loads(proc.stdout.strip())
        self.assertTrue(data["fakeIpDetected"])
        self.assertEqual(data["direct"], {"hostname": "dozeveil.com", "address": "23.227.38.65", "viaProxy": False})
        self.assertEqual(data["proxy"], {"hostname": "dozeveil.com", "address": "23.227.38.65", "viaProxy": True})
        self.assertTrue(data["privateBlocked"])
        self.assertTrue(data["fakeIpWithoutPublicDnsBlocked"])

    def test_qa_checkout_blocks_when_checkout_logo_or_policies_marked_false(self):
        qa_src = (ROOT / "shared/qa.py").read_text(encoding="utf-8")
        self.assertIn('row.get("checkout_logo_ok") is True', qa_src)
        self.assertIn('row.get("checkout_policies_verified") is True', qa_src)

    def test_skills_enforce_zero_gap_handoff_checkout_logo_and_top_nav_blog(self):
        guide = (ROOT / ".agents/skills/sf-guide/SKILL.md").read_text(encoding="utf-8")
        design = (ROOT / ".agents/skills/sf-design/SKILL.md").read_text(encoding="utf-8")
        pages_skill = (ROOT / ".agents/skills/sf-pages/SKILL.md").read_text(encoding="utf-8")
        qa_skill = (ROOT / ".agents/skills/sf-qa/SKILL.md").read_text(encoding="utf-8")
        brand_skill = (ROOT / ".agents/skills/sf-brand/SKILL.md").read_text(encoding="utf-8")

        self.assertIn("零断层硬铁律", guide)
        self.assertIn("Settings → Checkout → Customize", design)
        self.assertIn("英文市场统一使用 `Blog`", pages_skill)
        self.assertIn("同时挂载到顶部主导航", pages_skill)
        self.assertIn("Visible", pages_skill)
        self.assertIn("checkout_logo_ok", qa_skill)
        self.assertIn("Terms and policies", qa_skill)
        self.assertIn("sf-gmc", qa_skill)
        self.assertIn("精简骨架预览", brand_skill)

    def test_gmc_card_warns_when_refund_days_missing_and_returns_policy_includes_restocking_and_label(self):
        from shared import delivery

        sample_output = {
            "brand": "Dozeveil",
            "website": "https://dozeveil.com",
            "company": {
                "legal_name": "Demo Corp Inc.",
                "registration_country": "US",
                "public_contact_address": "1901 Mallard Dr, London, KY 40741, United States",
                "support_email": "service@dozeveil.com",
                "phone": "+12532015854",
            },
            "business_address_parsed": delivery._split_address_hint("1901 Mallard Dr, London, KY 40741, United States"),
            "customer_service": {"url": "https://dozeveil.com/pages/contact", "email": "service@dozeveil.com", "phone": "+12532015854"},
            "markets": {"US": {}},
            "gmc_shipping_setup": {
                "US": {
                    "target_country": "US", "policy_name": "USA Shipping Policy", "currency": "USD",
                    "order_cutoff_time": "14:00", "order_cutoff_timezone": "America/New_York",
                    "min_handling_days": 1, "max_handling_days": 2,
                    "handling_business_days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
                    "min_transit_days": 4, "max_transit_days": 7,
                    "transit_business_days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
                    "total_estimated_days": [5, 9],
                    "shipping_fee": {"amount": "0", "currency": "USD"},
                }
            },
            "gmc_return_setup": {
                "US": {
                    "target_country": "US", "return_policy_url": "https://dozeveil.com/pages/return-refund-policy",
                    "return_window_days": 30, "return_label_source": "", "return_shipping_cost": "Customer covers change-of-mind",
                    "restocking_fee": "0 (No restocking fee)",
                    "choices": delivery._return_setup_choices({"returns.method": "By mail", "returns.conditions": "New only"}),
                    "refund_processing_time": "We will email you after inspection.",
                    "refund_processing_days": "",
                }
            },
            "policy_consistency_warnings": ["美国（US）退货政策中的退款处理时间未包含具体数字天数"],
        }
        card = delivery.render_gmc_card_html(sample_output)
        self.assertIn("网站政策一致性提醒", card)
        self.assertIn("USA Shipping Policy", card)
        self.assertIn("手动输入具体送货时长", card)
        self.assertIn("核对公开退货政策是否同时接受有缺陷商品和无缺陷商品", card)
        self.assertIn("待补齐", card)
        self.assertIn("将 Shopify 店铺与 GMC 关联并同步产品", card)
        self.assertNotIn("Google Shopping Feed", card)

        pages_src = (ROOT / "shared/pages.py").read_text(encoding="utf-8")
        self.assertIn("Restocking fee: No restocking fee ($0).", pages_src)
        self.assertIn("Return shipping label: Customers arrange return shipping labels", pages_src)

    def test_receipt_and_merchant_refund_time_are_independent(self):
        from shared import delivery

        issue = "We issue the refund within 5 business days. The bank may take up to 10 days to post it."
        values = {"returns.refund_timeline": issue}
        self.assertEqual(delivery.refund_timings(values)["refund_issue_days"], "5")
        self.assertIsNone(delivery.refund_timings(values)["refund_receipt_days"])
        values["returns.refund_receipt_timeline"] = "Customers receive their refund within 12 calendar days of approval."
        self.assertEqual(delivery.refund_timings(values)["refund_receipt_days"], "12")

    def test_facts_rejects_refund_timeline_without_numeric_days(self):
        from shared import facts

        with self.assertRaisesRegex(ValueError, "具体退款处理天数"):
            facts.validate_value("market.US.returns.refund_timeline", "We will email you after inspection.")
        facts.validate_value("market.US.returns.refund_timeline", "5 business days after receipt and inspection")

    def test_cross_page_policy_and_pdp_tab_consistency(self):
        import tempfile
        from scripts import demo
        from shared import design, facts, pages

        with tempfile.TemporaryDirectory() as tmp:
            store = demo.make_shop(pathlib.Path(tmp) / "consistency", "US")
            demo.install_facts(store, "US")
            compiled = pages.auto_draft(store, "US")
            rendered = compiled["pages"]

            # 1) Shipping, Terms, FAQ all carry exact handling + transit + total days
            for key in ("shipping", "terms", "faq"):
                body = rendered[key]["body_html"]
                self.assertIn("1–2", body, f"{key} missing handling days")
                self.assertIn("4–7", body, f"{key} missing transit days")

            # 2) Returns, Terms, Payment, FAQ all carry exact refund days; Returns/Terms/FAQ carry restocking fee
            for key in ("returns", "terms", "payment", "faq"):
                self.assertIn("5 business days", rendered[key]["body_html"], f"{key} missing refund days")
            for key in ("returns", "terms", "faq"):
                self.assertIn("Restocking fee", rendered[key]["body_html"], f"{key} missing restocking fee")

            # 3) Payment & FAQ explicitly state checkout currency USD
            self.assertIn("USD", rendered["payment"]["body_html"])
            self.assertIn("USD", rendered["faq"]["body_html"])

            # 4) Returns summary card exposes Refund Processing & Restocking Fee
            ret_html = rendered["returns"]["body_html"]
            self.assertIn("Refund Processing", ret_html)
            self.assertIn("Restocking Fee", ret_html)

            # 5) PDP Shipping & Returns tab matches total delivery, refund timeline, and restocking fee
            confirmed = facts.confirmed(store.read("store-facts.json"))
            tabs = design._default_product_tabs(confirmed)
            ship_tab = tabs["blocks"]["tab_shipping"]["settings"]
            self.assertIn("5–9 business days total", ship_tab["shipping_body"])
            self.assertIn("Approved refunds are processed within 5 business days", ship_tab["returns_body"])
            self.assertIn("Restocking fee: No restocking fee ($0).", ship_tab["returns_body"])

            # 6) Internal meta-note guard rejects leaked audit notes
            with self.assertRaisesRegex(ValueError, "内部核对元描述"):
                pages.text_value("The published policy lists condition requirements for returns.", "returns.exclusions")


if __name__ == "__main__":
    unittest.main()
