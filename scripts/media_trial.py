"""Rehearse with the real ImageGen outputs of a fictitious product."""
import argparse
from pathlib import Path
import shutil

import demo
from shared import goods
from shared.storage import dump


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("store_root", type=Path)
    parser.add_argument("assets", type=Path)
    options = parser.parse_args()
    store = demo.make_shop(options.store_root, "FR")
    data = demo.install_facts(store, "FR")
    for name in ("bol-reference.png", "bol-background.png"):
        file = store.file("media/" + name)
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(options.assets / name, file)
    source, edited = "media/bol-reference.png", "media/bol-background.png"
    proof = "evidence/bol-comparison.md"
    store.text(proof, "合成商品图实测。左为灰底参考图，右为 ImageGen 米色换底。\n"
               "逐图查看：一只碗，碗体外轮廓、内口椭圆和足部位置一致，单条赭橙色口沿及浅色细斑保留。"
               "背景换色带来轻微光感变化，主体未增加内容或配件。正面侧三分之二视角不变。\n")
    binding = dict(shop_domain=store.shop, facts_version=data["version"])
    goods.catalog(store, dict(**binding, products=[dict(product_id="audit-ceramic", sku="DEMO-BOL-SABLE",
        title="Bol Sable", variant_ids=["sable"], source_images=[dict(file=source, variant_id="sable", view="front", source_kind="ai")])]))
    result = goods.review_media(store, dict(**binding, product_id="audit-ceramic", images=[
        dict(source=source, file=source, operation="original", variant_id="sable", view="front",
             alt="Un bol ivoire avec un liseré orange sur fond gris", comparison_evidence=proof, checks=dict.fromkeys(goods.CHECKS, True)),
        dict(source=source, file=edited, operation="background", variant_id="sable", view="front",
             alt="Le même bol ivoire sur fond sable", comparison_evidence=proof, checks=dict.fromkeys(goods.CHECKS, True)),
    ]))
    assert all(item["status"] == "verified" for item in result["images"])
    assert all(not item["feed_eligible"] for item in result["images"])
    store.write("evidence/media-browser-review.json", result)
    options.assets.joinpath("media-review.json").write_text(dump(result), encoding="utf-8")
    print(dump({"dimensions": [item["dimensions"] for item in result["images"]], "feed_allowed": [item["feed_eligible"] for item in result["images"]]}))


if __name__ == "__main__":
    main()
