import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared import audit, design, facts, goods, pages, state
from shared.storage import Store, dump


class V9FullWorkflowAndProductEnrichmentTest(unittest.TestCase):
    def _make_store(self, tmp):
        store = Store(Path(tmp), "test-v9-demo.myshopify.com")
        state.initialize(store, "store.example", "demo")
        store.text("evidence/fact.txt", "confirmed\n")
        facts.update(store, {
            "brand.display_name": {"value": "Dozeveil", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            "market.US.language": {"value": "en", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
        }, 0)
        return store

    def test_recommend_product_attributes_us_imperial_and_eu_metric(self):
        us = goods.recommend_product_attributes(
            "window-coverings",
            title='Portable Travel 100% Blackout Suction Cup Curtain Panel, 50" x 78", Black',
            brand="Dozeveil",
            market="US",
            existing={"weight": 0.0, "sku": "1688-坏货号", "vendor": "Sun Zero"},
            sequence=1,
            variant_label="Black",
        )
        self.assertEqual(us["vendor"], "Dozeveil")
        self.assertEqual(us["weight_unit"], "lb")
        self.assertGreater(us["weight"], 1.35)  # 50x78 large panel scaled up
        self.assertEqual(us["packed_dimensions"]["unit"], "in")
        self.assertGreater(us["packed_dimensions"]["length"], 0)
        self.assertEqual(us["sku"], "DOZ-WND-001-BLA")
        self.assertIn("weight", us["estimated_fields"])
        self.assertIn("packed_dimensions", us["estimated_fields"])
        self.assertIn("sku", us["estimated_fields"])
        self.assertIn("What's Included", us["recommended_metafields"])

        de = goods.recommend_product_attributes(
            "electronics",
            title="100W 3-Port GaN Charger",
            brand="VoltCraft",
            market="DE",
            existing={"weight": 0.25, "weight_unit": "kg", "sku": "VLT-ELC-009"},
            sequence=9,
        )
        self.assertEqual(de["weight"], 0.25)
        self.assertEqual(de["weight_unit"], "kg")
        self.assertEqual(de["packed_dimensions"]["unit"], "cm")
        self.assertEqual(de["sku"], "VLT-ELC-009")
        self.assertNotIn("weight", de["estimated_fields"])
        self.assertNotIn("sku", de["estimated_fields"])
        self.assertIn("packed_dimensions", de["estimated_fields"])

    def test_competitor_brand_scrubbing_and_listing_guard(self):
        dirty = "Sun Zero Extreme Blackout technology blocks 100% of outside light."
        cleaned = goods.scrub_brand_names(dirty, "Dozeveil", ["Sun Zero"])
        self.assertIn("Dozeveil", cleaned)
        self.assertNotIn("Sun Zero", cleaned)

        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            goods.catalog(store, {
                "shop_domain": store.shop,
                "facts_version": 1,
                "products": [{
                    "product_id": "gid://shopify/Product/9001",
                    "sku": "DOZ-WND-001",
                    "title": "Sun Zero Blackout Curtain",
                    "category": "window-coverings",
                    "source_vendor": "Sun Zero",
                    "variant_ids": ["v1"],
                    "source_images": [],
                }],
            })
            base_payload = {
                "shop_domain": store.shop,
                "facts_version": 1,
                "product_id": "gid://shopify/Product/9001",
                "market": "US",
                "language": "en",
                "all_claims_checked": True,
                "listing": {
                    "title": "Travel Blackout Curtain (50\" x 78\")",
                    "description_html": "<h2>Highlights</h2><p>Sun Zero Extreme Blackout fabric.</p><h2>Specs</h2><p>Polyester.</p><h2>Install</h2><p>Suction cups.</p>",
                    "seo_title": "Portable Travel Blackout Suction Cup Curtain | Dozeveil",
                    "seo_description": "Block outside light anywhere with Dozeveil portable travel blackout curtains.",
                },
            }
            with self.assertRaisesRegex(ValueError, "Sun Zero"):
                goods.listing_record(store, base_payload)

            base_payload["listing"]["description_html"] = goods.scrub_brand_names(
                base_payload["listing"]["description_html"], "Dozeveil", ["Sun Zero"]
            )
            record = goods.listing_record(store, base_payload)
            self.assertIn("Dozeveil", record["listing"]["description_html"])

    def test_safe_patch_validates_enriched_product_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            with self.assertRaisesRegex(ValueError, "重量不可为 0"):
                goods.safe_patch(store, "p1", {}, {"weight": 0.0, "weight_unit": "lb"})
            with self.assertRaisesRegex(ValueError, "Vendor"):
                goods.safe_patch(store, "p1", {}, {"vendor": "Sun Zero"})
            with self.assertRaisesRegex(ValueError, "SKU"):
                goods.safe_patch(store, "p1", {}, {"sku": "1688-bad"})
            with self.assertRaisesRegex(ValueError, "打包尺寸"):
                goods.safe_patch(store, "p1", {}, {"packed_dimensions": {"length": 0, "width": 8, "height": 2, "unit": "in"}})

            # Valid enriched patch passes cleanly
            goods.safe_patch(store, "p1", {}, {
                "vendor": "Dozeveil",
                "product_type": "Window Shades",
                "tags": ["Blackout", "Travel Curtain"],
                "sku": "DOZ-WND-001-BLK",
                "weight": 1.69,
                "weight_unit": "lb",
                "packed_dimensions": {"length": 11.5, "width": 9.0, "height": 3.0, "unit": "in"},
                "requires_shipping": True,
                "metafields": {"material": "100% Polyester"},
            })

    def test_design_build_discovery_polishes_search_cart_and_blog_templates(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "dawn"
            (base / "templates").mkdir(parents=True)
            (base / "templates/collection.json").write_text(dump({
                "sections": {
                    "banner": {"type": "main-collection-banner", "settings": {}},
                    "product-grid": {"type": "main-collection-product-grid", "settings": {}},
                },
                "order": ["banner", "product-grid"],
            }), encoding="utf-8")
            (base / "templates/search.json").write_text(dump({
                "sections": {"main": {"type": "main-search", "settings": {}}},
                "order": ["main"],
            }), encoding="utf-8")
            (base / "templates/cart.json").write_text(dump({
                "sections": {
                    "cart-items": {"type": "main-cart-items", "settings": {"padding_top": 20, "padding_bottom": 20}},
                    "cart-footer": {"type": "main-cart-footer", "settings": {"padding_top": 20, "padding_bottom": 20}},
                },
                "order": ["cart-items", "cart-footer"],
            }), encoding="utf-8")
            (base / "templates/blog.json").write_text(dump({
                "sections": {"main": {"type": "main-blog", "settings": {"padding_top": 24, "padding_bottom": 24}}},
                "order": ["main"],
            }), encoding="utf-8")

            files = design.build_discovery(
                base,
                {"columns_desktop": 4, "columns_mobile": "2", "image_ratio": "square"},
                confirmed={"brand.display_name": "Dozeveil"},
                storefront=True,
            )
            search_doc = json.loads(files["templates/search.json"])
            self.assertTrue(search_doc["sections"]["main"]["settings"]["enable_filtering"])
            self.assertTrue(search_doc["sections"]["main"]["settings"]["enable_sorting"])
            self.assertIn("templates/cart.json", files)
            self.assertIn("templates/blog.json", files)
            cart_doc = json.loads(files["templates/cart.json"])
            self.assertEqual(cart_doc["sections"]["cart-items"]["settings"]["color_scheme"], "scheme-1")
            blog_doc = json.loads(files["templates/blog.json"])
            self.assertTrue(blog_doc["sections"]["main"]["settings"]["show_image"])

    def test_factory_cli_product_attrs_command(self):
        proc = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts/factory.py"), "product-attrs", "window-coverings",
                "--title", 'Blackout Curtain 50" x 78"', "--brand", "Dozeveil", "--market", "US", "--sequence", "2",
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["vendor"], "Dozeveil")
        self.assertEqual(data["sku"], "DOZ-WND-002")
        self.assertGreater(data["weight"], 0)
        self.assertEqual(data["weight_unit"], "lb")

    def test_browser_mjs_includes_contact_policy_search_cart_and_json_ld_brand_sku(self):
        src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        self.assertIn("/policies/contact-information", src)
        self.assertIn("'/search'", src)
        self.assertIn("'/cart'", src)
        self.assertIn("brand: brandVal.trim()", src)
        self.assertIn("sku: skuVal.trim()", src)
        self.assertIn("seo-robots", src)
        self.assertIn("seo-canonical", src)
        self.assertIn("空博客列表页", src)
        self.assertIn("3–5 篇", src)
        self.assertIn("localFixture ? 'P2' : 'P1'", src)
        self.assertIn("no_logo_overlay", goods.QUALITY_OPTIONAL_CHECKS)
        self.assertIn("no_third_party_brand", goods.QUALITY_OPTIONAL_CHECKS)

    def test_design_build_auto_wires_favicon_logo_and_drawer_cart_into_settings_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            base = Path(tmp) / "dawn"
            for d in ("config", "sections", "templates", "layout"):
                (base / d).mkdir(parents=True)
            (base / "config/settings_schema.json").write_text(dump([{"name": "theme_info", "theme_name": "Dawn", "theme_version": "16.2.0"}]), encoding="utf-8")
            (base / "config/settings_data.json").write_text(dump({"current": {"cart_type": "page", "animations_reveal_on_scroll": True}}), encoding="utf-8")
            (base / "sections/main-product.liquid").write_text("<div>product</div>", encoding="utf-8")
            (base / "sections/footer.liquid").write_text("<footer>{{ powered_by_link }}</footer>", encoding="utf-8")
            (base / "sections/footer-group.json").write_text(dump({"sections": {"footer": {"type": "footer", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["footer"]}), encoding="utf-8")
            (base / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
            (base / "templates/product.json").write_text(dump({"sections": {"main": {"type": "main-product", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["main"]}), encoding="utf-8")

            manifest = design.build(store, base, {
                "shop_domain": store.shop,
                "facts_version": 1,
                "mode": "original",
                "favicon": "shopify://shop_images/dozeveil-favicon.png",
                "logo": "shopify://shop_images/dozeveil-logo.png",
                "home": [
                    {
                        "role": "hero", "layout": "full", "background": "#1D2A24", "foreground": "#F8F7F4",
                        "heading": "Calm Light Control", "body": "Tailored shades for restful sleep.",
                        "links": [{"label": "Shop All", "url": "/collections/all"}],
                    },
                    {"role": "collection", "heading": "Featured", "collection": "all", "columns": 4},
                ],
                "product_gallery": "thumbnail_slider",
            })
            self.assertIn("config/settings_data.json", manifest["files"])
            patched = json.loads(store.file("dawn-patch/config/settings_data.json").read_text(encoding="utf-8"))
            self.assertEqual(patched["current"]["favicon"], "shopify://shop_images/dozeveil-favicon.png")
            self.assertEqual(patched["current"]["logo"], "shopify://shop_images/dozeveil-logo.png")
            self.assertEqual(patched["current"]["logo_width"], 130)
            self.assertEqual(patched["current"]["cart_type"], "page")  # storefront not enabled in minimal blueprint

    def test_mobile_first_responsive_css_and_scroll_height_guard(self):
        sections_css = (ROOT / "templates/dawn/assets/sf-sections.css").read_text(encoding="utf-8")
        policy_css = (ROOT / "templates/dawn/assets/sf-policy.css").read_text(encoding="utf-8")
        browser_js = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        self.assertIn("scroll-snap-type: x mandatory", sections_css)
        self.assertIn("min-height: clamp(44rem, 68svh, 52rem)", sections_css)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", sections_css)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", policy_css)
        self.assertIn("flex-wrap: nowrap", policy_css)
        self.assertIn("overflow-x: auto", policy_css)
        self.assertIn("font-size: 16px", sections_css)
        self.assertIn("max-height: 20rem", sections_css)
        self.assertIn("metrics.scrollHeight > 7600", browser_js)
        self.assertIn("smallMobileInputs", browser_js)
        self.assertIn("policySyncPairs", browser_js)
        self.assertIn("hasHeaderLogo", browser_js)
        self.assertIn("as seen on (?:forbes|vogue)", browser_js)
        self.assertIn("商品页发现模板占位词", browser_js)
        self.assertIn("aiClicheRegex", browser_js)

    def test_localized_product_attrs_blog_nav_and_audit_forbidden_brand_sync(self):
        fr_attrs = goods.recommend_product_attributes(
            "window-coverings", title="Rideau occultant", brand="MaisonClair", market="FR"
        )
        self.assertEqual(fr_attrs["product_type"], "Stores et rideaux")
        self.assertIn("Stores et rideaux", fr_attrs["tags"])
        self.assertNotIn("Window Shades", fr_attrs["tags"])

        nav = pages.build_navigation_plan(
            {"about": {"title": "À propos", "path": "/fr-fr/pages/about-us", "handle": "about-us"}},
            ["about"], "/fr-fr", language="fr",
        )
        legal_urls = [item["url"] for item in nav["footer_menus"]["company_and_legal"]]
        legal_titles = [item["title"] for item in nav["footer_menus"]["company_and_legal"]]
        self.assertIn("/fr-fr/blogs/blog", legal_urls)
        self.assertIn("Guides & Conseils", legal_titles)

        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            goods.catalog(store, {
                "shop_domain": store.shop,
                "facts_version": 1,
                "products": [{
                    "product_id": "gid://shopify/Product/9002",
                    "sku": "DOZ-WND-002",
                    "title": "Blackout Shade",
                    "category": "window-coverings",
                    "source_vendor": "Sun Zero",
                    "forbidden_brands": ["OldShopBrand"],
                    "variant_ids": ["v1"],
                    "source_images": [],
                }],
            })
            terms = audit._auto_forbidden_terms(store, "Dozeveil LLC")
            self.assertIn("Sun Zero", terms)
            self.assertIn("OldShopBrand", terms)


if __name__ == "__main__":
    unittest.main()
