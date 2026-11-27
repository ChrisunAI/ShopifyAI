import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import design, facts, goods, pages
from test_media_quality import write_png
from test_v3_brand_upgrade import make_dawn_base


class V4FlagshipDesignTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = demo.make_shop(self.root, "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def test_multi_tone_visual_system_unified_footer_collection_pills_and_pdp_proportions(self):
        base = make_dawn_base(self.root)
        blueprint = dict(
            shop_domain=self.store.shop,
            facts_version=1,
            mode="original",
            storefront=True,
            visual_system=dict(
                paper="#FAF8F4",
                surface="#EFE9DF",
                dark_surface="#1E181B",
                on_dark="#F7F4EE",
                ink="#231D20",
                accent="#752D3B",
                on_accent="#FFFFFF",
                accent_secondary="#B88B58",
                heading_font="editorial-serif",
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
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
            collection_hero=dict(
                eyebrow="Window Coverings",
                heading_override="All Window Coverings",
                fallback_description="Compare no-drill curtains and pleated shades tailored for calm bedrooms.",
                highlights="Free U.S. Shipping · 30-Day Returns · Tool-Free Mount",
                image="shopify://shop_images/collection-banner.jpg",
                pills=[
                    dict(label="All Styles", url="/collections/all"),
                    dict(label="Blackout Curtains", url="/collections/blackout-curtains"),
                    dict(label="Pleated Shades", url="/collections/pleated-shades"),
                ],
            ),
            home=[
                dict(
                    role="hero",
                    layout="full",
                    style_variant="editorial",
                    eyebrow="Tool-Free Architectural Light Control",
                    heading="Calm light for every room.",
                    body="No-drill curtains and pleated shades engineered for clean rental-safe setup.",
                    trust_note="Free U.S. Shipping · 30-Day Returns · Ships from Kentucky",
                    background="#1E181B",
                    foreground="#F7F4EE",
                    cta_background="#752D3B",
                    cta_foreground="#FFFFFF",
                    image="shopify://shop_images/hero-flagship.jpg",
                    scope_evidence=self.proof,
                    links=[
                        dict(label="Shop all styles", url="/collections/all"),
                        dict(label="Measuring guide", url="/pages/faq"),
                    ],
                ),
                dict(
                    role="value_bar",
                    background="#FFFFFF",
                    foreground="#231D20",
                    scope_evidence=self.proof,
                    items=[
                        dict(label="Free U.S. Shipping", subtext="1–2 day handling, 4–7 day transit", url="/policies/shipping-policy"),
                        dict(label="30-Day Returns", subtext="Straightforward mail returns", url="/policies/refund-policy"),
                        dict(label="No-Drill Install", subtext="Clean flat-frame mount", url="/collections/all"),
                        dict(label="Direct Support", subtext="Mon–Fri window sizing help", url="/pages/contact"),
                    ],
                ),
                dict(role="collection", heading="Best Sellers", collection="all", columns=3, scope_evidence=self.proof),
                dict(
                    role="story",
                    layout="image-first",
                    surface_tone="dark",
                    eyebrow="Material Craft",
                    heading="Woven texture that darkens cleanly.",
                    body="Multi-layer fabric blocks glare while keeping a tailored linen-look drape.",
                    highlights=[
                        "No rods or wall drilling required",
                        "Matte linen-look weave with soft drape",
                        "Measured to fit flat bedroom frames",
                    ],
                    background="#1E181B",
                    foreground="#F7F4EE",
                    image="shopify://shop_images/story-dark.jpg",
                    scope_evidence=self.proof,
                    links=[dict(label="Explore curtains", url="/collections/all")],
                ),
                dict(
                    role="faq_guide",
                    eyebrow="Fit & Measure",
                    heading="Measure before you order",
                    body="Measure the covered window width and height plus the clean flat frame edge.",
                    scope_evidence=self.proof,
                    faqs=[dict(question="Where should I measure?", answer="Measure outer mounting frame cleanly.")],
                ),
            ],
            product_gallery="thumbnail_slider",
            product_contact_page="contact",
        )
        design.build(self.store, base, blueprint)

        # 1. Brand CSS has multi-color tokens, unified :root font overrides, ambient mesh, and high-specificity unified dark footer
        brand_css = self.store.file("dawn-patch/assets/sf-brand.css").read_text(encoding="utf-8")
        for token in (
            "--sf-brand-surface: #EFE9DF",
            "--sf-brand-dark: #1E181B",
            "--sf-brand-accent-2: #B88B58",
            "--font-heading-family:",
            "--font-body-family:",
            "footer.footer .footer-block__heading",
            "footer.footer .footer-block__details-content .list-menu__item--link",
            "text-decoration: none !important",
            "clamp(2.2rem, 2.3vw, 2.85rem)",
        ):
            self.assertIn(token, brand_css)

        # 2. Native 4-column footer wired cleanly via footer_columns (sf_public_contact + 3 link_list blocks)
        footer_group = self.store.read("dawn-patch/sections/footer-group.json")
        footer_sec = footer_group["sections"]["footer"]
        self.assertEqual(
            footer_sec["block_order"],
            ["sf_public_contact", "sf_footer_col_1", "sf_footer_col_2", "sf_footer_col_3"],
        )
        self.assertEqual(footer_sec["blocks"]["sf_footer_col_1"]["type"], "link_list")
        self.assertEqual(footer_sec["blocks"]["sf_footer_col_1"]["settings"]["menu"], "footer-shop")

        # 3. Collection hero has custom heading_override + 3 category pills
        col_tpl = self.store.read("dawn-patch/templates/collection.json")
        banner = col_tpl["sections"]["banner"]
        self.assertEqual(banner["settings"]["heading_override"], "All Window Coverings")
        self.assertEqual(len(banner["block_order"]), 3)
        self.assertEqual(banner["blocks"]["pill1"]["settings"]["label"], "Blackout Curtains")

        # 4. PDP uses medium (55/45) buy-box balance, mobile_thumbnails=show, and tonal surface tabs
        pdp_tpl = self.store.read("dawn-patch/templates/product.json")
        self.assertEqual(pdp_tpl["sections"]["main"]["settings"]["media_size"], "medium")
        self.assertEqual(pdp_tpl["sections"]["main"]["settings"]["mobile_thumbnails"], "show")
        self.assertEqual(pdp_tpl["sections"]["sf_product_tabs"]["settings"]["background"], "#EFE9DF")

        # 5. Dark contrast story section carries highlights & dark tone
        idx_tpl = self.store.read("dawn-patch/templates/index.json")
        self.assertEqual(idx_tpl["sections"]["sf3"]["settings"]["surface_tone"], "dark")
        self.assertIn("No rods or wall drilling required", idx_tpl["sections"]["sf3"]["settings"]["highlights"])

    def test_two_tier_product_title_and_chinese_source_media_guards(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        src = "media/1688-chinese-sku.png"
        clean = "media/clean-studio-shade.png"
        write_png(self.store.file(src), 1000, 1000, color=(80, 80, 80))
        write_png(self.store.file(clean), 1200, 1200, color=(240, 236, 228))

        cat = goods.catalog(
            self.store,
            dict(
                shop_domain=self.store.shop,
                facts_version=1,
                inventory_evidence=self.proof,
                inventory_count=1,
                products=[
                    dict(
                        product_id="901",
                        sku="DV-901",
                        title="免打孔百叶遮光帘",
                        category="window-coverings",
                        variant_ids=["v1"],
                        source_images=[
                            dict(file=src, view="front", variant_id="v1", source_has_chinese_text=True),
                        ],
                    )
                ],
            ),
        )
        self.assertTrue(cat["products"][0]["sources"][0]["source_has_chinese_text"])

        # Optional quality flags reject garbled AI text or inconsistent studio styling when flagged False
        bad_media = dict(
            shop_domain=self.store.shop,
            facts_version=1,
            product_id="901",
            images=[
                dict(
                    file=clean,
                    source=src,
                    variant_id="v1",
                    view="front",
                    operation="composite",
                    alt="Pleated window shade in soft studio",
                    comparison_evidence=self.proof,
                    checks=dict(
                        shape=True,
                        color=True,
                        details=True,
                        quantity=True,
                        view=True,
                        crop=True,
                        no_foreign_text=True,
                        no_watermark=True,
                        no_garbled_text=False,
                        target_market_localized=True,
                        consistent_studio_style=True,
                    ),
                )
            ],
        )
        res = goods.review_media(self.store, bad_media)
        self.assertEqual(res["images"][0]["status"], "keep_original")

        # Two-tier title standard: reject bloated storefront title > 58 chars in live mode
        html_body = "<h2>Why it works</h2><p>Clean shade.</p><h2>Dimensions</h2><p>24 by 59 in.</p><h2>Care</h2><p>Wipe gently.</p>"
        base_listing_payload = dict(
            shop_domain=self.store.shop,
            facts_version=1,
            product_id="901",
            market="US",
            language="en",
            all_claims_checked=True,
            benchmark=dict(
                key_selling_points=["Mounting method", "Dimensions", "Light control"],
                application="Apply crisp two-tier title and scannable specs.",
            ),
            listing=dict(
                title="Peel-and-Stick No-Drill Pleated Blackout Window Shade Curtain for Bedroom 23.6 x 59.1 in",
                description_html=html_body,
                seo_title="No-Drill Peel-and-Stick Pleated Window Shade 24x59 in | Dozeveil",
                seo_description="Tool-free pleated window shade in 24 x 59 in with light-filtering and blackout options.",
            ),
        )
        with self.assertRaisesRegex(ValueError, "站内商品标题 title 过长"):
            goods.review_listing(self.store, base_listing_payload)

        # Reject noisy supplier symbols in title
        noisy = dict(base_listing_payload, listing=dict(base_listing_payload["listing"], title="Pleated Shade | SKU: 901"))
        with self.assertRaisesRegex(ValueError, "供应商货号"):
            goods.review_listing(self.store, noisy)

        # Accept concise storefront title + rich keyword SEO title
        clean_payload = dict(
            base_listing_payload,
            listing=dict(
                base_listing_payload["listing"],
                title='Pleated Window Shade (24" × 59")',
                seo_title="No-Drill Peel-and-Stick Pleated Window Shade 24×59 in | Dozeveil",
            ),
        )
        saved_listing = goods.review_listing(self.store, clean_payload)
        self.assertEqual(saved_listing["listing"]["title"], 'Pleated Window Shade (24" × 59")')

    def test_policy_prose_guards_free_shipping_summary_and_double_period_cleanup(self):
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        # Set company name ending with "Inc." and free shipping ($0 USD)
        f = self.store.read("store-facts.json")
        f["fields"]["company.legal_name"]["value"] = "Northshore Home Goods Inc."
        f["fields"]["market.US.shipping.fee"]["value"] = {"amount": 0, "currency": "USD"}
        self.store.write("store-facts.json", f)

        out = pages.auto_draft(self.store, "US", assortment="No-drill window coverings crafted for calmer rooms.")
        about_html = out["pages"]["about"]["body_html"]
        ship_html = out["pages"]["shipping"]["body_html"]
        privacy_html = out["pages"]["privacy"]["body_html"]

        # Double period "Inc.." automatically cleaned to "Inc."
        self.assertNotIn("Inc..", about_html)
        self.assertIn("Northshore Home Goods Inc.", about_html)
        # Summary card displays friendly "Free ($0 USD)" instead of raw "0 USD"
        self.assertIn("Free ($0 USD)", ship_html)
        # Privacy policy has rich complete paragraphs without dangling colons
        self.assertIn("billing and shipping addresses", privacy_html)

        # Guard rejects dangling colon, dangling semicolon, and broken lowercase fragment
        draft = self.store.read("pages/US.json")["draft"]
        draft_colon = dict(draft, pages=dict(draft["pages"]))
        draft_colon["pages"]["privacy"] = dict(
            draft["pages"]["privacy"],
            sections=dict(
                draft["pages"]["privacy"]["sections"],
                collection=dict(heading="Collection", paragraphs=["We collect the following categories of personal information:"]),
            ),
        )
        with self.assertRaisesRegex(ValueError, "冒号或分号"):
            pages.render(self.store, draft_colon, "US")

        draft_lower = dict(draft, pages=dict(draft["pages"]))
        draft_lower["pages"]["terms"] = dict(
            draft["pages"]["terms"],
            sections=dict(
                draft["pages"]["terms"]["sections"],
                rights=dict(heading="Rights", paragraphs=["explains how personal information is handled across the storefront."]),
            ),
        )
        with self.assertRaisesRegex(ValueError, "小写字母开头"):
            pages.render(self.store, draft_lower, "US")


if __name__ == "__main__":
    unittest.main()
