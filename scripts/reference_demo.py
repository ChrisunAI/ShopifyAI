#!/usr/bin/env python3
"""Convert a browser-captured redacted recipe into a different mock merchant's Dawn sections."""
import argparse
from pathlib import Path
import shutil

import demo
from shared import design
from shared.storage import dump, read_json


def main():
    args = argparse.ArgumentParser()
    args.add_argument("dawn", type=Path)
    options = args.parse_args()
    evidence = demo.ROOT / "output/evidence"
    store = demo.make_shop(demo.ROOT / "output/reference-workspace", "US")
    values = demo.install_facts(store, "US")
    capture = read_json(evidence / "reference/blueprint-input.json")
    recipe = design.adapt_reference(capture, "reference")
    store.write("reference-spec.json", recipe)
    target = demo.blueprint(store, "US")
    # The merchant already has an original story. Keep the content while letting the recipe place its block.
    target["home"][1]["role"] = "story"
    target.update(mode="reference", reference_spec="reference-spec.json")
    manifest = design.build(store, options.dawn, target)
    template = store.read("dawn-patch/templates/index.json")
    order = [template["sections"][key] for key in template["order"]]
    expected = ["sf-story", "featured-collection", "sf-story"]
    assert [item["type"] for item in order] == expected
    assert order[0]["settings"]["heading"] == "Pack lighter. Find it faster."
    assert order[0]["settings"]["layout"] == recipe["regions"][0]["layout"]
    assert "La table au naturel" not in dump(template)
    report = dict(mode="local_browser_and_dawn_patch", source=recipe["source_host"], source_order=recipe["order"],
                  target=store.shop, dawn_version=manifest["base_version"], facts_version=values["version"],
                  target_sections=expected, target_hero_layout=order[0]["settings"]["layout"],
                  target_hero_heading=order[0]["settings"]["heading"], source_copy_reused=False)
    (evidence / "reference/dawn-conversion.json").write_text(dump(report), encoding="utf-8")
    shutil.copyfile(store.file("dawn-patch/templates/index.json"), evidence / "reference/dawn-index.json")
    print(dump(report))


if __name__ == "__main__":
    main()
