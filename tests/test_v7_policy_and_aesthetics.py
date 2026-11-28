import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import delivery, design, facts, pages, qa, rules, state
from test_v3_brand_upgrade import make_dawn_base


def _install_market_store(root, country, *, language, currency, origin, legal_name, address, phone, email, brand):
    store = demo.make_shop(root, country.lower())
    domain = f"demo-{country.lower()}.example"
    state.initialize(store, domain, "demo")
    proposal = rules.shipping_proposal(origin, country, currency)
    store.text("evidence/merchant-fixture.txt", "Synthetic V7 multi-country policy fixture.\n")
    store.text("evidence/private-return-address.txt", address)
    store.text("evidence/private-warehouse.txt", f"{origin} Fulfillment Hub")
    prefix = f"market.{country}."
    values = {
        "company.legal_name": legal_name,
        "company.jurisdiction": f"{country} Commerce Registry",
        "company.registration_country": country,
        "company.entity_type": "Ltd",
        "company.registration_id": f"REG-{country}-2026",
        "company.registered_address": address,
        "company.public_contact_address": address,
        "company.phone": phone,
        "company.support_email": email,
        "brand.display_name": brand,
        "payment.enabled_methods": ["Visa", "Mastercard", "PayPal"],
        "payment.live_enabled": True,
        prefix + "payment_methods": ["Visa", "Mastercard", "PayPal"],
        prefix + "language": language,
        prefix + "currency": currency,
        prefix + "shipping.origin_country": origin,
        prefix + "shipping.warehouse_ref": "evidence/private-warehouse.txt",
        prefix + "shipping.carriers": proposal["carriers"] or ["DHL"],
        prefix + "shipping.handling_days": proposal["handling_days"] or [1, 2],
        prefix + "shipping.transit_days": proposal["transit_days"] or [4, 7],
        prefix + "shipping.business_days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
        prefix + "shipping.cutoff": proposal["cutoff"] or {"time": "14:00", "timezone": "UTC"},
        prefix + "shipping.fee": {"amount": "0", "currency": currency},
        prefix + "shipping.duties": "Applicable taxes are displayed at checkout.",
        prefix + "returns.window_days": 30,
        prefix + "returns.starts_from": "Delivery",
        prefix + "returns.method": "By mail",
        prefix + "returns.address_ref": "evidence/private-return-address.txt",
        prefix + "returns.shipping_payer": proposal["return_shipping_payer"],
        prefix + "returns.label_source": proposal["return_label_source"],
        prefix + "returns.restocking_fee": "0 (No restocking fee)",
        prefix + "returns.conditions": "Unused and in original condition",
        prefix + "returns.exclusions": "No additional exclusions",
        prefix + "returns.refund_timeline": "5–7 business days after inspection",
        prefix + "returns.refund_method": "Original payment method",
    }
    rec = lambda v: facts.make_record(v, "merchant", "confirmed", "evidence/merchant-fixture.txt", actor="测试员")
    facts.update(store, {k: rec(v) for k, v in values.items()}, 0)
    return store


