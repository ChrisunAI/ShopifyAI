#!/usr/bin/env python3
"""Check factory patches against the exact Dawn baseline and package local trials."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared import design
from shared.storage import Store

THEME_PARTS = ("assets", "config", "layout", "locales", "sections", "snippets", "templates")
REQUIRED_PATCH = {"templates/index.json", "templates/product.json", *design.PATCH_ASSETS}
POLICY_PATCH = {"layout/theme.liquid", "assets/sf-policy.css"}
DESIGN_PATCH = {"assets/sf-brand.css", "templates/collection.json", "templates/search.json"}
FOOTER_PATCH = {"sections/footer-group.json", "sections/sf-footer-contact.liquid"}
OPTIONAL_FOOTER_PATCH = {"sections/footer.liquid"}
ALTERNATE_PRODUCT = re.compile(r"templates/product\.[a-z0-9]+(?:-[a-z0-9]+)*\.json\Z")
SUPPORT_WARNING = ("snippets/sf-product-support.liquid", "OrphanedSnippet", "warning",
                   "This snippet is not referenced by any other files")


def diagnostics(root):
    shopify_bin = shutil.which("shopify") or "shopify"
    result = subprocess.run([shopify_bin, "theme", "check", "--no-color", "--path", str(root), "--output", "json"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=90)
    files = json.loads(result.stdout)
    return Counter((Path(entry["path"]).relative_to(root).as_posix(), problem["check"], problem["severity"], problem["message"])
                   for entry in files for problem in entry["offenses"])


def overlay_patch(store, draft, base_version):
    with store.locked():
        if not store.file("dawn-patch-manifest.json").is_file():
            raise ValueError("先执行 scripts/demo.py prepare --dawn 生成主题补丁")
        manifest = store.read("dawn-patch-manifest.json")
        if (manifest["shop_domain"] != store.shop or manifest["base_version"] != base_version
                or manifest["facts_version"] != store.read("store-facts.json")["version"]):
            raise ValueError("主题补丁的店铺、Dawn 版本或事实版本不匹配")
        raw_paths = manifest["files"]
        if not isinstance(raw_paths, list) or not all(isinstance(path, str) for path in raw_paths):
            raise ValueError("主题补丁清单需要文件列表")
        paths = set(raw_paths)
        if (len(paths) != len(raw_paths) or REQUIRED_PATCH - paths
                or (POLICY_PATCH & paths and not POLICY_PATCH <= paths)
                or (FOOTER_PATCH & paths and not FOOTER_PATCH <= paths)
                or any(not ALTERNATE_PRODUCT.fullmatch(path)
                       for path in paths - REQUIRED_PATCH - POLICY_PATCH - DESIGN_PATCH - FOOTER_PATCH - OPTIONAL_FOOTER_PATCH)):
            raise ValueError("主题补丁清单文件缺失或包含其他类型的文件")
        patch = store.file("dawn-patch")
        sources = {path: store.file(f"dawn-patch/{path}") for path in paths}
        if any(not source.is_file() or not source.is_relative_to(patch) for source in sources.values()):
            raise ValueError("主题补丁文件缺失或不在主题补丁目录")
        for path, source in sources.items():
            target = draft / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    return paths


def product_support_is_referenced(draft, paths):
    for path in paths:
        if path != "templates/product.json" and not ALTERNATE_PRODUCT.fullmatch(path):
            continue
        template = design.shopify_json(draft / path)
        for section in template["sections"].values():
            for block in section.get("blocks", {}).values():
                source = block.get("settings", {}).get("custom_liquid")
                if block["type"] == "custom_liquid" and isinstance(source, str) and design.SUPPORT_RENDER.fullmatch(source):
                    return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dawn", type=Path)
    parser.add_argument("--store-root", type=Path, default=ROOT / "stores-private")
    parser.add_argument("--output", type=Path, default=ROOT / "output/dawn-packages")
    args = parser.parse_args()
    base = args.dawn.resolve()
    info = next(item for item in design.shopify_json(base / "config/settings_schema.json") if item.get("name") == "theme_info")
    base_checks = diagnostics(base)
    reports = []
    for market in ("fr", "us"):
        with tempfile.TemporaryDirectory(prefix=f"sf-dawn-{market}-") as scratch:
            draft = Path(scratch).resolve()
            for item in THEME_PARTS:
                shutil.copytree(base / item, draft / item)
            for name in ("LICENSE.md", ".theme-check.yml"):
                if (base / name).exists():
                    shutil.copy2(base / name, draft / name)
            store = Store(args.store_root, f"test-factory-{market}.myshopify.com")
            paths = overlay_patch(store, draft, info["theme_version"])
            result = diagnostics(draft)
            added = list((result - base_checks).elements())
            explained = []
            # Theme Check's reference graph only includes Liquid files. The live
            # reference for this snippet is in Dawn's JSON Custom Liquid setting.
            if SUPPORT_WARNING in added and product_support_is_referenced(draft, paths):
                added.remove(SUPPORT_WARNING)
                explained.append(dict(path=SUPPORT_WARNING[0], check=SUPPORT_WARNING[1]))
            if added:
                raise ValueError(f"补丁新增 Theme Check 诊断：{added}")
            index = json.loads((draft / "templates/index.json").read_text(encoding="utf-8"))
            assert all((draft / "sections" / (section["type"] + ".liquid")).is_file()
                       for section in index["sections"].values())
            destination = args.output.resolve() / market
            destination.mkdir(parents=True, exist_ok=True)
            shopify_bin = shutil.which("shopify") or "shopify"
            subprocess.run([shopify_bin, "theme", "package", "--path", str(draft), "--no-color"], cwd=destination,
                           check=True, timeout=45, stdout=subprocess.DEVNULL)
            built_archive, = draft.glob("*.zip")
            archive = destination / built_archive.name
            shutil.copy2(built_archive, archive)
            with ZipFile(archive) as package:
                assert paths <= set(package.namelist())
                assert package.testzip() is None
            reports.append(dict(market=market, archive=str(archive), added=len(added), explained=explained,
                                baseline_errors=sum(n for idx, n in base_checks.items() if idx[2] == "error"),
                                baseline_warnings=sum(n for idx, n in base_checks.items() if idx[2] == "warning")))
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
