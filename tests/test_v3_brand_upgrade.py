import json
import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import delivery, design, facts, goods, pages, rules, state
from shared.storage import dump, now
from test_media_quality import write_png


def make_dawn_base(root):
    base = Path(root) / "dawn"
    for folder in ("config", "sections", "layout", "templates"):
        (base / folder).mkdir(parents=True, exist_ok=True)
    (base / "config/settings_schema.json").write_text(
        dump([dict(name="theme_info", theme_name="Dawn", theme_version="16.2.0")]), encoding="utf-8"
    )
    (base / "sections/main-product.liquid").touch()
    (base / "sections/footer-group.json").write_text(
        dump(dict(
            name="Footer", type="footer",
            sections=dict(
                footer=dict(
                    type="footer",
                    blocks=dict(
                        shop_col=dict(type="link_list", settings=dict(heading="Shop", menu="shop")),
                        care_col=dict(type="link_list", settings=dict(heading="Customer Care", menu="care")),
                    ),
                    block_order=["shop_col", "care_col"],
                    settings=dict(payment_enable=False),
                ),
                sfPublicContact=dict(type="sf-footer-contact", settings=dict(email="old@example.com")),
            ),
            order=["footer", "sfPublicContact"],
        )),
        encoding="utf-8",
    )
    (base / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
    (base / "templates/product.json").write_text(
        dump(dict(
            sections=dict(
                main=dict(
                    type="main-product",
                    blocks=dict(
                        vendor=dict(type="text", settings=dict(text="{{ product.vendor }}")),
                        title=dict(type="title", settings={}),
                        price=dict(type="price", settings={}),
                        variant_picker=dict(type="variant_picker", settings={}),
                        quantity_selector=dict(type="quantity_selector", settings={}),
                        buy_buttons=dict(type="buy_buttons", settings={}),
                        description=dict(type="description", settings={}),
                        share=dict(type="share", settings={}),
                    ),
                    block_order=["vendor", "title", "price", "variant_picker", "quantity_selector", "buy_buttons", "description", "share"],
                    settings=dict(gallery_layout="stacked"),
                )
            ),
            order=["main"],
        )),
        encoding="utf-8",
    )
    (base / "templates/collection.json").write_text(
        dump(dict(
            sections=dict(
                banner=dict(type="main-collection-banner", settings=dict(show_collection_image=False)),
                product_grid=dict(type="main-collection-product-grid", settings=dict(show_secondary_image=False)),
            ),
            order=["banner", "product_grid"],
        )),
        encoding="utf-8",
    )
    (base / "templates/search.json").write_text(
        dump(dict(sections=dict(main=dict(type="main-search", settings={})), order=["main"])),
        encoding="utf-8",
    )
    return base


class V3BrandUpgradeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = demo.make_shop(self.root, "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def test_compliant_footer_embeds_entity_and_contact_inside_footer_columns(self):
        base = make_dawn_base(self.root)
        blueprint = dict(
            shop_domain=self.store.shop, facts_version=1, mode="original", storefront=True,
            visual_system=dict(
                paper="#F6F3EC", ink="#1E2521", accent="#244234", on_accent="#FFFFFF",
                heading_font="editorial-serif", body_font="modern-grotesk", spacing="generous", button_shape="soft",
            ),
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="square"),
            collection_hero=dict(
                eyebrow="No-Drill Window Collection",
                fallback_description="Compare blackout and light-filtering styles designed for clean tool-free installation.",
                highlights="Free U.S. Shipping · 30-Day Returns · Ships from Kentucky",
                image="shopify://shop_images/collection-banner.png",
            ),
            home=[
                dict(
                    role="hero", layout="full", eyebrow="Renter-Friendly Light Control",
                    heading="Darker rooms, zero drilling.",
                    body="Tailored window coverings crafted for calm bedrooms and clean tool-free setup.",
                    trust_note="Free U.S. Shipping · 30-Day Returns · Tool-Free Mount",
                    background="#1E2B25", foreground="#FFFFFF",
                    cta_background="#FFFFFF", cta_foreground="#1E2B25",
                    image="shopify://shop_images/flagship-hero.png", scope_evidence=self.proof,
                    links=[dict(label="Shop all styles", url="/collections/all")],
                ),
                dict(role="value_bar", scope_evidence=self.proof, items=[
                    dict(label="Free U.S. Shipping", subtext="1–2 day handling, 4–7 day transit", url="/pages/shipping-policy"),
                    dict(label="30-Day Returns", subtext="Hassle-free support", url="/pages/return-refund-policy"),
                    dict(label="Direct Support", subtext="Mon–Fri help", url="/pages/contact"),
                ]),
                dict(role="collection", heading="Best Sellers", collection="all", columns=3, scope_evidence=self.proof),
                dict(role="faq_guide", eyebrow="Measuring Guide", heading="Measure with confidence",
                     body="Measure full window opening and mounting frame before ordering.",
                     scope_evidence=self.proof,
                     faqs=[dict(question="How do I measure?", answer="Measure width and height cleanly.")]),
            ],
            product_gallery="thumbnail_slider",
            product_contact_page="contact",
            product_tabs=dict(
                tabs=[
                    dict(type="description", title="Product Details"),
                    dict(type="specs", title="Specifications", rows=[
                        dict(label="Mounting", value="No-drill hook-and-loop"),
                        dict(label="Light Control", value="Room darkening"),
                    ]),
                    dict(type="richtext", title="Fit & Care", body="Measure clean flat surface.\nWipe gently with damp cloth."),
                    dict(type="shipping_returns", title="Shipping & Returns"),
                    dict(type="faq", title="Product FAQ", faqs=[
                        dict(question="Will it damage rental trim?", answer="Clean smooth surfaces release cleanly when removed carefully."),
                    ]),
                ]
            ),
        )
        manifest = design.build(self.store, base, blueprint)

        # 1. Footer compliance: contact + legal entity inside footer blocks (above copyright), NO dangling sfPublicContact
        footer_group = self.store.read("dawn-patch/sections/footer-group.json")
        self.assertNotIn("sfPublicContact", footer_group["sections"])
        self.assertEqual(footer_group["order"], ["footer"])
        footer_sec = footer_group["sections"]["footer"]
        self.assertTrue(footer_sec["settings"]["payment_enable"])
        self.assertEqual(footer_sec["block_order"][0], "sf_public_contact")
        contact_blk = footer_sec["blocks"]["sf_public_contact"]
        self.assertEqual(contact_blk["type"], "text")
        values = facts.confirmed(self.store.read("store-facts.json"))
        self.assertIn(values["company.legal_name"], contact_blk["settings"]["subtext"])
        self.assertIn(f'mailto:{values["company.support_email"]}', contact_blk["settings"]["subtext"])
        self.assertIn(values["company.public_contact_address"], contact_blk["settings"]["subtext"])

        # 2. Product page: cramped description removed from main-product right column, full-width sf_product_tabs below
        product_tpl = self.store.read("dawn-patch/templates/product.json")
        main_blocks = product_tpl["sections"]["main"]["blocks"]
        self.assertNotIn("description", main_blocks)
        self.assertIn("sf_support", main_blocks)
        self.assertEqual(product_tpl["order"][:2], ["main", "sf_product_tabs"])
        tabs_sec = product_tpl["sections"]["sf_product_tabs"]
        self.assertEqual(tabs_sec["type"], "sf-product-tabs")
        self.assertEqual(len(tabs_sec["block_order"]), 5)
        self.assertIn("sections/sf-product-tabs.liquid", manifest["files"])

        # 3. Collection page: brand sf-collection-hero + show_secondary_image=True
        col_tpl = self.store.read("dawn-patch/templates/collection.json")
        self.assertEqual(col_tpl["sections"]["banner"]["type"], "sf-collection-hero")
        self.assertEqual(col_tpl["sections"]["banner"]["settings"]["image"], "shopify://shop_images/collection-banner.png")
        self.assertTrue(col_tpl["sections"]["product_grid"]["settings"]["show_secondary_image"])
        self.assertIn("sections/sf-collection-hero.liquid", manifest["files"])

        # 4. Hero & Value bar upgrades
        idx_tpl = self.store.read("dawn-patch/templates/index.json")
        self.assertEqual(idx_tpl["sections"]["sf0"]["settings"]["layout"], "full")
        self.assertIn("Free U.S. Shipping", idx_tpl["sections"]["sf0"]["settings"]["trust_note"])
        self.assertEqual(idx_tpl["sections"]["sf1"]["blocks"]["item0"]["settings"]["icon"], "shipping")
        self.assertEqual(idx_tpl["sections"]["sf1"]["blocks"]["item1"]["settings"]["icon"], "returns")
        self.assertEqual(idx_tpl["sections"]["sf1"]["blocks"]["item2"]["settings"]["icon"], "support")

    def test_collapsible_faq_rich_about_summary_cards_and_dangling_copy_guard(self):
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        out = pages.auto_draft(self.store, "US", assortment="No-drill blackout curtains and pleated shades for bedrooms and rentals.")
        faq_html = out["pages"]["faq"]["body_html"]
        about_html = out["pages"]["about"]["body_html"]
        ship_html = out["pages"]["shipping"]["body_html"]

        # Collapsible HTML5 FAQ accordions with 7 rich Q&As
        self.assertIn('<div class="sf-faq-list">', faq_html)
        self.assertGreaterEqual(faq_html.count('<details class="sf-faq-item"'), 7)
        self.assertIn('<summary class="sf-faq-q"><h2>', faq_html)
        self.assertIn('<div class="sf-related-links"><ul>', faq_html)

        # Rich 4-section About Us
        self.assertGreaterEqual(about_html.count("<h2>"), 4)
        self.assertIn("No-drill blackout curtains", about_html)

        # At-a-glance summary grid on Shipping policy
        self.assertIn('<div class="sf-summary-grid">', ship_html)
        self.assertIn("sf-summary-card", ship_html)

        # Polish localization & localized navigation
        pl_store = demo.make_shop(self.root / "pl", "US")
        demo.install_facts(pl_store, "US")
        f = pl_store.read("store-facts.json")
        f["fields"]["market.US.language"]["value"] = "pl"
        pl_store.write("store-facts.json", f)
        pl_out = pages.auto_draft(pl_store, "US")
        self.assertEqual(pl_out["navigation_plan"]["header_menu"][0]["title"], "Strona główna")
        self.assertEqual(pl_out["navigation_plan"]["header_menu"][1]["title"], "Wszystkie produkty")
        self.assertIn("Polityka dostawy", pl_out["pages"]["shipping"]["title"])

        # Dangling truncated sentence guard ("See our")
        with self.assertRaisesRegex(ValueError, "截断"):
            pages.text_value("For full shipping timelines and cancellations. See our", "terms.delivery")

    def test_gmc_delivery_contains_complete_registration_shipping_and_returns_tables(self):
        store = demo.make_shop(self.root / "gmc", "US")
        demo.rehearsal(store, "US")
        guide = (store.file("delivery/v1/GMC_填写指引.md")).read_text(encoding="utf-8")
        bundle = store.read("delivery/v1/GMC_商家资料.json")

        # All 4 streamlined GMC UI steps + final sync reminder present (without plugin tutorial)
        for expected in (
            "第 1 步：GMC 注册开户",
            "第 2 步：完善商家信息",
            "第 3 步：配置配送政策",
            "第 4 步：配置退货政策",
            "订单截止时间",
            "订单处理时间（天）",
            "运送时间（天）",
            "退货政策的网址*",
            "重新上架费",
            "退款处理时间（天数）",
            "将 Shopify 店铺与 GMC 关联并同步产品",
        ):
            self.assertIn(expected, guide, f"Missing GMC guide section/field: {expected}")
        self.assertNotIn("Google Shopping Feed", guide)
        card_html = (store.file("delivery/v1/GMC_一键复制填写卡.html")).read_text(encoding="utf-8")
        self.assertIn("copy-btn", card_html)
        self.assertIn("将 Shopify 店铺与 GMC 关联并同步产品", card_html)
        self.assertNotIn("Google Shopping Feed", card_html)

        self.assertIn("gmc_shipping_setup", bundle)
        self.assertIn("gmc_return_setup", bundle)
        self.assertIn("US", bundle["gmc_shipping_setup"])
        self.assertEqual(bundle["gmc_shipping_setup"]["US"]["min_handling_days"], 1)
        self.assertEqual(bundle["gmc_shipping_setup"]["US"]["max_transit_days"], 7)
        self.assertTrue(bundle["gmc_return_setup"]["US"]["return_address"])
        self.assertTrue(bundle["gmc_return_setup"]["US"]["return_policy_url"].startswith("https://"))

        # Shipping proposal pre-populates GMC return defaults cleanly
        prop = rules.shipping_proposal("US", "US", "USD")
        self.assertIn("restocking_fee", prop)
        self.assertIn("return_label_source", prop)
        self.assertIn("refund_timeline", prop)
        self.assertIn("transit_business_days", prop)

    def test_operational_fact_updates_do_not_invalidate_goods_and_collage_aspect_ratio_blocked(self):
        run = self.store.read("run-state.json")
        self.store.write("run-state.json", dict(run, mode="live"))
        src = "media/orig-square.png"
        tall_collage = "media/tall-collage.png"
        good = "media/clean-square.png"
        write_png(self.store.file(src), 800, 800, color=(80, 80, 80))
        write_png(self.store.file(tall_collage), 500, 1400, color=(90, 90, 90))
        write_png(self.store.file(good), 1000, 1000, color=(100, 100, 100))

        goods.catalog(self.store, dict(
            shop_domain=self.store.shop, facts_version=1,
            inventory_evidence=self.proof, inventory_count=1,
            products=[dict(product_id="501", sku="DV-501", title="Blackout Curtain", category="window-coverings",
                           variant_ids=["v1"], source_images=[dict(file=src, view="front", variant_id="v1")])],
        ))
        # Extreme vertical stacked collage rejected in live mode
        with self.assertRaisesRegex(ValueError, "画幅比例失衡"):
            goods.review_media(self.store, dict(
                shop_domain=self.store.shop, facts_version=1, product_id="501",
                images=[dict(file=tall_collage, source=src, variant_id="v1", view="front", operation="composite",
                             alt="Blackout curtain", comparison_evidence=self.proof,
                             checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True))],
            ))
        # Updating brand.logo_asset or payment.live_enabled bumps facts_version to 2, yet goods at v1 stays valid!
        facts.update(self.store, {
            "brand.logo_asset": facts.make_record("brand/logo.png", "merchant", "confirmed", self.proof, actor="员工"),
        }, 1)
        res = goods.review_media(self.store, dict(
            shop_domain=self.store.shop, facts_version=1, product_id="501",
            images=[dict(file=good, source=src, variant_id="v1", view="front", operation="composite",
                         alt="Blackout curtain", comparison_evidence=self.proof,
                         checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True))],
        ))
        self.assertEqual(res["images"][0]["status"], "verified")


if __name__ == "__main__":
    unittest.main()