class V7PolicyAndAestheticsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_about_us_and_all_policies_include_entity_identity_and_us_legal_clauses(self):
        store = _install_market_store(
            self.root, "US", language="en", currency="USD", origin="US",
            legal_name="Clearline Living Goods Inc.",
            address="1901 Mallard Dr, London, KY 40741, United States",
            phone="+1 253 201 5854",
            email="service@clearline.example",
            brand="Clearline",
        )
        out = pages.auto_draft(store, "US", category="window-coverings")
        self.assertEqual(out["category"], "window-coverings")

        about = out["pages"]["about"]["body_html"]
        # About Us has top 4-card summary grid + bottom entity identity card + full business details + window-coverings focus
        self.assertIn('class="sf-summary-grid"', about)
        self.assertIn('class="sf-entity-box"', about)
        self.assertIn("Clearline Living Goods Inc.", about)
        self.assertIn("1901 Mallard Dr, London, KY 40741, United States", about)
        self.assertIn("service@clearline.example", about)
        self.assertIn("+1 253 201 5854", about)
        self.assertIn("REG-US-2026", about)
        self.assertIn("window covering", about.lower())
        self.assertNotIn("Inc..", about)

        # Every core policy includes full verified Business & Contact Identity block
        for key in ("contact", "shipping", "returns", "privacy", "terms", "payment"):
            body = out["pages"][key]["body_html"]
            with self.subTest(page=key):
                self.assertIn('class="sf-entity-box"', body)
                self.assertIn("Clearline Living Goods Inc.", body)
                self.assertIn("1901 Mallard Dr, London, KY 40741, United States", body)
                self.assertIn("service@clearline.example", body)
                self.assertIn("+1 253 201 5854", body)

        # US statutory disclosures: FTC Mail/Internet/Telephone Order Rule + CCPA/CPRA + GPC
        self.assertIn("FTC Mail, Internet, or Telephone Order Merchandise Rule", out["pages"]["shipping"]["body_html"])
        self.assertIn("CCPA/CPRA", out["pages"]["privacy"]["body_html"])
        self.assertIn("Global Privacy Control", out["pages"]["privacy"]["body_html"])
        self.assertIn("PCI-DSS", out["pages"]["payment"]["body_html"])
        # FAQ includes 9 collapsible accordion items including window measuring guidance
        faq = out["pages"]["faq"]["body_html"]
        self.assertGreaterEqual(faq.count("<details "), 9)
        self.assertIn("measure my window", faq.lower())

    def test_multi_country_statutory_policies_uk_au_ca_de_fr_pl(self):
        # UK / GB
        gb = _install_market_store(
            self.root, "GB", language="en-GB", currency="GBP", origin="GB",
            legal_name="Thames Home Ltd", address="10 Downing St, London SW1A 2AA, United Kingdom",
            phone="+44 20 7946 0011", email="help@thames.example", brand="Thames Home",
        )
        gb_out = pages.auto_draft(gb, "GB", category="home")
        self.assertIn("UK Consumer Rights Act 2015", gb_out["pages"]["terms"]["body_html"])
        self.assertIn("UK GDPR", gb_out["pages"]["privacy"]["body_html"])
        self.assertIn("ICO", gb_out["pages"]["privacy"]["body_html"])

        # Australia (AU) — Mandatory ACL guarantee wording
        au = _install_market_store(
            self.root, "AU", language="en-AU", currency="AUD", origin="AU",
            legal_name="Harbour Goods Pty Ltd", address="200 George St, Sydney, NSW 2000, Australia",
            phone="+61 2 9000 1122", email="help@harbour.example", brand="Harbour Goods",
        )
        au_out = pages.auto_draft(au, "AU", category="outdoor")
        self.assertIn("guarantees that cannot be excluded under the Australian Consumer Law", au_out["pages"]["terms"]["body_html"])
        self.assertIn("Australian Privacy Principles", au_out["pages"]["privacy"]["body_html"])
        self.assertIn("OAIC", au_out["pages"]["privacy"]["body_html"])

        # Canada (CA) — PIPEDA & CASL
        ca = _install_market_store(
            self.root, "CA", language="en-CA", currency="CAD", origin="CA",
            legal_name="Northline Supply Inc.", address="100 Queen St W, Toronto, ON M5H 2N2, Canada",
            phone="+1 416 555 0199", email="help@northline.example", brand="Northline",
        )
        ca_out = pages.auto_draft(ca, "CA", category="kitchen")
        self.assertIn("PIPEDA", ca_out["pages"]["privacy"]["body_html"])
        self.assertIn("CASL", ca_out["pages"]["privacy"]["body_html"])

        # Germany (DE) — § 5 DDG Impressum, Widerrufsbelehrung, DSGVO, BGB Gewährleistung
        de = _install_market_store(
            self.root, "DE", language="de", currency="EUR", origin="DE",
            legal_name="Klarform GmbH", address="Friedrichstr. 10, 10117 Berlin, Germany",
            phone="+49 30 555010", email="kontakt@klarform.example", brand="Klarform",
        )
        de_out = pages.auto_draft(de, "DE", category="electronics")
        self.assertIn("legal", de_out["pages"])
        self.assertIn("withdrawal", de_out["pages"])
        self.assertIn("§ 5 DDG", de_out["pages"]["legal"]["body_html"])
        self.assertIn("vierzehn Tagen", de_out["pages"]["withdrawal"]["body_html"])
        self.assertIn("DSGVO", de_out["pages"]["privacy"]["body_html"])
        self.assertIn("434 ff. BGB", de_out["pages"]["terms"]["body_html"])

        # France (FR) — Mentions légales, L221-18, CNIL, L217-3, Médiation
        fr = _install_market_store(
            self.root, "FR", language="fr", currency="EUR", origin="FR",
            legal_name="Maison Ligne SAS", address="12 Rue de Rivoli, 75004 Paris, France",
            phone="+33 1 42 00 00 10", email="bonjour@maisonligne.example", brand="Maison Ligne",
        )
        fr_out = pages.auto_draft(fr, "FR", category="beauty")
        self.assertIn("CNIL", fr_out["pages"]["privacy"]["body_html"])
        self.assertIn("L217-3", fr_out["pages"]["terms"]["body_html"])
        self.assertIn("L221-18", fr_out["pages"]["withdrawal"]["body_html"])
        self.assertIn("Shopify Inc.", fr_out["pages"]["legal"]["body_html"])

        # Poland (PL) — RODO / UODO / 14-day withdrawal
        pl = _install_market_store(
            self.root, "PL", language="pl", currency="PLN", origin="PL",
            legal_name="Prosto Dom Sp. z o.o.", address="ul. Marszałkowska 10, 00-590 Warszawa, Poland",
            phone="+48 22 500 10 20", email="kontakt@prostodom.example", brand="Prosto Dom",
        )
        pl_out = pages.auto_draft(pl, "PL", category="home")
        self.assertIn("RODO", pl_out["pages"]["privacy"]["body_html"])
        self.assertIn("UODO", pl_out["pages"]["privacy"]["body_html"])
        self.assertIn("14 dni", pl_out["pages"]["withdrawal"]["body_html"])

        # Expanded qa.COUNTRIES handles UK / Canada / Australia / EU seamlessly
        self.assertEqual(qa.normalize("company.registration_country", "United Kingdom"), "GB")
        self.assertEqual(qa.normalize("company.registration_country", "Canada"), "CA")
        self.assertEqual(qa.normalize("company.registration_country", "Australia"), "AU")

    def test_product_category_policy_adaptation_and_auto_inference(self):
        store = _install_market_store(
            self.root, "US", language="en", currency="USD", origin="US",
            legal_name="PureForm Labs LLC", address="400 Market St, San Francisco, CA 94105, United States",
            phone="+1 415 555 0144", email="care@pureform.example", brand="PureForm",
        )
        # Auto-infer category from design/blueprint.json when category argument is omitted
        store.write("design/blueprint.json", dict(brief=dict(category="skincare")))
        beauty_out = pages.auto_draft(store, "US")
        self.assertEqual(beauty_out["category"], "beauty")
        self.assertIn("tamper-evident seals", beauty_out["pages"]["returns"]["body_html"])
        self.assertIn("patch test", beauty_out["pages"]["terms"]["body_html"])
        self.assertIn("not intended to diagnose, treat, cure", beauty_out["pages"]["terms"]["body_html"])

        elec_out = pages.auto_draft(store, "US", category="electronics")
        self.assertIn("cables, adapters", elec_out["pages"]["returns"]["body_html"])
        self.assertIn("compatibility", elec_out["pages"]["faq"]["body_html"].lower())

        apparel_out = pages.auto_draft(store, "US", category="apparel")
        self.assertIn("original tags", apparel_out["pages"]["returns"]["body_html"])
        self.assertIn("garment measurements", apparel_out["pages"]["about"]["body_html"].lower())

    def test_anti_pink_and_clean_white_canvas_enforcement(self):
        store = demo.make_shop(self.root, "US")
        demo.install_facts(store, "US")
        base = make_dawn_base(self.root)

        # Dusty pink (#EEDDD3) & pastel pink (#F7D6D0) secondary surfaces are hard-rejected for storefront builds
        for bad_surface in ("#EEDDD3", "#F7D6D0"):
            with self.subTest(bad_surface=bad_surface):
                with self.assertRaisesRegex(ValueError, "次级底色 surface"):
                    design.resolve_palette(
                        dict(paper="#FFFFFF", surface=bad_surface, ink="#1E2320", accent="#244234", on_accent="#FFFFFF"),
                        strict_canvas=True,
                    )

        # Heavy colored/pinkish main canvas paper is hard-rejected
        for bad_paper in ("#F6E2DC", "#F5E6C8"):
            with self.subTest(bad_paper=bad_paper):
                with self.assertRaisesRegex(ValueError, "主画布底色 paper"):
                    design.resolve_palette(
                        dict(paper=bad_paper, surface="#F5F5F3", ink="#1E2320", accent="#244234", on_accent="#FFFFFF"),
                        strict_canvas=True,
                    )

        # Clean white + architectural stone neutral passes and renders zero diagonal stripes on body
        css = design.brand_styles(
            dict(
                paper="#FFFFFF", surface="#F5F5F3", dark_surface="#1A221E", on_dark="#F8F8F6",
                ink="#1E2320", accent="#244234", on_accent="#FFFFFF", accent_secondary="#B88B58",
                heading_font="editorial-serif", body_font="modern-grotesk",
                spacing="generous", button_shape="soft", footer_tone="dark",
            ),
            strict_canvas=True,
        )
        self.assertIn("background: #FFFFFF;", css)
        self.assertNotIn("repeating-linear-gradient", css)

        # Policy CSS forces pure #FFFFFF reading surface and styles .sf-entity-box
        policy_css = (Path(__file__).resolve().parents[1] / "templates/dawn/assets/sf-policy.css").read_text(encoding="utf-8")
        self.assertIn("background: #ffffff !important;", policy_css)
        self.assertIn(".sf-entity-box", policy_css)
        self.assertIn(".sf-entity-grid", policy_css)
        self.assertNotIn("#eeddd3", policy_css.lower())

        # Design proposals reject pink surface too
        with self.assertRaisesRegex(ValueError, "洁净白底"):
            design.propose_designs(
                store,
                dict(
                    shop_domain=store.shop,
                    facts_version=1,
                    options=[
                        dict(
                            id="pink-bad", name="Pink", style_summary="Pink", typography="Serif / Sans", logo_concept="Wordmark",
                            palette=dict(paper="#FFFFFF", surface="#EEDDD3", ink="#222222", accent="#7D3E33", on_accent="#FFFFFF"),
                            modules=[
                                dict(role="hero", title="H", purpose="P", image_plan="Photo"),
                                dict(role="value_bar", title="V", purpose="P"),
                                dict(role="collection", title="C", purpose="P"),
                                dict(role="faq_guide", title="F", purpose="P"),
                            ],
                        ),
                        dict(
                            id="clean-ok", name="Clean", style_summary="Clean", typography="Serif / Sans", logo_concept="Wordmark",
                            palette=dict(paper="#FFFFFF", surface="#F5F5F3", ink="#222222", accent="#244234", on_accent="#FFFFFF"),
                            modules=[
                                dict(role="hero", title="H", purpose="P", image_plan="Photo"),
                                dict(role="value_bar", title="V", purpose="P"),
                                dict(role="collection", title="C", purpose="P"),
                                dict(role="faq_guide", title="F", purpose="P"),
                            ],
                        ),
                    ],
                ),
            )
        self.assertTrue(base.is_dir())

    def test_extended_shipping_proposals_and_multicountry_address_parser(self):
        self.assertEqual(rules.shipping_proposal("DE", "DE", "EUR")["carriers"], ["DHL", "DPD"])
        self.assertEqual(rules.shipping_proposal("DE", "DE", "EUR")["transit_days"], [4, 7])
        self.assertEqual(rules.shipping_proposal("FR", "FR", "EUR")["carriers"], ["Colissimo", "Chronopost"])
        self.assertEqual(rules.shipping_proposal("PL", "PL", "PLN")["carriers"], ["InPost", "DPD"])
        self.assertEqual(rules.shipping_proposal("CN", "GB", "GBP")["carriers"], ["YunExpress"])
        self.assertEqual(rules.shipping_proposal("CN", "GB", "GBP")["transit_days"], [7, 14])

        uk = delivery._split_address_hint("10 Downing St, London SW1A 2AA, United Kingdom")
        self.assertEqual((uk["city"], uk["postal_code"]), ("London", "SW1A 2AA"))
        de = delivery._split_address_hint("Friedrichstr. 10, 10117 Berlin, Germany")
        self.assertEqual((de["city"], de["postal_code"]), ("Berlin", "10117"))


if __name__ == "__main__":
    unittest.main()
