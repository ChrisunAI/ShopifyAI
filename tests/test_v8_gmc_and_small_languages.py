import tempfile
import unittest
from pathlib import Path

from shared import design, pages, rules
from test_v3_brand_upgrade import make_dawn_base
from test_v7_policy_and_aesthetics import _install_market_store


class V8GmcAndSmallLanguagesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_four_entity_market_fulfillment_scenarios(self):
        # 1. US entity -> US domestic warehouse: 1-2d handling + 4-7d transit
        self.assertEqual(rules.recommended_origin("US", "US"), "US")
        us_dom = rules.shipping_proposal("US", "US", "USD")
        self.assertEqual(us_dom["fulfillment_mode"], "domestic_local")
        self.assertEqual(us_dom["handling_days"], [1, 2])
        self.assertEqual(us_dom["transit_days"], [4, 7])
        self.assertEqual(us_dom["total_estimated_days"], [5, 9])
        self.assertEqual(us_dom["carriers"], ["FedEx", "USPS"])

        # 2. Local small-language entities (DE / FR / PL / ES / IT / NL) -> local warehouse: 1-2d + 4-7d
        for market, cur, expected_carriers in (
            ("DE", "EUR", ["DHL", "DPD"]),
            ("FR", "EUR", ["Colissimo", "Chronopost"]),
            ("PL", "PLN", ["InPost", "DPD"]),
            ("ES", "EUR", ["Correos", "SEUR"]),
            ("IT", "EUR", ["Poste Italiane", "BRT"]),
            ("NL", "EUR", ["PostNL", "DHL"]),
        ):
            with self.subTest(local_market=market):
                self.assertEqual(rules.recommended_origin(market, market), market)
                prop = rules.shipping_proposal(market, market, cur)
                self.assertEqual(prop["fulfillment_mode"], "domestic_local")
                self.assertEqual(prop["handling_days"], [1, 2])
                self.assertEqual(prop["transit_days"], [4, 7])
                self.assertEqual(prop["carriers"], expected_carriers)

        # 3. Chinese entity -> US direct dispatch: YunExpress, 1-2d handling + 7-14d transit (8-16 total)
        self.assertEqual(rules.recommended_origin("CN", "US"), "CN")
        cn_us = rules.shipping_proposal("CN", "US", "USD")
        self.assertEqual(cn_us["fulfillment_mode"], "cross_border_cn")
        self.assertEqual(cn_us["carriers"], ["YunExpress"])
        self.assertEqual(cn_us["handling_days"], [1, 2])
        self.assertEqual(cn_us["transit_days"], [7, 14])
        self.assertEqual(cn_us["total_estimated_days"], [8, 16])

        # 4. Chinese entity -> small-language EU/UK/CA/AU markets: YunExpress, 1-2d + 7-14d
        for market, cur in (("DE", "EUR"), ("FR", "EUR"), ("ES", "EUR"), ("IT", "EUR"), ("NL", "EUR"), ("PL", "PLN"), ("GB", "GBP")):
            with self.subTest(cn_to_market=market):
                self.assertEqual(rules.recommended_origin("CN", market), "CN")
                prop = rules.shipping_proposal("CN", market, cur)
                self.assertEqual(prop["fulfillment_mode"], "cross_border_cn")
                self.assertEqual(prop["carriers"], ["YunExpress"])
                self.assertEqual(prop["handling_days"], [1, 2])
                self.assertEqual(prop["transit_days"], [7, 14])
                self.assertIn("VAT/GST", prop["duties_proposal"])

    def test_cross_border_cn_vs_domestic_policy_differentiation(self):
        # Chinese entity -> US direct dispatch via YunExpress
        cn_us = _install_market_store(
            self.root, "US", language="en", currency="USD", origin="CN",
            legal_name="Shenzhen Horizon Home Co., Ltd.",
            address="Room 502, Bldg B, Keji South Rd, Nanshan, Shenzhen, Guangdong 518057, China",
            phone="+86 755 8000 1234",
            email="support@horizonhome.example",
            brand="Horizon Home",
        )
        out_cn = pages.auto_draft(cn_us, "US", category="home")
        ship_cn = out_cn["pages"]["shipping"]["body_html"]
        ret_cn = out_cn["pages"]["returns"]["body_html"]
        self.assertIn("YunExpress", ship_cn)
        self.assertIn("8–16 business days", ship_cn)
        self.assertIn("customs clearance for final-mile delivery", ship_cn)
        self.assertIn("buyer&#x27;s remorse", ret_cn.lower())

        # Local US entity -> US domestic warehouse
        us_dir = self.root / "us-local"
        us_dir.mkdir()
        us_dom = _install_market_store(
            us_dir, "US", language="en", currency="USD", origin="US",
            legal_name="Harbor Crest LLC",
            address="1901 Mallard Dr, London, KY 40741, United States",
            phone="+1 253 201 5854",
            email="support@harborcrest.example",
            brand="Harbor Crest",
        )
        out_dom = pages.auto_draft(us_dom, "US", category="home")
        ship_dom = out_dom["pages"]["shipping"]["body_html"]
        self.assertIn("domestic warehouse", ship_dom)
        self.assertIn("no international customs clearance delays", ship_dom)
        self.assertIn("5–9 business days", ship_dom)

    def test_native_spanish_italian_dutch_policies_and_unsupported_language_guard(self):
        # Spanish (ES) — 3-year statutory warranty (LGDCU), AEPD, Aviso legal & Desistimiento
        es = _install_market_store(
            self.root, "ES", language="es", currency="EUR", origin="CN",
            legal_name="Solera Hogar Trading Co., Ltd.",
            address="Calle de Alcalá 45, 28014 Madrid, Spain",
            phone="+34 91 000 1122",
            email="hola@solerahogar.example",
            brand="Solera Hogar",
        )
        es_out = pages.auto_draft(es, "ES", category="home")
        self.assertIn("legal", es_out["pages"])
        self.assertIn("withdrawal", es_out["pages"])
        self.assertIn("garantía legal de conformidad de 3 años", es_out["pages"]["terms"]["body_html"])
        self.assertIn("AEPD", es_out["pages"]["privacy"]["body_html"])
        self.assertIn("LSSI-CE", es_out["pages"]["legal"]["body_html"])
        self.assertIn("YunExpress", es_out["pages"]["shipping"]["body_html"])
        self.assertIn("8–16 días laborables", es_out["pages"]["shipping"]["body_html"])

        # Italian (IT) — Codice del Consumo, Garante Privacy, Note legali & Diritto di recesso
        it = _install_market_store(
            self.root, "IT", language="it", currency="EUR", origin="IT",
            legal_name="Casa Chiara S.r.l.",
            address="Via Torino 18, 20123 Milano, Italy",
            phone="+39 02 8000 1122",
            email="ciao@casachiara.example",
            brand="Casa Chiara",
        )
        it_out = pages.auto_draft(it, "IT", category="kitchen")
        self.assertIn("Codice del Consumo", it_out["pages"]["terms"]["body_html"])
        self.assertIn("Garante per la protezione dei dati personali", it_out["pages"]["privacy"]["body_html"])
        self.assertIn("D.Lgs. 70/2003", it_out["pages"]["legal"]["body_html"])
        self.assertIn("5–9 giorni lavorativi", it_out["pages"]["shipping"]["body_html"])

        # Dutch (NL) — AVG / Autoriteit Persoonsgegevens / BW conformiteit / Herroepingsrecht
        nl = _install_market_store(
            self.root, "NL", language="nl", currency="EUR", origin="NL",
            legal_name="Noordlicht Wonen B.V.",
            address="Keizersgracht 120, 1015 CW Amsterdam, Netherlands",
            phone="+31 20 800 1122",
            email="hallo@noordlicht.example",
            brand="Noordlicht",
        )
        nl_out = pages.auto_draft(nl, "NL", category="apparel")
        self.assertIn("Autoriteit Persoonsgegevens", nl_out["pages"]["privacy"]["body_html"])
        self.assertIn("art. 7:17 BW", nl_out["pages"]["terms"]["body_html"])
        self.assertIn("Herroepingsrecht", nl_out["pages"]["withdrawal"]["title"])
        self.assertIn("5–9 werkdagen", nl_out["pages"]["shipping"]["body_html"])

        # Unsupported language (e.g., Japanese 'ja') MUST raise an explicit error instead of silently outputting English
        jp = _install_market_store(
            self.root, "JP", language="ja", currency="JPY", origin="CN",
            legal_name="Kumo Living Ltd.",
            address="1-1-1 Chiyoda, Tokyo 100-0001, Japan",
            phone="+81 3 5000 1122",
            email="help@kumoliving.example",
            brand="Kumo Living",
        )
        with self.assertRaisesRegex(ValueError, "严禁将英文页面直接发布到小语种市场"):
            pages.auto_draft(jp, "JP", category="home")

    def test_design_and_liquid_localization_for_es_it_nl(self):
        es = _install_market_store(
            self.root, "ES", language="es", currency="EUR", origin="ES",
            legal_name="Solera S.L.", address="Calle Mayor 10, 28013 Madrid, Spain",
            phone="+34 91 000 2233", email="hola@solera.example", brand="Solera",
        )
        base = make_dawn_base(self.root)
        bp = dict(
            shop_domain=es.shop, facts_version=1, mode="original", storefront=True,
            brief=dict(category="electronics"),
            visual_system=dict(
                paper="#FFFFFF", surface="#F3F4F6", dark_surface="#131820", on_dark="#F8F9FA",
                ink="#161C24", accent="#1D4ED8", on_accent="#FFFFFF", accent_secondary="#64748B",
                heading_font="geometric-sans", body_font="modern-grotesk", spacing="generous", button_shape="soft",
            ),
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
            home=[
                dict(role="hero", layout="full", heading="Carga precisa", body="Energía diaria.",
                     background="#131820", foreground="#F8F9FA", cta_background="#1D4ED8", cta_foreground="#FFFFFF",
                     image="shopify://shop_images/es-hero.jpg", scope_evidence="evidence/merchant-fixture.txt",
                     links=[dict(label="Ver todo", url="/collections/all")]),
                dict(role="category_grid", heading="Categorías", scope_evidence="evidence/merchant-fixture.txt",
                     categories=[
                         dict(title="Cargadores", url="/collections/all", image="shopify://shop_images/es-c1.jpg"),
                         dict(title="Cables", url="/collections/all", image="shopify://shop_images/es-c2.jpg"),
                     ]),
                dict(role="faq_guide", heading="Compatibilidad", body="Revisa puertos.",
                     scope_evidence="evidence/merchant-fixture.txt", faqs=[dict(question="¿USB-C?", answer="Sí.")]),
                dict(role="newsletter", scope_evidence="evidence/merchant-fixture.txt"),
            ],
            product_gallery="thumbnail_slider", product_contact_page="contact",
        )
        design.build(es, base, bp)
        idx = es.read("dawn-patch/templates/index.json")
        self.assertEqual(idx["sections"]["sf1"]["blocks"]["cat0"]["settings"]["cta_label"], "Explorar")
        self.assertEqual(idx["sections"]["sf3"]["settings"]["button_label"], "Suscribirse")
        pdp = es.read("dawn-patch/templates/product.json")
        self.assertEqual(pdp["sections"]["sf_product_tabs"]["blocks"]["tab_specs"]["settings"]["title"], "Especificaciones")
        self.assertIn("power: Potencia y salida", pdp["sections"]["sf_product_tabs"]["blocks"]["tab_specs"]["settings"]["metafield_keys"])
        footer = es.read("dawn-patch/sections/footer-group.json")
        self.assertIn("Operado por:", footer["sections"]["footer"]["blocks"]["sf_public_contact"]["settings"]["subtext"])

        # Liquid sections support es / it / nl
        root = Path(__file__).resolve().parents[1] / "templates/dawn"
        cat_liquid = (root / "sections/sf-category-grid.liquid").read_text(encoding="utf-8")
        self.assertIn("artículos", cat_liquid)
        self.assertIn("articoli", cat_liquid)
        self.assertIn("artikelen", cat_liquid)
        cmp_liquid = (root / "sections/sf-compare-grid.liquid").read_text(encoding="utf-8")
        self.assertIn("'Desde'", cmp_liquid)
        self.assertIn("'Da'", cmp_liquid)
        self.assertIn("'Vanaf'", cmp_liquid)


if __name__ == "__main__":
    unittest.main()
