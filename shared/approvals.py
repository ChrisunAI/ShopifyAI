"""Verify the actual artifacts presented at the visual and sample checkpoints."""
import re
from hashlib import sha256
from urllib.parse import unquote
from xml.etree import ElementTree

from . import design, goods
from .storage import dump


def file_hash(store, ref):
    return sha256(store.file(store.evidence(ref)).read_bytes()).hexdigest()


def matches_generated_text(store, ref, expected):
    content = store.file(store.evidence(ref)).read_bytes()
    return (sha256(content).hexdigest() == expected
            or (b"\r\n" in content and sha256(content.replace(b"\r\n", b"\n")).hexdigest() == expected))


def read_record(store, name):
    record = store.read(store.evidence(name))
    if not isinstance(record, dict) or record.get("shop_domain") != store.shop:
        raise ValueError("确认资料须来自当前店铺")
    return record


def text_fields(record, names):
    if not isinstance(record, dict) or any(not isinstance(record.get(key), str) or not record[key].strip() for key in names):
        raise ValueError("样稿缺少内容：" + "、".join(names))


def chosen_design(store, data, blueprint):
    from .state import current
    if blueprint.get("mode") != "original" or not store.file("design/proposals.json").is_file():
        return None
    proposals = read_record(store, "design/proposals.json")
    if store.file("design/brand-selection.json").is_file() and not proposals.get("brand_choice_sha256"):
        raise ValueError("请先使用已选 Logo 和 Favicon 更新网站风格预览")
    if (not proposals.get("options") or not proposals.get("needs_employee_choice")
            and not store.file("design/employee-selection.json").is_file()):
        return None  # Historic choices are already bound through design/selection.json.
    if not store.file("design/employee-selection.json").is_file():
        raise ValueError("收到员工选择 B 后先保存对应方案，再推送在线主题")
    choice = read_record(store, "design/employee-selection.json")
    option = next((item for item in proposals["options"] if item["id"] == choice["option_id"]), None)
    if (not option or not current(data, "design", choice["facts_version"])
            or sha256(dump(option).encode()).hexdigest() != choice["option_sha256"]
            or file_hash(store, choice["evidence"]) != choice["evidence_sha256"]):
        raise ValueError("B 方案或员工选择证据已变更，需恢复与原选择一致的版本")
    if option.get("archetype") and (blueprint.get("visual_system") or {}).get("archetype") != option["archetype"]:
        raise ValueError("Dawn 蓝图与员工选定的网站设计原型不一致")
    if proposals.get("brand_choice_sha256"):
        brand = design.confirmed_brand_assets(store, data)
        assets = blueprint.get("brand_assets") or {}
        if brand["choice_sha256"] != proposals["brand_choice_sha256"]:
            raise ValueError("当前网站方案使用了旧标识，请按已确认的标识更新网站预览")
        if not brand.get("shopify_assets") or any(
                (blueprint.get(key) or assets.get(key)) != brand["shopify_assets"].get(key)
                for key in ("logo", "favicon")):
            raise ValueError("Dawn 蓝图须使用已选 Logo 和 Favicon 的 Shopify 上传读回")
        choice = dict(choice, brand=brand)
    return choice


