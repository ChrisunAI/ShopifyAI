import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts import demo, release
from shared import actions, goods, state
try:
    from tests.test_media_quality import write_png
except ImportError:
    from test_media_quality import write_png

ROOT = Path(__file__).resolve().parents[1]


class V108VariantMediaAndHeadlessAdminTest(unittest.TestCase):
    def _make_live_store(self, tmp):
        store = demo.make_shop(Path(tmp), "US")
        demo.install_facts(store, "US")
        run = store.read("run-state.json")
        run["mode"] = "live"
        run["shop_use"] = "new_store"
        store.write("run-state.json", run)
        proof = "evidence/proof.txt"
        store.text(proof, "verified evidence")
        obs = {
            "shop_domain": store.shop,
            "checked_at": state.now(),
            "evidence": proof,
        }
        binding = state.bind(store, obs)
        return store, proof, binding["id"]

    def _register_two_color_product(self, store, proof):
        write_png(store.file("media/red-src.png"), width=800, height=800, color=(200, 40, 40))
        write_png(store.file("media/yellow-src.png"), width=800, height=800, color=(230, 190, 40))
        payload = {
            "shop_domain": store.shop,
            "facts_version": 1,
            "inventory_evidence": proof,
            "inventory_count": 1,
            "products": [{
                "product_id": "101",
                "sku": "BOWL-101",
                "title": "Ceramic Pet Bowl",
                "category": "pet",
                "variant_ids": ["red", "yellow"],
                "source_images": [
                    {"file": "media/red-src.png", "view": "front", "variant_id": "red"},
                    {"file": "media/yellow-src.png", "view": "front", "variant_id": "yellow"},
                ],
            }],
        }
        return goods.catalog(store, payload)

    def _install_listing(self, store, product_id="101"):
        goods.review_listing(store, {
            "shop_domain": store.shop,
            "facts_version": 1,
            "product_id": product_id,
            "market": "US",
            "language": "en",
            "listing": {
                "title": "Elevated Ceramic Pet Bowl",
                "description_html": "<h2>Key Benefits</h2><p>Stable elevated height.</p><h2>Specifications</h2><p>Glazed ceramic.</p><h2>Care Guide</h2><p>Dishwasher safe.</p>",
                "seo_title": "Elevated Ceramic Pet Bowl for Cats & Small Dogs | TestBrand",
                "seo_description": "Glazed ceramic elevated pet bowl in red and yellow with dishwasher-safe finish.",
            },
            "all_claims_checked": True,
            "benchmark": {
                "key_selling_points": ["Ergonomic height", "Food-grade ceramic", "Easy clean"],
                "application": "Structured product details for US pet buyers.",
            },
        })

    def test_primary_full_set_plus_one_shot_per_extra_variant_passes_and_gallery_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_live_store(tmp)
            self._register_two_color_product(store, proof)
            self._install_listing(store, "101")
            shots = goods.SHOT_GUIDES["pet"]
            checks = dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True)
            images = []
            # Red hero studio main (1 shot)
            write_png(store.file("media/bowl-red-main.png"), 1200, 1200, (205, 50, 50))
            images.append({
                "file": "media/bowl-red-main.png", "source": "media/red-src.png", "variant_id": "red",
                "view": "front", "operation": "background", "alt": "Red ceramic pet bowl studio main",
                "comparison_evidence": proof, "generator": "ImageGen", "generation_evidence": proof,
                "shot_brief": shots[0], "checks": checks,
            })
            # Yellow extra variant: ONLY 1 studio main shot
            write_png(store.file("media/bowl-yellow-main.png"), 1200, 1200, (235, 195, 50))
            images.append({
                "file": "media/bowl-yellow-main.png", "source": "media/yellow-src.png", "variant_id": "yellow",
                "view": "front", "operation": "background", "alt": "Yellow ceramic pet bowl studio main",
                "comparison_evidence": proof, "generator": "ImageGen", "generation_evidence": proof,
                "shot_brief": shots[0], "checks": checks,
            })
            # 4 shared product-level scene/detail/usage/scale shots (variant_id: None)
            for idx, brief in enumerate(shots[1:], 1):
                fname = f"media/bowl-shared-{idx}.png"
                write_png(store.file(fname), 1200, 1200, (120 + idx * 15, 130, 140))
                images.append({
                    "file": fname, "source": "media/red-src.png", "variant_id": None,
                    "view": "front", "operation": "composite", "alt": f"Ceramic pet bowl {brief}",
                    "comparison_evidence": proof, "generator": "ImageGen", "generation_evidence": proof,
                    "shot_brief": brief, "checks": checks,
                })
            goods.review_media(store, {
                "shop_domain": store.shop, "facts_version": 1, "product_id": "101", "images": images,
            })
            sample = goods.require_product_sample(store, "101")
            self.assertEqual(len(sample["approved_media"]), 6)

            plan = goods.media_plan(store)
            self.assertEqual(plan["product_count"], 1)
            self.assertEqual(plan["products"][0]["extra_variant_main_shots"], 1)
            self.assertEqual(plan["products"][0]["extra_variant_scene_shots"], 0)
            self.assertEqual(plan["products"][0]["recommended_image_range"], [6, 8])

            gallery = goods.render_media_gallery(store)
            html = Path(gallery["gallery_path"]).read_text(encoding="utf-8")
            self.assertIn("Elevated Ceramic Pet Bowl", html)
            self.assertIn("bowl-red-main.png", html)
            self.assertIn("bowl-yellow-main.png", html)
            self.assertEqual(gallery["approved_images"], 6)

    def test_multi_variant_duplicate_scene_sets_are_hard_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, _ = self._make_live_store(tmp)
            self._register_two_color_product(store, proof)
            self._install_listing(store, "101")
            shots = goods.SHOT_GUIDES["pet"]
            checks = dict.fromkeys(goods.CHECKS | goods.LIVE_EXTRA_CHECKS, True)
            images = []
            # Anti-pattern: generating multiple scene shots for BOTH red AND yellow variants
            for v_idx, (vid, src) in enumerate([("red", "media/red-src.png"), ("yellow", "media/yellow-src.png")]):
                for s_idx, brief in enumerate(shots[:3]):
                    fname = f"media/bowl-{vid}-{s_idx}.png"
                    write_png(store.file(fname), 1200, 1200, (50 + v_idx * 80, 60 + s_idx * 40, 90))
                    images.append({
                        "file": fname, "source": src, "variant_id": vid,
                        "view": "front", "operation": "composite", "alt": f"{vid} {brief}",
                        "comparison_evidence": proof, "generator": "ImageGen", "generation_evidence": proof,
                        "shot_brief": brief, "checks": checks,
                    })
            # Add remaining briefs so distinct_roles passes and hits our exact multi-variant bloat guard
            for s_idx, brief in enumerate(shots[3:], 3):
                fname = f"media/bowl-shared-{s_idx}.png"
                write_png(store.file(fname), 1200, 1200, (190, 110 + s_idx * 20, 70))
                images.append({
                    "file": fname, "source": "media/red-src.png", "variant_id": None,
                    "view": "front", "operation": "composite", "alt": f"shared {brief}",
                    "comparison_evidence": proof, "generator": "ImageGen", "generation_evidence": proof,
                    "shot_brief": brief, "checks": checks,
                })
            goods.review_media(store, {
                "shop_domain": store.shop, "facts_version": 1, "product_id": "101", "images": images,
            })
            with self.assertRaisesRegex(ValueError, "多变体商品严禁为每个颜色/款式分别制作多张场景/细节图"):
                goods.require_product_sample(store, "101")

    def test_goods_plan_does_not_nudge_interrogating_employee_for_trivial_specs(self):
        result = goods.plan({
            "sku": "BOX-01",
            "title": "Drawer Organizer",
            "variant_ids": ["grey", "beige"],
            "source_images": [{"file": "media/a.png", "view": "front", "variant_id": "grey"}],
        })
        self.assertIn("严禁因此暂停追问员工", result["request_if_needed"])
        self.assertIn("严禁逐款追问员工琐碎参数", result["spec_fill_policy"])
        self.assertEqual(result["image_budget"]["recommended_total_range"], [6, 8])

    def test_setup_phase_blocks_when_shipping_action_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, proof, binding_id = self._make_live_store(tmp)
            state.approve(store, "A", "employee", proof, 1, "facts-v1")
            actions.prepare(
                store,
                kind="shipping",
                target="us-standard",
                before={"rate": "$8.00", "transit": "3-6 business days"},
                desired={"rate": "$0.00", "transit": "4-7 business days"},
                location="Shopify 后台 / Settings / Shipping",
                backup=proof,
                binding_id=binding_id,
            )
            with self.assertRaisesRegex(ValueError, "物流/运费修改任务尚未完成刷新读回"):
                state.phase(store, "setup", "done_verified", "codex", evidence=[proof], binding_id=binding_id)

    def test_admin_session_and_verify_variants_scripts_syntax_and_help(self):
        admin_script = ROOT / "scripts/admin-session.mjs"
        browser_script = ROOT / "scripts/browser.mjs"
        self.assertTrue(admin_script.is_file())
        for script in (admin_script, browser_script):
            check = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stderr)
        help_run = subprocess.run(["node", str(admin_script), "--help"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(help_run.returncode, 0)
        self.assertIn("headless", admin_script.read_text(encoding="utf-8"))
        self.assertIn("setInputFiles", admin_script.read_text(encoding="utf-8"))
        self.assertIn(".chrome-profile", admin_script.read_text(encoding="utf-8"))
        self.assertIn("零抢鼠标", help_run.stdout)
        self.assertIn("verifyProductVariants", browser_script.read_text(encoding="utf-8"))

    def test_doctor_version_10_8_skills_and_release_package_include_admin_session(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/factory.py"), "doctor"],
            capture_output=True, text=True, encoding="utf-8", check=True,
        )
        data = json.loads(proc.stdout)
        version_str = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(data["version"], version_str)
        major, minor, _ = (int(p) for p in version_str.split("."))
        self.assertGreaterEqual((major, minor), (10, 8))
        self.assertTrue(data["headless_background_mode"])
        self.assertTrue(data["admin_session_helper"])

        agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        guide_md = (ROOT / ".agents/skills/sf-guide/SKILL.md").read_text(encoding="utf-8")
        check_md = (ROOT / ".agents/skills/sf-check/SKILL.md").read_text(encoding="utf-8")
        setup_md = (ROOT / ".agents/skills/sf-setup/SKILL.md").read_text(encoding="utf-8")
        goods_md = (ROOT / ".agents/skills/sf-goods/SKILL.md").read_text(encoding="utf-8")

        self.assertIn("零抢鼠标", agents_md)
        self.assertIn("严禁只回「收到，即将开始…」就结束回合", agents_md)
        self.assertIn("严禁在第 1 步审核汇报后停住抛假选项", guide_md)
        self.assertIn("严禁手写编造单行简略进度条", guide_md)
        self.assertIn("严禁停下来抛「1. 进第 2 步 / 2. 返回主菜单」的假选项", check_md)
        self.assertIn("admin-session.mjs", setup_md)
        self.assertIn("其他颜色/款式变体只做 1 张该变体专属棚拍主图", goods_md)
        self.assertIn("media-gallery.html", goods_md)

        rel_paths = {p.relative_to(ROOT).as_posix() for p in release.sources()}
        self.assertIn("scripts/admin-session.mjs", rel_paths)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / f"v{version_str}.zip"
            with ZipFile(archive, "w") as zf:
                for src_file in release.sources():
                    zf.write(src_file, f"{release.PROJECT_NAME}/{src_file.relative_to(ROOT).as_posix()}")
            with ZipFile(archive) as zf:
                names = set(zf.namelist())
                self.assertIn(f"{release.PROJECT_NAME}/scripts/admin-session.mjs", names)
                self.assertEqual(zf.read(f"{release.PROJECT_NAME}/VERSION").decode("utf-8").strip(), version_str)


if __name__ == "__main__":
    unittest.main()
