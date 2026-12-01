import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import demo
from shared import design, facts, pages, state
from shared.storage import Store, dump


class V105BrandUniquenessEngineTest(unittest.TestCase):
    def _make_dawn_base(self, root):
        base = pathlib.Path(root) / "dawn"
        for d in ("config", "sections", "templates", "layout"):
            (base / d).mkdir(parents=True)
        (base / "config/settings_schema.json").write_text(dump([{"name": "theme_info", "theme_name": "Dawn", "theme_version": "16.2.0"}]), encoding="utf-8")
        (base / "config/settings_data.json").write_text(dump({
            "current": {"page_width": 1200, "type_header_font": "assistant_n4", "type_body_font": "assistant_n4", "cart_type": "page"}
        }), encoding="utf-8")
        (base / "sections/header-group.json").write_text(dump({
            "type": "header",
            "sections": {"header": {"type": "header", "settings": {"logo_position": "middle-left"}}},
            "order": ["header"],
        }), encoding="utf-8")
        (base / "sections/main-product.liquid").write_text("<div>product</div>", encoding="utf-8")
        (base / "sections/footer.liquid").write_text("<footer>{{ powered_by_link }}</footer>", encoding="utf-8")
        (base / "sections/footer-group.json").write_text(dump({
            "type": "footer",
            "sections": {"footer": {"type": "footer", "blocks": {}, "block_order": [], "settings": {}}},
            "order": ["footer"],
        }), encoding="utf-8")
        (base / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
        (base / "templates/product.json").write_text(dump({"sections": {"main": {"type": "main-product", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["main"]}), encoding="utf-8")
        (base / "templates/collection.json").write_text(dump({"sections": {"banner": {"type": "main-collection-banner", "settings": {}}, "grid": {"type": "main-collection-product-grid", "settings": {}}}, "order": ["banner", "grid"]}), encoding="utf-8")
        (base / "templates/search.json").write_text(dump({"sections": {"main": {"type": "main-search", "settings": {}}}, "order": ["main"]}), encoding="utf-8")
        return base

    def test_same_category_stores_with_different_archetypes_produce_distinct_bones_fonts_headers_and_skins(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self._make_dawn_base(tmp)
            store_a = demo.make_shop(pathlib.Path(tmp) / "store-a", "US")
            demo.install_facts(store_a, "US")
            store_b = demo.make_shop(pathlib.Path(tmp) / "store-b", "US")
            demo.install_facts(store_b, "US")

            def build_with(store, archetype, accent, hero_layout):
                return design.build(store, base, {
                    "shop_domain": store.shop,
                    "facts_version": store.read("store-facts.json")["version"],
                    "mode": "original",
                    "storefront": True,
                    "visual_system": {
                        "archetype": archetype,
                        "paper": "#FFFFFF",
                        "surface": "#F5F5F3",
                        "ink": "#1E2320",
                        "accent": accent,
                        "on_accent": "#FFFFFF",
                    },
                    "discovery": {"columns_desktop": 4, "columns_mobile": "2", "image_ratio": "square"},
                    "home": [
                        {
                            "role": "hero", "layout": hero_layout, "background": "#1D2A24", "foreground": "#F8F7F4",
                            "image": "shopify://shop_images/hero.jpg",
                            "heading": "Calm Light Control", "body": "Tailored shades for restful sleep.",
                            "links": [{"label": "Shop All", "url": "/collections/all"}],
                            "scope_evidence": "evidence/merchant-fixture.txt",
                        },
                        {"role": "collection", "heading": "Featured", "collection": "all", "columns": 4, "scope_evidence": "evidence/merchant-fixture.txt"},
                        {
                            "role": "guide", "layout": "split", "background": "#F5F5F3", "foreground": "#1E2320",
                            "heading": "Sizing Guide", "body": "Measure glass width and height carefully.",
                            "items": [{"heading": "Measure", "body": "Check top, middle, bottom widths."}],
                            "scope_evidence": "evidence/merchant-fixture.txt",
                        },
                    ],
                    "product_gallery": "thumbnail_slider",
                })

            build_with(store_a, "quiet_luxury", "#1F3328", "full")
            build_with(store_b, "precision_studio", "#1E3A5F", "split")

            settings_a = json.loads(store_a.file("dawn-patch/config/settings_data.json").read_text(encoding="utf-8"))["current"]
            settings_b = json.loads(store_b.file("dawn-patch/config/settings_data.json").read_text(encoding="utf-8"))["current"]
            header_a = json.loads(store_a.file("dawn-patch/sections/header-group.json").read_text(encoding="utf-8"))
            header_b = json.loads(store_b.file("dawn-patch/sections/header-group.json").read_text(encoding="utf-8"))
            css_a = store_a.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")
            css_b = store_b.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")

            # Distinct container widths, Shopify native Webfonts, header logo positions, and CSS skins
            self.assertEqual(settings_a["page_width"], 1300)
            self.assertEqual(settings_b["page_width"], 1400)
            self.assertEqual(settings_a["type_header_font"], "cormorant_garamond_n5")
            self.assertEqual(settings_b["type_header_font"], "space_grotesk_n5")
            self.assertEqual(header_a["sections"]["header"]["settings"]["logo_position"], "top-center")
            self.assertEqual(header_b["sections"]["header"]["settings"]["logo_position"], "middle-left")
            self.assertIn("Quiet Luxury Gallery", css_a)
            self.assertIn("Quiet Luxury Spaced Uppercase Kicker", css_a)
            self.assertIn("Precision Studio", css_b)
            self.assertIn("Architectural Rule", css_b)

    def test_propose_designs_blocks_duplicate_archetypes_and_accepts_three_distinct_skeletons(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(pathlib.Path(tmp), "test-v105-prop.myshopify.com")
            state.initialize(store, "store.example", "demo")
            store.text("evidence/fact.txt", "confirmed\n")
            facts.update(store, {
                "brand.display_name": {"value": "BrandOne", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            }, 0)

            def make_opt(oid, arch, accent, typo):
                return {
                    "id": oid,
                    "archetype": arch,
                    "name": f"Option {oid}",
                    "style_summary": f"Summary {oid}",
                    "typography": typo,
                    "logo_concept": f"Logo {oid}",
                    "palette": {"paper": "#FFFFFF", "surface": "#F5F5F3", "ink": "#1E2320", "accent": accent, "on_accent": "#FFFFFF"},
                    "modules": [
                        {"role": "hero", "title": "Hero", "purpose": "Main", "image_plan": "Editorial hero"},
                        {"role": "value_bar", "title": "Trust", "purpose": "Terms"},
                        {"role": "collection", "title": "Shop", "purpose": "Products"},
                        {"role": "faq_guide", "title": "FAQ", "purpose": "Answers"},
                    ],
                }

            # Duplicate archetype rejected
            with self.assertRaisesRegex(ValueError, "不可重复使用同一设计原型"):
                design.propose_designs(store, {
                    "shop_domain": store.shop,
                    "facts_version": 1,
                    "options": [
                        make_opt("b1", "flagship_immersive", "#1F3328", "DM Serif / DM Sans"),
                        make_opt("b2", "flagship_immersive", "#1E3A5F", "Space Grotesk / Inter"),
                    ],
                })

            # Three genuinely distinct archetypes pass cleanly
            saved = design.propose_designs(store, {
                "shop_domain": store.shop,
                "facts_version": 1,
                "options": [
                    make_opt("b1", "flagship_immersive", "#1F3328", "DM Serif / DM Sans"),
                    make_opt("b2", "architectural_editorial", "#4A2E25", "Libre Baskerville / Inter"),
                    make_opt("b3", "quiet_luxury", "#1C242B", "Cormorant Garamond / Plus Jakarta Sans"),
                ],
            })
            self.assertEqual(len(saved["options"]), 3)

            prof = design.category_profile("home")
            self.assertEqual(len(prof["recommended_archetypes"]), 3)
            self.assertGreaterEqual(len(prof["homepage_flows"]), 4)

    def test_pages_auto_draft_brand_voice_and_custom_story_differentiate_same_category_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            store_a = demo.make_shop(pathlib.Path(tmp) / "voice-a", "US")
            demo.install_facts(store_a, "US")
            store_b = demo.make_shop(pathlib.Path(tmp) / "voice-b", "US")
            demo.install_facts(store_b, "US")

            out_a = pages.auto_draft(
                store_a, "US", category="home", voice="minimal",
                brand_story="Every shade in our studio catalog is cut to architectural tolerances for renters who value calm, glare-free bedrooms.",
            )
            out_b = pages.auto_draft(
                store_b, "US", category="home", voice="warm",
                brand_story="We started sourcing travel-ready blackout textiles after too many bright 5 AM hotel wakeups on family road trips.",
            )

            about_a = out_a["pages"]["about"]["body_html"]
            about_b = out_b["pages"]["about"]["body_html"]
            contact_a = out_a["pages"]["contact"]["body_html"]
            contact_b = out_b["pages"]["contact"]["body_html"]

            self.assertEqual(out_a["voice"], "minimal")
            self.assertEqual(out_b["voice"], "warm")
            self.assertIn("About Our Store", about_a)
            self.assertIn("The Idea Behind Our Brand", about_b)
            self.assertIn("cut to architectural tolerances", about_a)
            self.assertIn("bright 5 AM hotel wakeups", about_b)
            self.assertNotEqual(about_a, about_b)
            self.assertNotEqual(contact_a, contact_b)
            # Both still retain full GMC entity card & legal facts
            self.assertIn("sf-entity-box", about_a)
            self.assertIn("sf-entity-box", about_b)

            # Invalid voice rejected
            with self.assertRaisesRegex(ValueError, "品牌语调 voice 无效"):
                pages.auto_draft(store_a, "US", category="home", voice="loud_salesy")

            # Custom brand_story works in FR too
            store_fr = demo.make_shop(pathlib.Path(tmp) / "voice-fr", "FR")
            demo.install_facts(store_fr, "FR")
            out_fr = pages.auto_draft(
                store_fr, "FR", category="home",
                brand_story="Notre atelier sélectionne des rideaux occultants pensés pour les appartements lumineux en centre-ville.",
            )
            self.assertIn("appartements lumineux en centre-ville", out_fr["pages"]["about"]["body_html"])

    def test_v106_hero_h1_scale_mobile_footer_accordion_and_category_tile_guard(self):
        sections_css = (ROOT / "templates/dawn/assets/sf-sections.css").read_text(encoding="utf-8")
        self.assertIn("font-size: clamp(3rem, 3.5vw, 4.8rem);", sections_css)
        self.assertIn("aspect-ratio: 4 / 5;", sections_css)
        self.assertIn("min-height: 22rem;", sections_css)

        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        self.assertIn("metrics.h1FontSize > 58", browser_src)

        css = design.brand_styles({
            "archetype": "quiet_luxury",
            "paper": "#FFFFFF", "surface": "#F5F5F3", "ink": "#1E2320",
            "accent": "#1F3328", "on_accent": "#FFFFFF",
        })
        self.assertIn("footer.footer .sf-footer-acc__trigger", css)
        self.assertIn("footer.footer details.sf-footer-acc[open] .sf-footer-acc__icon::after", css)
        self.assertIn("grid-template-columns: minmax(0, 1fr);", css)
        self.assertIn(".announcement-bar__message", css)

        # Verify _patch_footer_liquid converts Dawn link_list into mobile accordion while preserving text contact block
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp) / "dawn"
            (base / "sections").mkdir(parents=True)
            dawn_footer = (
                "<footer>\n"
                "  {%- if block.settings.heading != blank -%}\n"
                "    <h2 class=\"footer-block__heading inline-richtext\">{{- block.settings.heading -}}</h2>\n"
                "  {%- endif -%}\n"
                "  {%- case block.type -%}\n"
                "    {%- when 'text' -%}\n"
                "      <div class=\"footer-block__details-content rte\">{{ block.settings.subtext }}</div>\n"
                "    {%- when 'link_list' -%}\n"
                "      {%- if block.settings.menu != blank -%}\n"
                "        <ul class=\"footer-block__details-content list-unstyled\">\n"
                "          {%- for link in block.settings.menu.links -%}<li><a href=\"{{ link.url }}\">{{ link.title }}</a></li>{%- endfor -%}\n"
                "        </ul>\n"
                "      {%- endif -%}\n"
                "  {%- endcase -%}\n"
                "  {%- for type in shop.enabled_payment_types -%}{{ type }}{%- endfor -%}\n"
                "  <small class=\"copyright__content\">{{ powered_by_link }}</small>\n"
                "</footer>\n"
                "{% schema %}{}{% endschema %}\n"
            )
            (base / "sections/footer.liquid").write_text(dawn_footer, encoding="utf-8")
            patched = design._patch_footer_liquid(base, {"payment.enabled_methods": ["PayPal", "Visa", "Mastercard"]})
            self.assertIn("block.type != 'link_list'", patched)
            self.assertIn('<details class="sf-footer-acc" open>', patched)
            self.assertIn('class="sf-footer-acc__trigger"', patched)
            self.assertIn('class="sf-footer-acc__icon"', patched)
            self.assertIn("window.matchMedia('(max-width: 749px)')", patched)
            self.assertNotIn("powered_by_link", patched)
            # Idempotent re-patch does not duplicate accordion or script
            (base / "sections/footer.liquid").write_text(patched, encoding="utf-8")
            patched_again = design._patch_footer_liquid(base, {"payment.enabled_methods": ["PayPal", "Visa", "Mastercard"]})
            self.assertEqual(patched_again.count("sf-footer-acc__trigger"), 1)
            self.assertEqual(patched_again.count("matchMedia('(max-width: 749px)')"), 1)


if __name__ == "__main__":
    unittest.main()