def design_record(store, target):
    selected = read_record(store, "design/selection.json")
    blueprint = read_record(store, "design/blueprint.json")
    manifest = read_record(store, "dawn-patch-manifest.json")
    run = store.read("run-state.json")
    allowed_roles = {"main", "live", "unpublished", "development"} if run.get("shop_use") == "new_store" else {"unpublished", "development"}
    if (selected.get("theme_id") != target or selected.get("role") not in allowed_roles
            or selected.get("facts_version") != manifest.get("facts_version")
            or selected.get("facts_version") != blueprint.get("facts_version")):
        raise ValueError("B 确认需要选中同一目标主题及其设计版本")
    text_fields(selected, ("theme_snapshot", "product_id", "product_path", "direction", "logo"))
    if not re.fullmatch(r"/(?:[a-z]{2,3}(?:-[a-zA-Z0-9]+)*/)?products/[\w-]+/?", unquote(selected["product_path"])):
        raise ValueError("B 需要代表商品的实际路径")
    brief = blueprint.get("brief")
    text_fields(brief, ("audience", "category", "art_direction", "navigation", "product_focus", "mobile"))
    design.brand_styles(blueprint.get("visual_system"), strict_canvas=(blueprint.get("storefront") is True))
    if (selected.get("blueprint_sha256") != manifest.get("blueprint_sha256")
            or not matches_generated_text(store, "design/blueprint.json", manifest.get("blueprint_sha256"))):
        raise ValueError("草稿与选中的设计蓝图版本不符")
    files = manifest.get("file_hashes", {})
    required = {"templates/index.json", "templates/product.json", "assets/sf-brand.css", "layout/theme.liquid",
                "templates/collection.json", "templates/search.json"}
    if (not required <= set(files)
            or set(files) != set(manifest.get("files", []))
            or any(not matches_generated_text(store, f"dawn-patch/{path}", digest) for path, digest in files.items())):
        raise ValueError("草稿补丁已变更，请按当前设计重新生成并预览")
    if blueprint.get("storefront") is not True or not {
            "sections/footer-group.json", "sections/sf-footer-contact.liquid"} <= set(files):
        raise ValueError("B 需要完整首页、选购指南和带真实联系方式的 Dawn 页脚")
    run = store.read("run-state.json")
    if run.get("shop_use") == "new_store" and blueprint.get("mode") == "original" and not store.file("design/proposals.json").is_file():
        raise ValueError("新建站 B 确认前须先通过 design-proposals 输出 2–3 套视觉方案供员工选择")
    design.check_home(store, blueprint["home"])
    logo = store.file(store.evidence(selected["logo"]))
    if logo.suffix.lower() == ".svg":
        try:
            if ElementTree.parse(logo).getroot().tag != "{http://www.w3.org/2000/svg}svg":
                raise ValueError("品牌 Logo 须为实际图像")
        except ElementTree.ParseError as error:
            raise ValueError("品牌 Logo 须为实际图像") from error
    else:
        goods.inspect_media(store, selected["logo"])
    resources = {selected["logo"]: file_hash(store, selected["logo"])}
    if run.get("shop_use") == "new_store":
        choice = chosen_design(store, store.read("store-facts.json"), blueprint)
        if choice:
            if selected.get("option_id") != choice["option_id"]:
                raise ValueError("双端验收证据须属于员工选定的 B 方案")
            settings_path = "config/settings_data.json"
            if not selected.get("favicon") or settings_path not in files or not {"logo", "favicon"} <= {
                    name for name, wired in manifest.get("brand_assets_wired", {}).items() if wired}:
                raise ValueError("第 4 步须读取已落地的 Logo 和 Favicon，并保留实际素材")
            settings = store.read(f"dawn-patch/{settings_path}")["current"]
            if any(not design.SHOP_IMAGE.fullmatch(str(settings.get(key, ""))) for key in ("logo", "favicon")):
                raise ValueError("Dawn 品牌素材需要有效的 Shopify Files 引用")
            if brand := choice.get("brand"):
                if any(selected[key] != brand[key] or settings[key] != brand["shopify_assets"][key]
                       for key in ("logo", "favicon")):
                    raise ValueError("最终品牌资产与员工确认的版本不一致")
                resources[brand["evidence"]] = brand["evidence_sha256"]
                resources[brand["upload_evidence"]] = brand["upload_sha256"]
            icon = goods.inspect_media(store, selected["favicon"])
            width, height = icon["dimensions"]
            if width != height or width < 32:
                raise ValueError("Favicon 须为清晰的方形图标")
            resources[selected["favicon"]] = icon["sha256"]
            resources[choice["evidence"]] = choice["evidence_sha256"]
    if selected.get("logo_rights"):
        resources[selected["logo_rights"]] = file_hash(store, selected["logo_rights"])
    for ref in ("reference_spec", "rights_ref"):
        if blueprint.get(ref):
            resources[blueprint[ref]] = file_hash(store, blueprint[ref])
    stories = list(blueprint["home"])
    for template in [blueprint, *blueprint.get("product_templates", {}).values()]:
        if template.get("product_story"):
            stories.append(template["product_story"])
    for story in stories:
        for field in ("scope_evidence", "image_rights_ref"):
            if story.get(field):
                resources[story[field]] = file_hash(store, story[field])
    captures = selected.get("previews")
    if not isinstance(captures, dict) or set(captures) != {"home_1440", "home_390", "product_1440", "product_390"}:
        raise ValueError("B 需要首页和代表商品的 1440/390 四张实际草稿预览")
    images = {}
    for name, ref in captures.items():
        info = goods.inspect_media(store, ref)
        width = int(name.split("_")[1])
        # Support both 1x (1440/390) and macOS Retina 2x (2880/780) screenshots cleanly
        if info["dimensions"][0] not in {width, width * 2} or info["dimensions"][1] < 320 or info["sha256"] in images.values():
            raise ValueError("预览文件与页面或视口不符，请按 1440/390（或 Retina 2 倍像素）分别截图")
        images[name] = info["sha256"]
    return dict(selection=selected, manifest=manifest, resources=resources, previews=images)


