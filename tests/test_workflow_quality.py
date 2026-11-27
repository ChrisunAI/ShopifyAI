import tempfile
import unittest
from pathlib import Path

from scripts import demo
from shared import design, goods, state
from test_media_quality import install_product_samples


class WorkflowQualityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = demo.make_shop(Path(temp.name), "US")
        demo.install_facts(self.store, "US")
        self.proof = "evidence/merchant-fixture.txt"

    def test_phase_completion_returns_employee_handoff(self):
        result = state.phase(self.store, "connect", "done_verified", "Codex", evidence=[self.proof])
        self.assertEqual(result["handoff"]["next_phase"], "check")
        self.assertEqual(result["handoff"]["owner"], "Codex")
        state.route(self.store, command="逐步确认")
        result = state.phase(self.store, "check", "done_verified", "Codex", evidence=[self.proof])
        self.assertEqual(result["handoff"]["owner"], "员工")

    def test_home_requires_shopping_path_buyer_guidance_and_sources(self):
        home = [
            dict(role="hero", heading="Window shades", image="shopify://shop_images/shade.png",
                 image_rights_ref=self.proof, links=[dict(label="Shop", url="/collections/shades")],
                 scope_evidence=self.proof),
            dict(role="collection", heading="Shop shades", collection="shades", scope_evidence=self.proof),
        ]
        with self.assertRaisesRegex(ValueError, "选购"):
            design.check_home(self.store, home)
        home.append(dict(role="guide", heading="Measure the opening", body="Measure inside the frame.",
                         scope_evidence=self.proof))
        design.check_home(self.store, home)

    def test_home_rejects_an_unbacked_hero_destination(self):
        home = [
            dict(role="hero", heading="Window shades", image="shopify://shop_images/shade.png",
                 image_rights_ref=self.proof, links=[dict(label="Shop", url="/products/removed")],
                 scope_evidence=self.proof),
            dict(role="collection", heading="Shop shades", collection="shades", scope_evidence=self.proof),
            dict(role="guide", heading="Measure", body="Measure the frame.", scope_evidence=self.proof),
        ]
        with self.assertRaisesRegex(ValueError, "首屏"):
            design.check_home(self.store, home)

    def test_benchmark_does_not_turn_unverified_rank_into_a_claim(self):
        review = dict(sources=[
            dict(url=f"https://www.amazon.com/dp/{asin}", brand=brand, takeaway="Show mounting hardware",
                 evidence=self.proof)
            for asin, brand in [("B000000001", "Alpha"), ("B000000002", "Beta")]
        ], rank_status="unverified", application="Show the actual parts and explain fit.")
        result = goods.listing_benchmark(self.store, review)
        self.assertEqual(result["rank_status"], "unverified")
        with self.assertRaisesRegex(ValueError, "榜单"):
            goods.listing_benchmark(self.store, dict(review, rank_status="verified"))

    def test_catalog_status_distinguishes_review_from_native_completion(self):
        store = demo.make_shop(self.store.root, "FR")
        demo.install_facts(store, "FR")
        install_product_samples(store, ["42", "43"])
        store.file(goods.product_file("43", "listing")).unlink()
        result = goods.catalog_status(store)
        self.assertEqual(result[0]["status"], "ready_to_write")
        self.assertEqual(result[1]["status"], "needs_review")
        self.assertEqual([row["sku"] for row in result], ["BOWL-42", "BOWL-43"])
