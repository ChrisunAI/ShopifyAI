import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from scripts import demo
from shared import actions, goods


def write_png(path, width=600, height=600, color=(219, 190, 110)):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + bytes(color) * width) * height))
        + chunk(b"IEND", b""))


def install_product_samples(store, ids=("42", "43")):
    """Synthetic catalogue and reviewed samples for isolated workflow tests."""
    version = store.read("store-facts.json")["version"]
    language = store.read("store-facts.json")["fields"]["market.FR.language"]["value"]
    binding = dict(shop_domain=store.shop, facts_version=version)
    evidence = "evidence/sample-catalogue.txt"
    store.text(evidence, "Synthetic fixture: complete catalogue and merchant usage rights")
    products = []
    for index, key in enumerate(ids):
        source = f"media/{key}-source.png"
        write_png(store.file(source), color=(70, 80, index))
        products.append(dict(product_id=key, sku="BOWL-" + key, title="Bol " + key, category="home",
                             variant_ids=["v-" + key], source_images=[dict(file=source, view="front",
                             variant_id="v-" + key, source_kind="merchant_photo", rights_evidence=evidence)]))
    goods.catalog(store, dict(**binding, inventory_evidence=evidence, inventory_count=len(products), products=products))
    for product in products:
        key = product["product_id"]
        images = []
        for number, shot in enumerate(goods.SHOT_GUIDES["home"]):
            generated = f"media/{key}-{number}.png"
            write_png(store.file(generated), color=(80, number, ids.index(key)))
            images.append(dict(file=generated, source=product["source_images"][0]["file"], variant_id="v-" + key,
                               generator="ImageGen", generation_evidence=evidence, shot_brief=shot,
                               view="front", operation="composite", alt=f"Bol {key} – {shot}",
                               comparison_evidence=evidence,
                               checks=dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True)))
        goods.review_media(store, dict(**binding, product_id=key, images=images))
        title = product["title"]
        listing = dict(title=title, description_html=f"<p>{title}</p>", seo_title=title, seo_description=title)
        extra = {}
        claims = {k: [dict(text=title, evidence=evidence)] for k in listing}
        if store.read("run-state.json")["mode"] == "live":
            headings = ["Matière", "Dimensions", "Entretien"]
            listing["description_html"] += "".join(f"<h2>{heading}</h2><p>{title}</p>" for heading in headings)
            claims["description_html"].extend(dict(text=heading, evidence=evidence) for heading in headings)
            extra["benchmark"] = dict(rank_status="unverified", application="Synthetic application",
                sources=[dict(url=f"https://www.amazon.fr/dp/{asin}", brand=brand, takeaway="Synthetic observation",
                              evidence=evidence) for asin, brand in [("B000000001", "A"), ("B000000002", "B")]])
        goods.review_listing(store, dict(**binding, product_id=key, listing=listing, market="FR", language=language,
            all_claims_checked=True, field_evidence=claims, **extra))
    return list(ids)


class MediaQualityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = demo.make_shop(Path(temp.name), "FR")
        demo.install_facts(self.store, "FR")
        write_png(self.store.file("media/sand-source.png"))
        write_png(self.store.file("media/ink-source.png"), color=(37, 40, 44))
        write_png(self.store.file("media/sand-edit.png"), color=(218, 186, 102))
        self.store.text("evidence/side-by-side.txt", "Synthetic visual review fixture")
        self.products = {
            "shop_domain": self.store.shop, "facts_version": 1,
            "products": [{"product_id": "42", "sku": "BOWL", "title": "Bowl",
                          "variant_ids": ["sand", "ink"],
                          "source_images": [
                              {"file": "media/sand-source.png", "view": "front", "variant_id": "sand"},
                              {"file": "media/ink-source.png", "view": "front", "variant_id": "ink"},
                          ]}],
        }
        self.payload = {"shop_domain": self.store.shop, "facts_version": 1, "product_id": "42",
                        "images": [{"source": "media/sand-source.png", "file": "media/sand-edit.png",
                                    "variant_id": "sand", "view": "front", "operation": "background",
                                    "alt": "Sand bowl", "comparison_evidence": "evidence/side-by-side.txt",
                                    "checks": dict.fromkeys(("shape", "color", "details", "quantity", "view", "crop"), True)}]}

    def test_plan_reports_missing_variant_photo_and_keeps_source(self):
        self.products["products"][0]["source_images"].pop()
        result = goods.catalog(self.store, self.products)
        item, = result["products"]
        self.assertEqual(item["missing_variant_photos"], ["ink"])
        self.assertEqual(item["shots"][0]["source"], "media/sand-source.png")

    def test_generated_edit_requires_original_of_same_variant_and_angle(self):
        goods.catalog(self.store, self.products)
        item, = self.payload["images"]
        item["source"] = "media/ink-source.png"
        with self.assertRaisesRegex(ValueError, "变体"):
            goods.review_media(self.store, self.payload)
        item["source"] = "media/sand-source.png"
        item["view"] = "back"
        with self.assertRaisesRegex(ValueError, "角度"):
            goods.review_media(self.store, self.payload)

    def test_review_fallback_and_feed_origin(self):
        goods.catalog(self.store, self.products)
        accepted = goods.review_media(self.store, self.payload)["images"][0]
        self.assertEqual(accepted["dimensions"], [600, 600])
        self.assertEqual(accepted["status"], "verified")
        self.assertFalse(accepted["feed_eligible"])
        self.payload["images"][0]["checks"]["color"] = False
        rejected = goods.review_media(self.store, self.payload)["images"][0]
        self.assertEqual(rejected["status"], "keep_original")
        self.assertEqual(rejected["use_file"], "media/sand-source.png")

    def test_pending_product_write_rejects_fake_or_stale_media_audit(self):
        from shared import state
        proof = "evidence/merchant-fixture.txt"
        state.approve(self.store, "C", "test", proof, 1, "sample")
        kwargs = dict(kind="product_content", target="42", before={"media": []},
                      desired={"media": [{"file": "media/sand-edit.png", "variant_id": "sand", "alt": "Sand bowl",
                                          "source": "media/sand-source.png", "comparison_evidence": proof, "status": "verified"}]},
                      location="Shopify 后台 / 商品 42", backup=proof)
        with self.assertRaises(ValueError):
            actions.prepare(self.store, **kwargs)
        goods.catalog(self.store, self.products)
        review = goods.review_media(self.store, self.payload)
        kwargs["desired"]["media"] = review["approved_media"]
        self.assertEqual(actions.prepare(self.store, **kwargs)["status"], "prepared")
        write_png(self.store.file("media/sand-edit.png"), color=(250, 40, 40))
        with self.assertRaisesRegex(ValueError, "文件已更改"):
            actions.prepare(self.store, **kwargs)

    def test_preparing_new_gallery_can_replace_or_keep_shopify_media(self):
        from shared import state
        proof = "evidence/merchant-fixture.txt"
        state.approve(self.store, "C", "test", proof, 1, "sample")
        goods.catalog(self.store, self.products)
        approved = goods.review_media(self.store, self.payload)["approved_media"]
        old_image = {"media_id": "shopify-media-existing", "variant_id": "ink"}
        # Default replace_media=True allows replacing supplier originals with verified ImageGen sets
        replaced = actions.prepare(self.store, "product_content", "42", {"media": [old_image]},
                                   {"media": approved, "replace_media": True}, "Shopify 后台 / 图库", proof)
        self.assertEqual(replaced["status"], "prepared")
        # Explicit replace_media=False still enforces keeping existing images
        with self.assertRaisesRegex(ValueError, "保留现有"):
            actions.prepare(self.store, "product_content", "42", {"media": [old_image]},
                            {"media": approved, "replace_media": False}, "Shopify 后台 / 图库", proof)

    def test_complete_product_revalidates_every_generated_file_and_verified_write(self):
        from shared import state
        from shared.storage import now
        store = self.store
        install_product_samples(store, ["42", "43"])
        proof = "evidence/sample-catalogue.txt"
        state.approve(store, "C", "test", proof, 1, "sample")
        for key in ["42", "43"]:
            sample = goods.require_product_sample(store, key)
            after = dict(sample["listing"], media=sample["approved_media"])
            task = actions.prepare(store, "product_content", key, {"media": []}, after, "fixture", proof)
            payload = dict(shop_domain=store.shop, facts_version=1, product_id=key, after=after,
                action_id=task["id"], variant_evidence={"v-" + key: proof})
            with self.assertRaisesRegex(ValueError, "回读"):
                goods.complete_product(store, payload)
            actions.verify(store, task["id"], after, proof, now())
            goods.complete_product(store, payload)
            if key == "42":
                with self.assertRaisesRegex(ValueError, "缺少证据"):
                    goods.require_catalog_complete(store)
        self.assertEqual(goods.require_catalog_complete(store), ["42", "43"])
        write_png(store.file("media/43-4.png"), color=(99, 4, 99))
        with self.assertRaisesRegex(ValueError, "更改"):
            goods.require_catalog_complete(store)

    def test_sample_rejects_missing_fields_duplicate_purposes_and_shortage(self):
        install_product_samples(self.store, ["42"])
        record = self.store.read(goods.product_file("42", "listing"))
        record["listing"]["seo_description"] += " 含中文残留"
        with self.assertRaisesRegex(ValueError, "中文"):
            goods.review_listing(self.store, record)
        del record["listing"]["seo_description"]
        with self.assertRaisesRegex(ValueError, "SEO"):
            goods.review_listing(self.store, record)
        review = self.store.read(goods.review_path("42"))
        review["images"][1]["shot_brief"] = review["images"][0]["shot_brief"]
        goods.review_media(self.store, review)
        with self.assertRaisesRegex(ValueError, "不同镜头"):
            goods.require_product_sample(self.store, "42")
        review["images"] = review["images"][:1]
        goods.review_media(self.store, review)
        with self.assertRaisesRegex(ValueError, "缺图"):
            goods.require_product_sample(self.store, "42")

    def test_live_review_defaults_to_authorized_and_blocks_explicitly_restricted(self):
        # 店铺已上架商品图默认具备合法使用权，无需额外 rights_evidence 文件即可在 live 模式通过
        goods.catalog(self.store, self.products)
        run = self.store.read("run-state.json")
        run["mode"] = "live"
        self.store.write("run-state.json", run)
        self.payload["images"][0]["checks"].update(no_foreign_text=True, no_watermark=True)
        result = goods.review_media(self.store, self.payload)
        self.assertEqual(result["images"][0]["status"], "verified")
        # 仅当显式标记为 restricted / revoked 时拦截
        self.products["products"][0]["source_images"][0]["source_kind"] = "restricted"
        goods.catalog(self.store, self.products)
        with self.assertRaisesRegex(ValueError, "受限|撤销"):
            goods.review_media(self.store, self.payload)

    def test_market_reviews_are_independent_and_checked_on_completion(self):
        from shared import state
        from shared.storage import now
        store = self.store
        facts = store.read("store-facts.json")
        facts["fields"]["market.US.language"] = dict(facts["fields"]["market.FR.language"], value="en")
        store.write("store-facts.json", facts)
        install_product_samples(store, ["42"])
        with self.assertRaisesRegex(ValueError, "listing-US"):
            goods.require_product_sample(store, "42")
        proof = "evidence/sample-catalogue.txt"
        listing = dict.fromkeys(goods.LISTING_FIELDS, "Bowl")
        goods.review_listing(store, dict(shop_domain=store.shop, facts_version=1, product_id="42",
            market="US", language="en", listing=listing, all_claims_checked=True,
            field_evidence={k: [dict(text="Bowl", evidence=proof)] for k in listing}))
        sample = goods.require_product_sample(store, "42")
        self.assertEqual(sample["translations"], {"US": listing})
        self.assertEqual(sample["listing"]["title"], "Bol 42")
        state.approve(store, "C", "test", proof, 1, "sample")
        after = dict(sample["listing"], translations=sample["translations"], media=sample["approved_media"])
        task = actions.prepare(store, "product_content", "42", {"media": []}, after, "fixture", proof)
        actions.verify(store, task["id"], after, proof, now())
        payload = dict(shop_domain=store.shop, facts_version=1, product_id="42", after=after,
            action_id=task["id"], variant_evidence={"v-42": proof})
        with self.assertRaisesRegex(ValueError, "逐市场"):
            goods.complete_product(store, payload)
        goods.complete_product(store, dict(payload, translation_evidence={"US": proof}))
        self.assertEqual(goods.require_catalog_complete(store), ["42"])