def sample_record(store, target):
    selected = read_record(store, "goods/sample-selection.json")
    if selected.get("selection_id") != target:
        raise ValueError("C 确认需要所选商品样品集编号")
    ids = selected.get("product_ids")
    catalog = read_record(store, "goods-plan.json")
    evidence = catalog.get("inventory_evidence")
    inventory_hash = file_hash(store, evidence) if evidence else None
    if not inventory_hash or inventory_hash != catalog.get("inventory_sha256"):
        raise ValueError("C 样品需来自有完整后台数量和分页证据的目录")
    catalog_ids = {item["product_id"] for item in catalog["products"]}
    if (not catalog_ids or not isinstance(ids, list) or any(not isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids) or not set(ids) <= catalog_ids
            or not min(2, len(catalog_ids)) <= len(ids) <= 3):
        raise ValueError("C 需选择当前目录中 2–3 件代表商品，单商品店选择该商品")
    categories = {item["product_id"]: item.get("category") for item in catalog["products"]}
    if len({categories[i] for i in ids}) < min(len(ids), len(set(categories.values()))):
        raise ValueError("请覆盖目录中不同品类的代表商品")
    samples = [goods.require_product_sample(store, product_id) for product_id in ids]
    return dict(selection=selected, inventory_evidence=inventory_hash, samples=samples)


def binding(store, data, gate, target, evidence):
    record = (design_record if gate == "B" else sample_record)(store, target)
    version = record["selection"].get("facts_version")
    from .state import current
    if type(version) is not int or not current(data, "design" if gate == "B" else "sample", version):
        raise ValueError("确认资料与当前店铺事实不符")
    return sha256(dump([record, file_hash(store, evidence)]).encode()).hexdigest()


def require_release(store, run, data, target):
    from .state import approval_current
    if (not all(approval_current(run, data, gate, store) for gate in ("B", "C"))
            or run["approvals"]["B"]["target"] != target):
        raise ValueError("发布受限：请复核当前主题的 B 设计预览及 C 商品样品")
    qa_file = "qa-draft.json" if store.file("qa-draft.json").exists() else "qa-public.json"
    observed = store.read(qa_file).get("theme_snapshot")
    if not observed or store.read("design/selection.json").get("theme_snapshot") != observed:
        raise ValueError("发布受限：当前实测主题版本与 B 预览不符，请更新预览并确认")
    from .pages import require_market_policies
    policies = require_market_policies(store, data)
    ids = goods.require_catalog_complete(store)
    receipts = {key: file_hash(store, goods.product_file(key, "complete")) for key in ids}
    return {"policies": policies, "B": run["approvals"]["B"]["artifact_hash"], "C": run["approvals"]["C"]["artifact_hash"],
            "catalog": sha256(dump(receipts).encode()).hexdigest()}
