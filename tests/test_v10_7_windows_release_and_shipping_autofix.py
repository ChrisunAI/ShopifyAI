import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zipfile import ZipFile

from scripts import release
from shared import audit, state, storage

ROOT = Path(__file__).resolve().parents[1]


class V107WindowsReleaseAndShippingAutofixTest(unittest.TestCase):
    def test_storage_has_no_unconditional_fcntl_and_works_in_chinese_space_path(self):
        src = (ROOT / "shared/storage.py").read_text(encoding="utf-8")
        self.assertNotIn("\nimport fcntl\n", src)
        self.assertIn("msvcrt", src)
        self.assertIn("_exclusive_file_lock", src)

        # Verify Store locking & atomic writes work in a path with spaces + Chinese chars (like Windows Desktop)
        with tempfile.TemporaryDirectory(prefix="shopify AI建站 ") as tmp:
            store = storage.Store(Path(tmp) / "stores-private", "test-win-path.myshopify.com")
            with store.locked():
                store.write("probe.json", {"ok": True, "label": "中文路径测试"})
            self.assertEqual(store.read("probe.json")["label"], "中文路径测试")

            # Simulate fallback when fcntl is unavailable (native Windows Python)
            with mock.patch.object(storage, "fcntl", None), mock.patch.object(storage, "msvcrt", None):
                with store.locked():
                    store.write("probe2.json", {"ok": True})
                self.assertTrue(store.read("probe2.json")["ok"])

    def test_factory_doctor_reports_v10_7_native_windows_and_all_10_skills(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/factory.py"), "doctor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        data = json.loads(proc.stdout)
        version_str = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(data["version"], version_str)
        major, minor, _ = (int(p) for p in version_str.split("."))
        self.assertGreaterEqual((major, minor), (10, 7))
        self.assertTrue(data["native_windows_supported"])
        self.assertFalse(data["wsl_required"])
        self.assertIn("running_in_wsl", data)
        self.assertIn("legacy_portable_runtime", data)
        self.assertIn("warnings", data)
        self.assertEqual(data["skills"]["expected"], 10)
        self.assertEqual(data["skills"]["discovered"], 10)
        self.assertEqual(data["skills"]["missing"], [])

    def test_browser_mjs_supports_chrome_edge_fallback_and_windows_entry_guard(self):
        browser_src = (ROOT / "scripts/browser.mjs").read_text(encoding="utf-8")
        self.assertIn("for (const fallbackChannel of ['chrome', 'msedge'])", browser_src)
        self.assertIn("isMainEntry", browser_src)
        self.assertIn("process.platform === 'win32'", browser_src)
        self.assertIn("moduleSpecifier", browser_src)

        audit_src = (ROOT / "shared/audit.py").read_text(encoding="utf-8")
        self.assertIn("detect_system_browser_channel", audit_src)
        self.assertIn("LOCALAPPDATA", audit_src)
        self.assertIn('encoding="utf-8"', audit_src)

    def test_release_packager_includes_sf_appeal_installers_and_version_10_7(self):
        self.assertIn("sf-appeal", release.EXPECTED)
        self.assertEqual(len(release.EXPECTED), 10)
        rel_paths = {p.relative_to(ROOT).as_posix() for p in release.sources()}
        self.assertIn(".agents/skills/sf-appeal/SKILL.md", rel_paths)
        self.assertIn("scripts/install.ps1", rel_paths)
        self.assertIn("scripts/install.sh", rel_paths)
        self.assertIn("VERSION", rel_paths)

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(release, "ROOT", ROOT):
                archive = Path(tmp) / "test-release.zip"
                with ZipFile(archive, "w") as zf:
                    for src_file in release.sources():
                        zf.write(src_file, f"{release.PROJECT_NAME}/{src_file.relative_to(ROOT).as_posix()}")
                with ZipFile(archive) as zf:
                    names = set(zf.namelist())
                    self.assertIn(f"{release.PROJECT_NAME}/VERSION", names)
                    version_str = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
                    self.assertEqual(zf.read(f"{release.PROJECT_NAME}/VERSION").decode("utf-8").strip(), version_str)
                    self.assertIn(f"{release.PROJECT_NAME}/.agents/skills/sf-appeal/SKILL.md", names)
                    self.assertIn(f"{release.PROJECT_NAME}/scripts/install.ps1", names)
                    self.assertFalse(any("stores-private" in n for n in names))

    def test_skills_and_agents_enforce_shipping_auto_correction_and_no_wsl(self):
        setup_skill = (ROOT / ".agents/skills/sf-setup/SKILL.md").read_text(encoding="utf-8")
        qa_skill = (ROOT / ".agents/skills/sf-qa/SKILL.md").read_text(encoding="utf-8")
        guide_skill = (ROOT / ".agents/skills/sf-guide/SKILL.md").read_text(encoding="utf-8")
        agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        readme_md = (ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("既有后台运费冲突自动纠偏", setup_skill)
        self.assertIn("严禁只给口头建议", setup_skill)
        self.assertIn("直接改价为 `$0` 或删除替换", setup_skill)
        self.assertIn("严禁仅留口头“建议修改”", qa_skill)
        self.assertIn("自动修正后台既有冲突运费规则", guide_skill)
        self.assertIn("output/shopifyai-runtime", guide_skill)
        self.assertIn("严禁要求 Windows 员工安装 WSL/Ubuntu", agents_md)
        self.assertIn("output/shopifyai-runtime", agents_md)
        install_ps1 = (ROOT / "scripts/install.ps1").read_text(encoding="utf-8")
        self.assertIn("CleanLegacy", install_ps1)
        self.assertIn("import sys, msvcrt", install_ps1)
        self.assertIn("scripts/install.ps1", readme_md)
        version_str = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn(f"v{version_str}", readme_md)
        self.assertIn("自动修正/覆盖既有冲突的运费与时效规则", state.NEXT_STEP["setup"])


if __name__ == "__main__":
    unittest.main()
