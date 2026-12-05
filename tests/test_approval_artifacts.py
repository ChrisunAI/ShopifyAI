import tempfile
import unittest
from pathlib import Path

from approval_fixture import install_design, install_sample_selection
from scripts import demo
from shared import state
from test_media_quality import write_png


class ApprovalArtifactsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = demo.make_shop(Path(tmp.name), "FR")
        demo.install_facts(self.store, "FR")
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        self.proof = "evidence/merchant-fixture.txt"

    def current(self, gate):
        return state.approval_current(self.store.read("run-state.json"), self.store.read("store-facts.json"),
                                      gate, self.store)

    def test_design_replacement_invalidates_approval_and_wrong_size_cannot_be_approved(self):
        install_design(self.store, self.proof, "451", "snapshot-1")
        self.assertTrue(self.current("B"))
        write_png(self.store.file("design/home-1440.png"), 390, 640)
        self.assertFalse(self.current("B"))
        with self.assertRaisesRegex(ValueError, "视口"):
            state.approve(self.store, "B", "employee", self.proof, 1, "451")

    def test_stale_patch_rejected_even_with_unchanged_preview(self):
        install_design(self.store, self.proof, "451", "snapshot-1")
        self.store.text("dawn-patch/assets/sf-brand.css", "body {font-family: sans-serif}")
        self.assertFalse(self.current("B"))

    def test_legacy_windows_newlines_do_not_change_the_design_approval(self):
        install_design(self.store, self.proof, "451", "snapshot-1")
        refs = ("design/blueprint.json", "dawn-patch/assets/sf-brand.css")
        for ref in refs:
            file = self.store.file(ref)
            generated = file.read_bytes()
            self.assertNotIn(b"\r\n", generated)
            file.write_bytes(generated.replace(b"\n", b"\r\n"))
        self.assertTrue(self.current("B"))
        file.write_bytes(file.read_bytes() + b"body { display: none; }\r\n")
        self.assertFalse(self.current("B"))

    def test_single_product_store_sample_and_source_replacement(self):
        install_sample_selection(self.store, self.proof, ("42",))
        self.assertTrue(self.current("C"))
        write_png(self.store.file("media/42-0.png"), color=(10, 20, 30))
        self.assertFalse(self.current("C"))

    def test_unknown_or_truncated_sample_rejected(self):
        install_sample_selection(self.store, self.proof)
        record = self.store.read("goods/sample-selection.json")
        for ids in (["42"], ["42", "outside"]):
            self.store.write("goods/sample-selection.json", dict(record, product_ids=ids))
            with self.assertRaisesRegex(ValueError, "代表商品"):
                state.approve(self.store, "C", "employee", self.proof, 1, "test-samples")
