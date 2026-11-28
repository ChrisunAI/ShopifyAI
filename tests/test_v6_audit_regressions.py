import tempfile
import unittest
from pathlib import Path

from scripts import check_dawn, demo
from shared import design, facts, pages
from test_v3_brand_upgrade import make_dawn_base


SAMPLE_DAWN_FOOTER_LIQUID = """<footer class="footer">
  <div class="footer__content-bottom">
    <div class="footer__column footer__column--info">
      {%- if section.settings.payment_enable -%}
        <div class="footer__payment">
          <ul class="list list-payment" role="list">
            {%- for type in shop.enabled_payment_types -%}
              <li class="list-payment__item">
                {{ type | payment_type_svg_tag: class: 'icon icon--full-color' }}
              </li>
            {%- endfor -%}
          </ul>
        </div>
      {%- endif -%}
    </div>
    <div class="footer__copyright caption">
      <small class="copyright__content">&copy; {{ 'now' | date: '%Y' }}, {{ shop.name | link_to: routes.root_url -}}</small>
      <small class="copyright__content">{{ powered_by_link }}</small>
    </div>
  </div>
</footer>
"""


class V6AuditRegressionsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = demo.make_shop(self.root, "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def _base_with_footer_liquid(self):
        base = make_dawn_base(self.root)
        (base / "sections/footer.liquid").write_text(SAMPLE_DAWN_FOOTER_LIQUID, encoding="utf-8")
        return base

    def _minimal_blueprint(self, *, heading_font="dawn-heading", body_font="dawn-body", home=None):
        return dict(
            shop_domain=self.store.shop,
            facts_version=1,
            mode="original",
            storefront=True,
            visual_system=dict(
                paper="#FFFFFF",
                surface="#F5F4F0",
                dark_surface="#38231F",
                on_dark="#FAF8F4",
                ink="#25211F",
                accent="#7D3E33",
                on_accent="#FFFFFF",
                accent_secondary="#B88B58",
                heading_font=heading_font,
                body_font=body_font,
                spacing="generous",
                button_shape="soft",
                ambient_effect="clean",
                footer_tone="dark",
            ),
            footer_columns=[
                dict(heading="Shop", menu="footer-shop"),
                dict(heading="Customer Care", menu="footer-care"),
                dict(heading="Company & Legal", menu="footer-legal"),
            ],
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
            home=home or [
                dict(
                    role="hero",
                    layout="full",
                    heading="Find the light you want.",
                    body="No-drill shades for everyday windows.",
                    background="#38231F",
                    foreground="#FAF4E8",
                    cta_background="#8B453A",
                    cta_foreground="#FFFFFF",
                    image="shopify://shop_images/hero-unique.jpg",
                    scope_evidence=self.proof,
                    links=[dict(label="Shop all", url="/collections/all")],
                ),
                dict(role="collection", heading="Shop all", collection="all", columns=3, scope_evidence=self.proof),
                dict(
                    role="faq_guide",
                    heading="Measuring guide",
                    body="Measure width and height before ordering.",
                    image="shopify://shop_images/guide-unique.jpg",
                    scope_evidence=self.proof,
                    faqs=[dict(question="How to measure?", answer="Measure outer frame.")],
                ),
            ],
            product_gallery="thumbnail_slider",
            product_contact_page="contact",
        )

    def test_footer_liquid_patches_confirmed_card_icons_and_removes_powered_by(self):
        f = self.store.read("store-facts.json")
        f["fields"]["payment.enabled_methods"]["value"] = ["PayPal", "Credit/Debit card by PayPal"]
        f["fields"]["market.US.payment_methods"]["value"] = ["PayPal", "Credit/Debit card by PayPal"]
        self.store.write("store-facts.json", f)

        base = self._base_with_footer_liquid()
        manifest = design.build(self.store, base, self._minimal_blueprint())
        self.assertIn("sections/footer.liquid", manifest["files"])

        patched = self.store.file("dawn-patch/sections/footer.liquid").read_text(encoding="utf-8")
        self.assertNotIn("powered_by_link", patched)
        self.assertIn("assign sf_confirmed_types = 'paypal,visa,master,american_express,discover' | split: ','", patched)
        self.assertIn("for type in sf_payment_types", patched)

        # Verify check_dawn overlay accepts patched sections/footer.liquid
        draft = self.root / "draft-overlay"
        overlaid = check_dawn.overlay_patch(self.store, draft, "16.2.0")
        self.assertIn("sections/footer.liquid", overlaid)

        # Idempotent re-patch when base already has patched footer.liquid
        (base / "sections/footer.liquid").write_text(patched, encoding="utf-8")
        design.build(self.store, base, self._minimal_blueprint())
        repatched = self.store.file("dawn-patch/sections/footer.liquid").read_text(encoding="utf-8")
        self.assertEqual(repatched.count("assign sf_payment_types"), 2)

        # Never fabricate credit cards when only PayPal is confirmed
        confirmed_paypal_only = {"payment.enabled_methods": ["PayPal"], "market.US.payment_methods": ["PayPal"]}
        self.assertEqual(design._confirmed_payment_types(confirmed_paypal_only), ["paypal"])

    def test_dawn_font_inheritance_has_no_css_self_reference_cycle(self):
        base = self._base_with_footer_liquid()
        design.build(self.store, base, self._minimal_blueprint(heading_font="dawn-heading", body_font="dawn-body"))
        css = self.store.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")
        self.assertIn("--sf-font-heading: var(--font-heading-family);", css)
        self.assertIn("--sf-font-body: var(--font-body-family);", css)
        self.assertNotIn("--font-heading-family: var(--font-heading-family);", css)
        self.assertNotIn("--font-body-family: var(--font-body-family);", css)
        # Sort dropdown double-caret guard & high-specificity checked pill
        self.assertIn("-webkit-appearance: none;", css)
        self.assertIn("main .product-form__input--pill input[type='radio']:checked + label", css)

    def test_check_home_rejects_duplicate_images_across_sections(self):
        base = self._base_with_footer_liquid()
        bp = self._minimal_blueprint(
            home=[
                dict(
                    role="hero",
                    layout="full",
                    heading="Hero",
                    body="Hero copy.",
                    background="#38231F",
                    foreground="#FAF4E8",
                    cta_background="#8B453A",
                    cta_foreground="#FFFFFF",
                    image="shopify://shop_images/hero-only.jpg",
                    scope_evidence=self.proof,
                    links=[dict(label="Shop", url="/collections/all")],
                ),
                dict(
                    role="category_grid",
                    heading="Shop by style",
                    scope_evidence=self.proof,
                    categories=[
                        dict(title="Soft", url="/collections/all", image="shopify://shop_images/shared-room.jpg"),
                        dict(title="Dark", url="/collections/all", image="shopify://shop_images/dark-room.jpg"),
                    ],
                ),
                dict(
                    role="compare",
                    heading="Compare",
                    scope_evidence=self.proof,
                    cards=[
                        dict(heading="A", body="Desc A", url="/collections/all", image="shopify://shop_images/shared-room.jpg"),
                        dict(heading="B", body="Desc B", url="/collections/all", image="shopify://shop_images/other-room.jpg"),
                    ],
                ),
                dict(
                    role="faq_guide",
                    heading="Guide",
                    body="How to measure cleanly.",
                    scope_evidence=self.proof,
                    faqs=[dict(question="Q?", answer="A.")],
                ),
            ]
        )
        with self.assertRaisesRegex(ValueError, "重复使用了同一张图片"):
            design.build(self.store, base, bp)

    def test_confirmed_logo_asset_recorded_on_design_proposals(self):
        f = self.store.read("store-facts.json")
        f["fields"]["brand.logo_asset"] = facts.make_record(
            "brand/2026-11-26/dozeveil-dv-monogram-capital-d.png",
            "merchant",
            "confirmed",
            self.proof,
            actor="merchant",
        )
        self.store.write("store-facts.json", f)
        payload = dict(
            shop_domain=self.store.shop,
            facts_version=1,
            options=[
                dict(
                    id="opt1",
                    name="Clay",
                    style_summary="Warm clay",
                    typography="Cormorant / Work Sans",
                    logo_concept="Reuse confirmed monogram",
                    palette=dict(paper="#FAF4E8", ink="#312520", accent="#8B453A", on_accent="#FFFFFF"),
                    modules=[
                        dict(role="hero", title="Hero", purpose="Main banner", image_plan="Custom sunlit window"),
                        dict(role="value_bar", title="Trust", purpose="Promises"),
                        dict(role="collection", title="Shop", purpose="Grid"),
                        dict(role="faq_guide", title="FAQ", purpose="Measure"),
                    ],
                ),
                dict(
                    id="opt2",
                    name="Moss",
                    style_summary="Cool moss",
                    typography="Instrument Serif / Inter",
                    logo_concept="Reuse confirmed monogram",
                    palette=dict(paper="#FAF7EF", ink="#202C24", accent="#456451", on_accent="#FFFFFF"),
                    modules=[
                        dict(role="hero", title="Hero", purpose="Main banner", image_plan="Custom morning window"),
                        dict(role="value_bar", title="Trust", purpose="Promises"),
                        dict(role="collection", title="Shop", purpose="Grid"),
                        dict(role="faq_guide", title="FAQ", purpose="Measure"),
                    ],
                ),
            ],
        )
        record = design.propose_designs(self.store, payload)
        self.assertEqual(record["confirmed_logo_asset"], "brand/2026-11-26/dozeveil-dv-monogram-capital-d.png")

    def test_liquid_templates_and_css_fixes(self):
        root = Path(__file__).resolve().parents[1] / "templates/dawn"
        sections_css = (root / "assets/sf-sections.css").read_text(encoding="utf-8")
        self.assertIn(".sf-lookbook__mosaic--count-4 .sf-lookbook__tile:nth-child(4)", sections_css)
        self.assertIn(".sf-lookbook__mosaic--count-5 .sf-lookbook__tile--lead", sections_css)
        self.assertIn(".sf-lookbook__bar {\n  margin-top: auto;", sections_css)
        self.assertIn(".sf-cat-tile__bottom {\n  margin-top: auto;", sections_css)

        cat_liquid = (root / "sections/sf-category-grid.liquid").read_text(encoding="utf-8")
        self.assertIn("request.locale.iso_code", cat_liquid)
        self.assertIn("assign sf_unit = 'item'", cat_liquid)
        self.assertIn("assign sf_unit = 'article'", cat_liquid)

        col_hero = (root / "sections/sf-collection-hero.liquid").read_text(encoding="utf-8")
        self.assertIn("collection.image | default: section.settings.image", col_hero)
        self.assertIn("if collection.handle == 'all' or display_title == blank", col_hero)

        compare = (root / "sections/sf-compare-grid.liquid").read_text(encoding="utf-8")
        self.assertIn("card_product.price_varies", compare)
        self.assertIn("money_with_currency", compare)
        self.assertIn("À partir de", compare)

        # Light/tinted contrast fixes for newsletter status & story eyebrow, plus contact card
        self.assertIn(".sf-newsletter__status--ok { color: #1b5e36; }", sections_css)
        self.assertIn(".sf-newsletter--tone-dark .sf-newsletter__status--ok { color: #9be5b4; }", sections_css)
        story_css = (root / "assets/sf-story.css").read_text(encoding="utf-8")
        self.assertIn(".sf-story--tone-dark .sf-story__eyebrow", story_css)
        policy_css = (root / "assets/sf-policy.css").read_text(encoding="utf-8")
        self.assertIn(".contact.page-width--narrow", policy_css)

    def test_non_english_pdp_specs_and_homepage_defaults_localized(self):
        fr_store = demo.make_shop(self.root, "FR")
        demo.install_facts(fr_store, "FR")
        base = self._base_with_footer_liquid()
        # Add related-products section to product.json fixture to test ratio & columns sync
        prod = design.shopify_json(base / "templates/product.json")
        prod["sections"]["related"] = dict(
            type="related-products",
            settings=dict(columns_desktop=4, products_to_show=4, image_ratio="adapt", show_secondary_image=False),
        )
        prod["order"].append("related")
        (base / "templates/product.json").write_text(design.dump(prod), encoding="utf-8")

        bp = dict(
            shop_domain=fr_store.shop,
            facts_version=1,
            mode="original",
            storefront=True,
            brief=dict(category="apparel"),
            visual_system=dict(
                paper="#FAF8F4", surface="#EFE9DF", dark_surface="#1E181B", on_dark="#F7F4EE",
                ink="#231D20", accent="#752D3B", on_accent="#FFFFFF", accent_secondary="#B88B58",
                heading_font="editorial-serif", body_font="modern-grotesk", spacing="generous", button_shape="pill",
            ),
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="portrait"),
            product_tabs=dict(tabs=[
                dict(title="Détails", type="description"),
                dict(title="Caractéristiques", type="specs"),
                dict(title="Livraison & Retours", type="shipping_returns"),
            ]),
            home=[
                dict(
                    role="hero", layout="full", heading="Mode durable", body="Pièces essentielles.",
                    background="#1E181B", foreground="#F7F4EE", cta_background="#752D3B", cta_foreground="#FFFFFF",
                    image="shopify://shop_images/fr-hero.jpg", scope_evidence=self.proof,
                    links=[dict(label="Voir tout", url="/collections/all")],
                ),
                dict(
                    role="category_grid", heading="Catégories", scope_evidence=self.proof,
                    categories=[
                        dict(title="Hauts", url="/collections/all", image="shopify://shop_images/fr-c1.jpg"),
                        dict(title="Robes", url="/collections/all", image="shopify://shop_images/fr-c2.jpg"),
                    ],
                ),
                dict(
                    role="lookbook", heading="Lookbook", scope_evidence=self.proof,
                    tiles=[
                        dict(caption="Matin", image="shopify://shop_images/fr-l1.jpg", url="/collections/all"),
                        dict(caption="Midi", image="shopify://shop_images/fr-l2.jpg", url="/collections/all"),
                        dict(caption="Soir", image="shopify://shop_images/fr-l3.jpg", url="/collections/all"),
                    ],
                ),
                dict(
                    role="faq_guide", heading="Guide des tailles", body="Prenez vos mesures.",
                    scope_evidence=self.proof, faqs=[dict(question="Quelle taille ?", answer="Taille normale.")],
                ),
                dict(role="newsletter", scope_evidence=self.proof),
            ],
            product_gallery="thumbnail_slider",
            product_contact_page="contact",
        )
        design.build(fr_store, base, bp)

        idx = fr_store.read("dawn-patch/templates/index.json")
        self.assertEqual(idx["sections"]["sf1"]["blocks"]["cat0"]["settings"]["cta_label"], "Découvrir")
        self.assertEqual(idx["sections"]["sf2"]["blocks"]["tile0"]["settings"]["link_label"], "Voir le produit")
        self.assertEqual(idx["sections"]["sf4"]["settings"]["button_label"], "S'inscrire")

        pdp = fr_store.read("dawn-patch/templates/product.json")
        specs = pdp["sections"]["sf_product_tabs"]["blocks"]["tab1"]["settings"]
        self.assertIn("fabric: Tissu et composition", specs["metafield_keys"])
        self.assertEqual(specs["brand_label"], "Marque")
        # Related products synced to portrait & 3 columns
        rel = pdp["sections"]["related"]["settings"]
        self.assertEqual(rel["image_ratio"], "portrait")
        self.assertEqual(rel["columns_desktop"], 3)
        self.assertTrue(rel["show_secondary_image"])

        # Global contact form & button radius synced in sf-brand.css (pill buttons keep 0.8rem inputs)
        css = fr_store.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")
        self.assertIn("--buttons-radius: 999px;", css)
        self.assertIn("--inputs-radius: 0.8rem;", css)
        self.assertIn(".contact .contact__button .button", css)

    def test_gmc_return_label_restocking_fee_and_extended_shipping_proposals(self):
        from shared import rules
        f = self.store.read("store-facts.json")
        f["fields"]["market.US.returns.label_source"] = facts.make_record(
            "Prepaid label for defective items; customer-provided label for change-of-mind returns",
            "merchant", "confirmed", self.proof, actor="merchant",
        )
        f["fields"]["market.US.returns.restocking_fee"] = facts.make_record(
            "None ($0)", "merchant", "confirmed", self.proof, actor="merchant",
        )
        self.store.write("store-facts.json", f)
        out = pages.auto_draft(self.store, "US")
        ret_html = out["pages"]["returns"]["body_html"]
        about_html = out["pages"]["about"]["body_html"]
        self.assertIn("Return shipping label:", ret_html)
        self.assertIn("Restocking fee: None ($0).", ret_html)
        self.assertNotIn("everyday home essentials", about_html)

        # Extended cross-border & local shipping proposals (CA / AU / CN->US)
        self.assertEqual(rules.shipping_proposal("CA", "CA", "CAD")["carriers"], ["Canada Post", "UPS"])
        self.assertEqual(rules.shipping_proposal("AU", "AU", "AUD")["carriers"], ["Australia Post"])
        self.assertEqual(rules.shipping_proposal("CN", "US", "USD")["transit_days"], [7, 14])
        self.assertEqual(rules.shipping_proposal("CN", "US", "USD")["carriers"], ["YunExpress"])

    def test_free_shipping_prose_business_days_and_delivery_casing(self):
        f = self.store.read("store-facts.json")
        f["fields"]["market.US.shipping.fee"]["value"] = {"amount": "0", "currency": "USD"}
        f["fields"]["market.US.shipping.business_days"]["value"] = ["Mon", "Tue", "Wed", "Thu", "Fri"]
        f["fields"]["market.US.returns.starts_from"]["value"] = "Delivery"
        self.store.write("store-facts.json", f)

        # PDP Shipping & Returns tab displays Free ($0 USD) instead of raw 0 USD
        base = self._base_with_footer_liquid()
        design.build(self.store, base, self._minimal_blueprint())
        pdp = self.store.read("dawn-patch/templates/product.json")
        ship_body = pdp["sections"]["sf_product_tabs"]["blocks"]["tab_shipping"]["settings"]["shipping_body"]
        self.assertIn("Free ($0 USD)", ship_body)
        self.assertNotIn("fee: 0 USD", ship_body)

        # Policy prose formats Free ($0 USD), Monday–Friday, and lowercase "of delivery" / "from delivery"
        out = pages.auto_draft(self.store, "US")
        ship_html = out["pages"]["shipping"]["body_html"]
        ret_html = out["pages"]["returns"]["body_html"]
        faq_html = out["pages"]["faq"]["body_html"]
        self.assertIn("Standard shipping fee: Free ($0 USD).", ship_html)
        self.assertIn("Monday–Friday", ship_html)
        self.assertIn("of delivery.", ret_html)
        self.assertNotIn("of Delivery.", ret_html)
        self.assertIn("from delivery", faq_html)


if __name__ == "__main__":
    unittest.main()
