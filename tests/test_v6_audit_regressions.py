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
                paper="#FAF4E8",
                surface="#EEDDD3",
                dark_surface="#38231F",
                on_dark="#FAF4E8",
                ink="#312520",
                accent="#8B453A",
                on_accent="#FFFFFF",
                accent_secondary="#C18B55",
                heading_font=heading_font,
                body_font=body_font,
                spacing="generous",
                button_shape="soft",
                ambient_effect="subtle-grain",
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
        self.assertIn("tile_col.products_count == 1 %}item{% else %}items{% endif %}", cat_liquid)

        col_hero = (root / "sections/sf-collection-hero.liquid").read_text(encoding="utf-8")
        self.assertIn("collection.image | default: section.settings.image", col_hero)
        self.assertIn("if collection.handle == 'all' or display_title == blank", col_hero)

        compare = (root / "sections/sf-compare-grid.liquid").read_text(encoding="utf-8")
        self.assertIn("card_product.price_varies", compare)
        self.assertIn("money_with_currency", compare)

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
