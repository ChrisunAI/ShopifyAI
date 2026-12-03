"""Isolated fixtures for testing live-mode gates against reserved-domain shops."""
from pathlib import Path
from tempfile import TemporaryDirectory

from shared import design, goods, state
from shared.storage import dump, now
from test_media_quality import install_product_samples, write_png


def install_sample_selection(store, proof, ids=("42", "43")):
    sample_ids = install_product_samples(store, ids)
    version = store.read("store-facts.json")["version"]
    store.write("goods/sample-selection.json", dict(shop_domain=store.shop, facts_version=version,
                                                    selection_id="test-samples", product_ids=sample_ids))
    state.approve(store, "C", "employee", proof, version, "test-samples")
    return sample_ids


def install_design(store, proof, target, snapshot):
    version = store.read("store-facts.json")["version"]
    with TemporaryDirectory() as folder:
        base = Path(folder)
        for name in ("config", "sections", "layout", "templates"):
            (base / name).mkdir()
        (base / "config/settings_schema.json").write_text(dump([dict(name="theme_info", theme_name="Dawn",
                                                                     theme_version="15.4.1")]), encoding="utf-8")
        (base / "sections/main-product.liquid").touch()
        (base / "sections/footer-group.json").write_text(dump(dict(
            name="Footer group", type="footer", sections=dict(footer=dict(type="footer")), order=["footer"])), encoding="utf-8")
        (base / "layout/theme.liquid").write_text("<head></head>", encoding="utf-8")
        (base / "templates/product.json").write_text(dump(dict(sections=dict(main=dict(type="main-product")), order=["main"])), encoding="utf-8")
        for page, kind in (("collection", "main-collection-product-grid"), ("search", "main-search")):
            (base / f"templates/{page}.json").write_text(dump(dict(sections=dict(main=dict(type=kind)), order=["main"])), encoding="utf-8")
        blueprint = dict(shop_domain=store.shop, facts_version=version, mode="original", storefront=True,
            visual_system=dict(paper="#faf8f3", ink="#232323", accent="#274831", on_accent="#ffffff",
                               heading_font="editorial-serif", body_font="system-sans", spacing="generous", button_shape="soft"),
            discovery=dict(columns_desktop=3, columns_mobile="2", image_ratio="adapt"),
            brief=dict(audience="Gift buyers", category="Ceramics", art_direction="Clay vessels in daylight",
                       navigation="Shop by vessel", product_focus="Finish and scale", mobile="Stacked product imagery"),
            home=[dict(role="hero", layout="split", heading="Rivage", background="#ffffff", foreground="#171717",
                       image="shopify://shop_images/bowl.png", image_rights_ref=proof, scope_evidence=proof,
                       links=[dict(url="/collections/bowls", label="Shop bowls")]),
                  dict(role="collection", heading="Bowls", collection="bowls", scope_evidence=proof),
                  dict(role="guide", layout="stack", heading="Size guide", body="Check the bowl diameter.",
                       background="#ffffff", foreground="#171717", scope_evidence=proof)], product_gallery="thumbnail")
        manifest = design.build(store, base, blueprint)
    previews = {}
    for page_index, page in enumerate(("home", "product")):
        for width in (390, 1440):
            ref = f"design/{page}-{width}.png"
            write_png(store.file(ref), width, 640, color=(20, 40, 80 + page_index))
            previews[f"{page}_{width}"] = ref
    logo = "design/logo.png"
    write_png(store.file(logo), 128, 128)
    store.write("design/selection.json", dict(shop_domain=store.shop, facts_version=version, theme_id=target,
        theme_snapshot=snapshot, role="unpublished", direction="Daylight ceramics", logo=logo, logo_rights=proof,
        product_id="42", product_path="/products/bol", blueprint_sha256=manifest["blueprint_sha256"], previews=previews))
    state.approve(store, "B", "employee", proof, version, target)


def complete_catalog(case, ids):
    for key in ids:
        sample = goods.require_product_sample(case.store, key)
        after = dict(sample["listing"], media=sample["approved_media"])
        pending = case.prepare("product_content", key, {}, after, "Shopify 后台 / 商品", case.proof,
                               live_impact_evidence=case.proof)
        case.verify(pending["id"], after, case.proof, now())
        goods.complete_product(case.store, dict(shop_domain=case.store.shop, product_id=key,
            facts_version=case.store.read("store-facts.json")["version"], action_id=pending["id"], after=after,
            variant_evidence={"v-" + key: case.proof}))
