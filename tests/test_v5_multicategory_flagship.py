import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import check_dawn, demo
from shared import design, goods
from test_v3_brand_upgrade import make_dawn_base

ROOT = Path(__file__).resolve().parents[1]


class V5MultiCategoryFlagshipTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = demo.make_shop(self.root, "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def test_category_profiles_adapt_style_ratio_shots_and_specs_across_8_verticals(self):
        expected_ratios = {
            "apparel": "portrait",
            "jewelry": "portrait",
            "electronics": "square",
            "beauty": "square",
            "kitchen": "square",
            "pet": "square",
            "outdoor": "square",
            "home": "square",
        }
        for cat, ratio in expected_ratios.items():
            prof = design.category_profile(cat)
            self.assertEqual(prof["category"], cat)
            self.assertEqual(prof["image_ratio"], ratio)
            self.assertGreaterEqual(len(prof["benchmarks"]), 3)
            self.assertGreaterEqual(len(prof["spec_metafields"]), 4)
            self.assertEqual(len(prof["shot_guide"]), 5)

        # Alias mapping & specific shot guides
        self.assertEqual(design.category_profile("skincare")["category"], "beauty")
        self.assertEqual(design.category_profile("tech")["category"], "electronics")
        self.assertEqual(design.category_profile("fashion")["image_ratio"], "portrait")
        self.assertIn("4:5", design.category_profile("apparel")["shot_guide"][0])
        self.assertIn("power", dict(design.category_profile("electronics")["spec_metafields"]))
        self.assertIn("key_ingredients", dict(design.category_profile("beauty")["spec_metafields"]))
        self.assertIn("fabric", dict(design.category_profile("apparel")["spec_metafields"]))

        # Verify all 12 SHOT_GUIDES in goods.py have 5 distinct briefs
        self.assertGreaterEqual(len(goods.SHOT_GUIDES), 12)
        for cat, shots in goods.SHOT_GUIDES.items():
            self.assertEqual(len(shots), 5, f"Category {cat} shot guide must have 5 shots")

        # Verify factory.py category-profile CLI works end-to-end
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/factory.py"), "category-profile", "electronics"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
        )
        cli_data = json.loads(proc.stdout)
        self.assertEqual(cli_data["category"], "electronics")
        self.assertEqual(cli_data["recommended_fonts"]["heading_font"], "geometric-sans")

    def test_complete_10_module_flagship_ecommerce_homepage_and_check_dawn_overlay(self):
        base = make_dawn_base(self.root)
        blueprint = dict(
            shop_domain=self.store.shop,
            facts_version=1,
            mode="original",
            storefront=True,
            brief=dict(category="electronics"),
            visual_system=dict(
                paper="#F8F9FA",
                surface="#ECEFF3",
                dark_surface="#131820",
                on_dark="#F5F7FA",
                ink="#161C24",
                accent="#1F4F8B",
                on_accent="#FFFFFF",
                accent_secondary="#D4743B",
                heading_font="geometric-sans",
                body_font="modern-grotesk",
                spacing="generous",
                button_shape="soft",
                ambient_effect="soft-mesh",
                footer_tone="dark",
            ),
            footer_columns=[
                dict(heading="Shop", menu="footer-shop"),
                dict(heading="Customer Care", menu="footer-care"),
                dict(heading="Company & Legal", menu="footer-legal"),
            ],
            discovery=dict(columns_desktop=4, columns_mobile="2", image_ratio="square"),
            collection_hero=dict(
                eyebrow="Power & Charging",
                heading_override="GaN Chargers & Cables",
                fallback_description="Compact high-efficiency USB-C charging gear engineered for desk and travel.",
                highlights="Free U.S. Shipping · 30-Day Returns · Universal USB-C PD",
                pills=[
                    dict(label="All Gear", url="/collections/all"),
                    dict(label="Wall Chargers", url="/collections/chargers"),
                    dict(label="USB-C Cables", url="/collections/cables"),
                ],
            ),
            home=[
                dict(
                    role="hero",
                    layout="full",
                    style_variant="editorial",
                    eyebrow="GaN Fast Charging Series",
                    heading="One charger for every device.",
                    body="Compact 100W multi-port USB-C power built for clean desks and lighter carry-ons.",
                    trust_note="Free U.S. Shipping · 30-Day Returns · Multi-Device USB-C PD",
                    background="#131820",
                    foreground="#F5F7FA",
                    cta_background="#1F4F8B",
                    cta_foreground="#FFFFFF",
                    image="shopify://shop_images/tech-hero.jpg",
                    scope_evidence=self.proof,
                    links=[
                        dict(label="Shop chargers", url="/collections/chargers"),
                        dict(label="Compare output", url="/collections/all"),
                    ],
                ),
                dict(
                    role="value_bar",
                    background="#FFFFFF",
                    foreground="#161C24",
                    scope_evidence=self.proof,
                    items=[
                        dict(label="Free U.S. Shipping", subtext="1–2 day dispatch", url="/policies/shipping-policy"),
                        dict(label="30-Day Returns", subtext="Easy mail returns", url="/policies/refund-policy"),
                        dict(label="GaN Thermal Control", subtext="Compact cool operation"),
                        dict(label="Direct Tech Support", subtext="Mon–Fri compatibility help", url="/pages/contact"),
                    ],
                ),
                dict(
                    role="category_grid",
                    eyebrow="Shop by Category",
                    heading="Build your power kit",
                    subtitle="Choose compact wall blocks, braided cables, or magnetic travel stands.",
                    cta_label="Shop all gear",
                    cta_url="/collections/all",
                    aspect_ratio="square",
                    background="#F8F9FA",
                    foreground="#161C24",
                    scope_evidence=self.proof,
                    categories=[
                        dict(tag="Fast Charge", title="Wall Chargers", subtitle="65W to 100W multi-port GaN", collection="chargers", image="shopify://shop_images/cat-chargers.jpg"),
                        dict(tag="Braided", title="USB-C Cables", subtitle="Durable 100W PD cords", collection="cables", image="shopify://shop_images/cat-cables.jpg"),
                        dict(tag="Travel", title="Desk & Travel", subtitle="Foldable stands and kits", collection="travel", image="shopify://shop_images/cat-travel.jpg"),
                    ],
                ),
                dict(
                    role="feature_grid",
                    layout_style="pillars",
                    surface_tone="tinted",
                    eyebrow="Engineered Specs",
                    heading="Power without the brick",
                    background="#ECEFF3",
                    foreground="#161C24",
                    scope_evidence=self.proof,
                    items=[
                        dict(metric="100W", title="Laptop-Ready Output", body="Single-port USB-C PD powers laptops and tablets at full rated speed."),
                        dict(metric="3 Ports", title="Smart Load Sharing", body="Dual USB-C plus USB-A dynamically allocates current across devices."),
                        dict(icon="shield", title="Active Heat Monitoring", body="Multi-point thermal sensors protect connected batteries overnight."),
                        dict(icon="clock", title="Foldable Prongs", body="Flush folding plug slips cleanly into tech pouches without scratching gear."),
                    ],
                ),
                dict(role="collection", heading="Best Sellers", collection="all", columns=4, scope_evidence=self.proof),
                dict(
                    role="story",
                    layout="image-first",
                    surface_tone="dark",
                    eyebrow="Industrial Design",
                    heading="Compact GaN architecture, built to travel.",
                    body="High-density gallium nitride components shrink wall adapter volume while maintaining steady thermal stability.",
                    highlights=[
                        "Matte scratch-resistant polycarbonate shell",
                        "Universal 100–240V input for international trips",
                        "Individually tested for steady voltage delivery",
                    ],
                    background="#131820",
                    foreground="#F5F7FA",
                    image="shopify://shop_images/tech-story.jpg",
                    scope_evidence=self.proof,
                    links=[dict(label="Explore chargers", url="/collections/chargers")],
                ),
                dict(
                    role="lookbook",
                    eyebrow="In Everyday Setup",
                    heading="Designed for desks and carry-ons",
                    cta_label="Explore all",
                    cta_url="/collections/all",
                    background="#F8F9FA",
                    foreground="#161C24",
                    scope_evidence=self.proof,
                    tiles=[
                        dict(tag="Home Desk", caption="Minimalist laptop workstation", image="shopify://shop_images/look-1.jpg", url="/collections/chargers"),
                        dict(tag="Carry-On", caption="One pouch for phone, tablet and laptop", image="shopify://shop_images/look-2.jpg", url="/collections/travel"),
                        dict(tag="Nightstand", caption="Clutter-free overnight charge", image="shopify://shop_images/look-3.jpg", url="/collections/cables"),
                        dict(tag="Cafe Work", caption="Compact outlet fit in tight spaces", image="shopify://shop_images/look-4.jpg", url="/collections/chargers"),
                    ],
                ),
                dict(
                    role="faq_guide",
                    eyebrow="Compatibility Guide",
                    heading="Choose the right wattage",
                    body="Check your laptop or tablet USB-C PD wattage before selecting a single- or multi-port adapter.",
                    cta_label="Ask compatibility support",
                    cta_url="/pages/contact",
                    background="#ECEFF3",
                    foreground="#161C24",
                    scope_evidence=self.proof,
                    faqs=[
                        dict(question="Will 100W charge a 14-inch laptop and phone together?", answer="Yes, power splits dynamically across active USB-C ports."),
                        dict(question="Does it require a special cable for 100W?", answer="Use a 5A E-Marker USB-C cable rated for 100W PD."),
                    ],
                ),
                dict(
                    role="newsletter",
                    surface_tone="dark",
                    eyebrow="Dispatch Notes",
                    heading="New releases & setup guides",
                    body="Receive occasional product restock alerts and practical charging compatibility tips.",
                    placeholder="Enter your email address",
                    button_label="Join list",
                    note="Unsubscribe anytime. See our Privacy Policy for details.",
                    background="#131820",
                    foreground="#F5F7FA",
                    cta_background="#1F4F8B",
                    cta_foreground="#FFFFFF",
                    scope_evidence=self.proof,
                ),
            ],
            product_gallery="thumbnail_slider",
            product_contact_page="contact",
        )
        manifest = design.build(self.store, base, blueprint)

        # Verify all 4 brand-new Liquid sections are included in manifest & overlay cleanly via check_dawn
        for rel in (
            "sections/sf-category-grid.liquid",
            "sections/sf-feature-grid.liquid",
            "sections/sf-lookbook.liquid",
            "sections/sf-newsletter.liquid",
        ):
            self.assertIn(rel, manifest["files"])
        draft = self.root / "draft-overlay"
        overlaid = check_dawn.overlay_patch(self.store, draft, "16.2.0")
        self.assertEqual(overlaid, set(manifest["files"]))

        # Verify index.json contains all 9 flagship sections in order
        idx = self.store.read("dawn-patch/templates/index.json")
        section_types = [idx["sections"][k]["type"] for k in idx["order"]]
        self.assertEqual(
            section_types,
            [
                "sf-hero",
                "sf-value-bar",
                "sf-category-grid",
                "sf-feature-grid",
                "featured-collection",
                "sf-story",
                "sf-lookbook",
                "sf-faq-guide",
                "sf-newsletter",
            ],
        )

        # Verify category-aware PDP specs metafields automatically picked electronics keys (power, compatibility, weight...)
        pdp = self.store.read("dawn-patch/templates/product.json")
        specs_mf = pdp["sections"]["sf_product_tabs"]["blocks"]["tab_specs"]["settings"]["metafield_keys"]
        self.assertIn("power: Power & Output", specs_mf)
        self.assertIn("compatibility: Compatibility", specs_mf)
        self.assertNotIn("light_control", specs_mf)

        # Verify Cart Drawer & Related Products styling is included in sf-brand.css
        brand_css = self.store.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")
        self.assertIn(".cart-drawer .drawer__inner", brand_css)
        self.assertIn(".cart-drawer .cart__checkout-button", brand_css)
        self.assertIn(".related-products__heading", brand_css)


if __name__ == "__main__":
    unittest.main()
