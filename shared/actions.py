import hashlib
import json
import re
from .storage import instant, now
from . import qa
from .state import approval_current, check_admin

ALLOWED = {"settings", "shipping", "returns", "product_content", "product_draft_import", "product_availability",
           "product_inventory", "product_test_media", "product_test_listing", "product_fit_details",
           "pages", "navigation", "theme_draft", "theme_live", "protected_theme_activation", "publish"}
SETTING_KEYS = {"store_name", "company_name", "support_email", "phone", "public_contact_address",
                "market_settings", "store_language", "currency"}
DRAFT_ROLES = {"unpublished", "development"}
LIVE_ROLES = {"main", "live"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def live_scope(store, run, kind, before, desired, evidence):
    if run["mode"] != "live":
        return
    if not isinstance(before, dict) or not isinstance(desired, dict):
        raise ValueError("真实写入用对象记录已核对字段")
    if kind == "settings" and (set(before) | set(desired)) - SETTING_KEYS:
        raise ValueError("设置范围只包括经营展示及市场基础配置")
    if kind == "theme_draft":
        allowed_roles = (DRAFT_ROLES | LIVE_ROLES) if run.get("shop_use") == "new_store" else DRAFT_ROLES
        if (before.get("role") not in allowed_roles | {"new_unpublished"}
                or desired.get("role") not in allowed_roles):
            raise ValueError("主题草稿写入只可指向已核对的未发布主题")
    elif kind == "theme_live":
        if run.get("shop_use", "existing") == "existing":
            if not evidence:
                raise ValueError("此操作影响线上店铺全局资源，需保存该项明确授权")
            store.evidence(evidence)
        if before.get("role") not in LIVE_ROLES | DRAFT_ROLES or desired.get("role") not in LIVE_ROLES:
            raise ValueError("在线 Dawn 主题写入须指向目标主主题（main/live）")
    elif kind != "publish" and run.get("shop_use", "existing") == "existing":
        if not evidence:
            raise ValueError("此操作影响线上店铺全局资源，需保存该项明确授权")
        store.evidence(evidence)


def check_settings(data, desired):
    from .facts import confirmed, market_countries
    values = confirmed(data)
    markets = market_countries(values)

    def match(key, value):
        if key not in values or qa.normalize(key, value) != qa.normalize(key, values[key]):
            raise ValueError(f"后台设置与已确认事实不符：{key}")

    fields = {"store_name": "brand.display_name", "company_name": "company.legal_name",
              "support_email": "company.support_email", "phone": "company.phone",
              "public_contact_address": "company.public_contact_address"}
    for field, value in desired.items():
        if field in fields:
            match(fields[field], value)
        elif field == "market_settings":
            if not isinstance(value, dict) or not value:
                raise ValueError("市场设置需要按国家列出实际变更字段")
            for country, changes in value.items():
                if country not in markets or not isinstance(changes, dict) or not changes or changes.keys() - {"currency", "language", "storefront_domain"}:
                    raise ValueError("市场设置应对应已确认市场的币种、语言或域名")
                for name, setting in changes.items():
                    match(f"market.{country}.{name}", setting)
        else:
            name = "language" if field == "store_language" else "currency"
            key = f"shop.{name}"
            if key not in values and len(markets) == 1:
                key = f"market.{markets[0]}.{name}"
            match(key, value)


CONTACT_FIELDS = {"public_contact_address": "company.public_contact_address",
                  "phone": "company.phone", "support_email": "company.support_email"}


def setup_plan(store, snapshot, binding_id):
    from .facts import confirmed, market_countries
    with store.locked():
        run = store.read("run-state.json")
        data = store.read("store-facts.json")
        values = confirmed(data)
        if snapshot.get("shop_domain") != store.shop:
            raise ValueError("设置快照属于另一店铺")
        if run["mode"] == "live":
            check_admin(store, run, binding_id, snapshot.get("admin_check"), require_fresh=True)
        evidence = store.evidence(snapshot["evidence"])
        observed = snapshot["contacts"]
        if not isinstance(observed, dict) or observed.keys() != CONTACT_FIELDS.keys():
            raise ValueError("请先读回地址、客服邮箱与电话，空字段也须记录")
        contacts = {}
        for field, key in CONTACT_FIELDS.items():
            value = values.get(key)
            before = observed[field]
            status = ("needs_fact" if not value else "fill" if not before else
                      "matches" if qa.normalize(key, before) == qa.normalize(key, value) else "compare_in_a")
            contacts[field] = dict(before=before, desired=value, status=status)
        countries = market_countries(values)
        actual = snapshot["markets"]
        if not isinstance(actual, dict) or set(actual) != set(countries) or not countries:
            raise ValueError("请逐个读回已确认目标市场实际命中的配送规则，空区也须记录")
        desired = standard_shipping(values)
        shipping = {country: dict(before=actual[country], desired=desired.get(country),
                                 matches=country in desired and shipping_matches(actual[country], desired[country]))
                    for country in countries}
        result = dict(shop_domain=store.shop, facts_version=data["version"], contacts=contacts,
                      shipping=shipping, observed_at=now(), evidence=evidence)
        store.write("setup-plan.json", result)
        return result


def standard_shipping(values):
    from .facts import market_countries
    result = {}
    for country in market_countries(values):
        prefix = f"market.{country}."
        fields = ("currency", "shipping.handling_days", "shipping.transit_days", "shipping.fee")
        if any(prefix + key not in values for key in fields):
            continue
        currency, handling, transit, fee = (values[prefix + key] for key in fields)
        if qa.money(fee) != ("0", currency):
            continue
        result[country] = dict(rates=[dict(name="Standard Shipping", amount="0", currency=currency, condition=None)],
                               handling_days=list(qa.normalize(prefix + "shipping.handling_days", handling)),
                               transit_days=list(qa.normalize(prefix + "shipping.transit_days", transit)))
    return result


def shipping_matches(actual, expected):
    if not isinstance(actual, dict) or not isinstance(actual.get("rates"), list) or len(actual["rates"]) != 1:
        return False
    rate = actual["rates"][0]
    if not isinstance(rate, dict) or rate.get("name") != "Standard Shipping" or rate.get("condition") is not None:
        return False
    try:
        return (qa.money(rate) == ("0", expected["rates"][0]["currency"]) and
                all(qa.normalize(f"market.US.shipping.{field}", actual.get(field)) == tuple(expected[field])
                    for field in ("handling_days", "transit_days")))
    except ValueError:
        return False


def require_setup_readback(store, data):
    from .facts import confirmed, market_countries
    values = confirmed(data)
    if not store.file("setup-plan.json").is_file():
        raise ValueError("缺少本店最新的地址、联系方式和配送规则读回")
    plan = store.read("setup-plan.json")
    desired = standard_shipping(values)
    if (not desired or set(desired) != set(market_countries(values))
            or set(plan["shipping"]) != set(desired)):
        raise ValueError("第 2 步需要各目标市场完整的免费标准配送及实际履约时效")
    if any(not shipping_matches(plan["shipping"][country]["before"], rate) for country, rate in desired.items()):
        raise ValueError("第 2 步须刷新 Shopify 并读回每个市场唯一的免费 Standard Shipping")
    if any(qa.normalize(key, plan["contacts"][field]["before"]) != qa.normalize(key, values.get(key))
           for field, key in CONTACT_FIELDS.items()) or any(not values.get(key) for key in CONTACT_FIELDS.values()):
        raise ValueError("第 2 步须刷新 Shopify 并读回已确认的地址、电话与邮箱")
    store.evidence(plan["evidence"])


def check_product_draft_import(before, desired):
    if set(before) != {"products"} or set(desired) != {"products"}:
        raise ValueError("商品导入须记录导入前后的商品清单")
    existing, products = before["products"], desired["products"]
    if not isinstance(existing, dict) or not isinstance(products, dict) or not products:
        raise ValueError("商品导入须按 URL handle 记录商品")
    if existing.keys() & products.keys():
        raise ValueError("待导入商品已存在，请先与 Shopify 读回结果核对")

    fields = {"title", "sku", "price", "status", "published", "inventory_quantity"}
    seen_skus = {item["sku"] for item in existing.values()}
    for handle, product in products.items():
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", handle) or set(product) != fields:
            raise ValueError("商品草稿须提供 URL handle、标题、SKU、价格及销售状态")
        if (product["status"] != "draft" or product["published"] is not False
                or type(product["inventory_quantity"]) is not int or product["inventory_quantity"] != 0):
            raise ValueError("仅可创建未发布且库存为零的商品草稿")
        sku = product["sku"]
        if not isinstance(sku, str) or not sku.strip() or sku in seen_skus:
            raise ValueError("商品草稿须使用唯一 SKU")
        if (not isinstance(product["title"], str) or not product["title"].strip()
                or not isinstance(product["price"], str)
                or not re.fullmatch(r"[0-9]+\.[0-9]{2}", product["price"])):
            raise ValueError("商品草稿须提供标题和两位小数的价格")
        seen_skus.add(sku)


def check_product_availability(before, desired):
    if set(before) != {"products"} or set(desired) != {"products"}:
        raise ValueError("商品上架须记录前后状态")
    old, new = before["products"], desired["products"]
    if not isinstance(old, dict) or not isinstance(new, dict) or not old or old.keys() != new.keys():
        raise ValueError("商品上架只能改变已核对的 Shopify 商品")
    for product_id, original in old.items():
        if not re.fullmatch(r"[1-9][0-9]*", product_id) or not isinstance(original, dict):
            raise ValueError("商品上架需要有效的 Shopify 商品编号")
        sku = original.get("sku")
        safe_stock = dict(sku=sku, inventory_quantity=0, tracks_inventory=True, continue_selling=False)
        if (not isinstance(sku, str) or not sku.strip()
                or type(original.get("inventory_quantity")) is not int
                or original.get("tracks_inventory") is not True
                or original.get("continue_selling") is not False
                or digest(original) != digest(dict(safe_stock, status="draft", channels=[]))
                or digest(new[product_id]) != digest(dict(safe_stock, status="active", channels=["Online Store"]))):
            raise ValueError("流程测试仅可将零库存、禁止超卖的草稿加入 Online Store")


def check_product_inventory(before, desired):
    key = "variants" if isinstance(before, dict) and "variants" in before else "products"
    if any(not isinstance(snapshot, dict) or set(snapshot) != {"location", key}
           for snapshot in (before, desired)):
        raise ValueError("库存调整须记录地点和逐款可售数量")
    location = before["location"]
    if not isinstance(location, str) or not location.strip() or location != desired["location"]:
        raise ValueError("库存调整只能在同一已核对地点执行")
    original, updated = before[key], desired[key]
    if not isinstance(original, dict) or not isinstance(updated, dict) or not original or original.keys() != updated.keys():
        raise ValueError("库存调整只能针对已核对的 Shopify 商品")
    fields = {"sku", "available", "product_id"} if key == "variants" else {"sku", "available"}
    for item_id, old in original.items():
        new = updated[item_id]
        if (not isinstance(item_id, str) or not re.fullmatch(r"[1-9][0-9]*", item_id)
                or any(not isinstance(row, dict) or set(row) != fields
                       for row in (old, new))):
            raise ValueError("库存调整须记录商品编号、SKU 和可售数量")
        if key == "variants" and (not isinstance(old["product_id"], str)
                                  or not re.fullmatch(r"[1-9][0-9]*", old["product_id"])
                                  or old["product_id"] != new["product_id"]):
            raise ValueError("库存调整须保留变体所对应的 Shopify 商品编号")
        if (not isinstance(old["sku"], str) or not old["sku"].strip() or old["sku"] != new["sku"]
                or type(old["available"]) is not int or type(new["available"]) is not int or new["available"] < 0):
            raise ValueError("库存调整须保持原 SKU，目标可售数量必须是非负整数")


def check_product_fit_details(target, before, desired):
    if (not re.fullmatch(r"[1-9][0-9]*", target)
            or any(set(snapshot) != {"description_html"} or not isinstance(snapshot["description_html"], str)
                   for snapshot in (before, desired))):
        raise ValueError("尺寸说明只能修改已核对商品的描述")
    original = before["description_html"]
    updated = desired["description_html"]
    if (not updated.startswith(original)
            or not re.fullmatch(r"<p>[^<>]+</p>", updated[len(original):])):
        raise ValueError("尺寸说明只能在原描述末尾追加一个纯文本段落")


def check_product_test_media(store, before, desired):
    from .goods import inspect_media

    if before != {"files": {}} or set(desired) != {"files"} or not isinstance(desired["files"], dict):
        raise ValueError("测试媒体上传需要核对本批文件名尚未占用")
    files = desired["files"]
    if not 1 <= len(files) <= 30:
        raise ValueError("测试批次须包含 1–30 张商品图")
    for name, item in files.items():
        if (not re.fullmatch(r"[a-z0-9-]+\.jpg", name) or not isinstance(item, dict)
                or set(item) != {"file", "sha256"} or item["file"].rsplit("/", 1)[-1] != name
                or inspect_media(store, item["file"])["sha256"] != item["sha256"]):
            raise ValueError("测试媒体的文件名和原图指纹须一致")


def check_product_test_listing(store, target, before, desired):
    fields = {"status", "channels", "variants"}
    if (not re.fullmatch(r"[1-9][0-9]*", target) or set(before) != fields or set(desired) != fields
            or before["status"] != "draft" or before["channels"] != []
            or desired["status"] != "active" or desired["channels"] != ["Online Store"]):
        raise ValueError("测试上架仅可将未发布草稿加入 Online Store")
    variant_fields = {"sku", "price", "quantity", "tracks", "oversell"}
    for snapshot in (before, desired):
        variants = snapshot["variants"]
        if not isinstance(variants, list) or not 1 <= len(variants) <= 30:
            raise ValueError("测试商品须记录实际变体")
        seen = set()
        for variant in variants:
            fields = variant_fields if snapshot is before else variant_fields | {"options", "image"}
            if (not isinstance(variant, dict) or set(variant) != fields
                    or not isinstance(variant["sku"], str) or not variant["sku"].strip()
                    or variant["sku"] in seen or type(variant["quantity"]) is not int or variant["quantity"] != 0
                    or variant["tracks"] is not True or variant["oversell"] is not False
                    or not isinstance(variant["price"], str) or not re.fullmatch(r"[0-9]+\.[0-9]{2}", variant["price"])):
                raise ValueError("测试变体须使用唯一 SKU、跟踪零库存并关闭缺货续卖")
            seen.add(variant["sku"])
            if snapshot is desired:
                options = variant["options"]
                if (variant["price"] == "0.00" or not isinstance(options, list) or not options
                        or any(not isinstance(option, str) or not option.strip() for option in options)
                        or not isinstance(variant["image"], str)
                        or not re.fullmatch(r"https://cdn\.shopify\.com/s/files/[^?#]+", variant["image"])):
                    raise ValueError("上架前须为各测试变体记录售价、选项和 Shopify 图")


def publish_ready(store, run, data, target, before):
    from .rules import require_identity_clear
    require_identity_clear(store)
    approval = run["approvals"]["D"]
    if run["mode"] != "live" or approval.get("purpose") != "publish" or approval["target"] != target:
        raise ValueError("发布受限：需要该草稿主题的发布授权")
    report = store.read("qa-draft.json")
    if (not report["passed"] or not qa.fresh(report["completed_at"]) or report["theme_id"] != target
            or report["facts_version"] != data["version"] or report["capture_hash"] != approval.get("capture_hash")
            or report.get("content_generation") != run.get("content_generation", 0)
            or not before.get("theme_snapshot") or report.get("theme_snapshot") != before["theme_snapshot"]):
        raise ValueError("发布受限：草稿或店铺内容已变更，需重新复查并确认")
    for item in (store.path / "actions").glob("*.json"):
        pending = store.read(f"actions/{item.name}")
        if pending["status"] == "prepared" and pending["kind"] != "publish":
            raise ValueError("发布受限：已有写入尚未回读，先核对现场状态")
    from .approvals import require_release
    if require_release(store, run, data, target) != approval.get("release_artifacts"):
        raise ValueError("发布受限：设计或商品成品已更新，请重新确认 D")
    capture = store.read("capture-draft.json")
    fresh = qa.compare(store, capture)
    if not fresh["passed"] or fresh["capture_hash"] != report["capture_hash"]:
        raise ValueError("发布受限：草稿原始复查记录无法验证")


def check_protected_theme_activation(target, before, desired):
    fields = {"active_theme_id", "target_role", "password_protected", "theme_snapshot"}
    if (any(set(snapshot) != fields for snapshot in (before, desired))
            or not re.fullmatch(r"[1-9][0-9]*", target)
            or not isinstance(before["active_theme_id"], str)
            or not re.fullmatch(r"[1-9][0-9]*", before["active_theme_id"])
            or before["active_theme_id"] == target
            or before["target_role"] != "unpublished"
            or before["password_protected"] is not True
            or not isinstance(before["theme_snapshot"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", before["theme_snapshot"])
            or desired != dict(before, active_theme_id=target, target_role="live")):
        raise ValueError("验收切换只允许在保持密码保护和主题版本的前提下启用指定草稿")


def prepare(store, kind, target, before, desired, location, backup, live_impact_evidence=None,
            binding_id=None, admin_check=None):
    if kind not in ALLOWED or not target or not location:
        raise ValueError("此系统未授权这类写入")
    with store.locked():
        run = store.read("run-state.json")
        proof = check_admin(store, run, binding_id, admin_check, require_fresh=(kind == "publish")) if run["mode"] == "live" else None
        store.evidence(backup)
        data = store.read("store-facts.json")
        if run["paused"]:
            raise ValueError("任务暂停")
        live_scope(store, run, kind, before, desired, live_impact_evidence)
        if kind == "settings" and run["mode"] == "live":
            check_settings(data, desired)
        if kind == "product_draft_import":
            check_product_draft_import(before, desired)
        if kind == "product_availability":
            check_product_availability(before, desired)
        if kind == "product_inventory":
            check_product_inventory(before, desired)
        if kind == "product_fit_details":
            check_product_fit_details(target, before, desired)
        if kind == "product_test_media":
            check_product_test_media(store, before, desired)
        if kind == "product_test_listing":
            if (set(before) != {"products"} or set(desired) != {"products"}
                    or not isinstance(before["products"], dict) or not isinstance(desired["products"], dict)
                    or not 1 <= len(before["products"]) <= 10
                    or before["products"].keys() != desired["products"].keys()):
                raise ValueError("测试批次须对照同一组已有 Shopify 草稿")
            for product_id, snapshot in before["products"].items():
                check_product_test_listing(store, product_id, snapshot, desired["products"][product_id])
        if kind == "product_content":
            from .goods import safe_patch
            safe_patch(store, target, before, desired)
        gate = {"settings": "A", "shipping": "A", "returns": "A", "product_content": "C", "publish": "D"}.get(kind)
        if gate and not approval_current(run, data, gate, store):
            raise ValueError(f"此操作需要确认 {gate}")
        identifier = digest([store.shop, kind, target, desired])[:20]
        path = f"actions/{identifier}.json"
        old = store.read(path) if store.file(path).exists() else {}
        if kind == "product_content" and old and old["facts_version"] != data["version"]:
            if old["status"] == "prepared":
                raise ValueError("既有商品写入待复验，请先核对或核销旧动作")
            identifier = digest([store.shop, kind, target, desired, data["version"]])[:20]
            path = f"actions/{identifier}.json"
            old = store.read(path) if store.file(path).exists() else {}
        if old.get("status") == "verified":
            if digest(before) == old["after_hash"]:
                return old
            raise ValueError("现场出现后续更改，请先合并，避免覆盖")
        if kind == "publish":
            publish_ready(store, run, data, target, before)
        if kind == "protected_theme_activation":
            if run["mode"] != "live" or (run.get("shop_use", "existing") == "existing" and not live_impact_evidence):
                raise ValueError("锁店验收切换需要真实店铺和此次明确授权")
            if run.get("menu") == "1" and not (approval_current(run, data, "B", store) and approval_current(run, data, "C", store)):
                raise ValueError("新建站模式须先完成商品样板确认 C 与网站视觉方案装修确认 B，才能切换启用草稿主题")
            check_protected_theme_activation(target, before, desired)
            if any(store.read(f"actions/{item.name}")["status"] == "prepared"
                   for item in (store.path / "actions").glob("*.json") if item.stem != identifier):
                raise ValueError("锁店验收切换前须完成其他写入的回读")
        if old.get("status") == "prepared":
            if digest(before) != old["before_hash"]:
                raise ValueError("既有写入待复验，先刷新判断是否已保存或发生冲突")
            if old["facts_version"] == data["version"]:
                if proof is not None:
                    old.update(prepare_admin_check=proof)
                    store.write(path, old)
                return old
        for previous in (store.path / "actions").glob("*.json"):
            if previous.stem != identifier:
                attempt = store.read(f"actions/{previous.name}")
                if attempt["status"] == "prepared" and (attempt["kind"], attempt["target"]) == (kind, target):
                    raise ValueError("该对象有另一项待核销写入，先刷新并处理原任务")
        result = dict(id=identifier, shop_domain=store.shop, facts_version=data["version"], kind=kind,
                      target=target, location=location, backup=backup, before_hash=digest(before),
                      desired_hash=digest(desired), status="prepared", prepared_at=now())
        if live_impact_evidence:
            result["live_impact_evidence"] = live_impact_evidence
        if proof is not None:
            result["prepare_admin_check"] = proof
        store.write(path, result)
        return result


def verify(store, identifier, after, evidence, observed_at, reconcile=False, abandon=False,
           binding_id=None, admin_check=None):
    if not re.fullmatch(r"[a-f0-9]{20}", identifier):
        raise ValueError("动作编号无效")
    with store.locked():
        record = store.read(f"actions/{identifier}.json")
        if record["id"] != identifier or record["shop_domain"] != store.shop:
            raise ValueError("动作编号或店铺不匹配")
        run = store.read("run-state.json")
        proof = None
        if run["mode"] == "live":
            proof = check_admin(store, run, binding_id, admin_check, not_before=record["prepared_at"],
                                require_fresh=(record["kind"] == "publish"))
        store.evidence(evidence)
        revision = store.read("store-facts.json")["version"]
        if record["facts_version"] != revision and not (reconcile or abandon):
            raise ValueError("事实库变更，请刷新目标控件并复查旧动作")
        if instant(observed_at) < instant(record["prepared_at"]) or instant(observed_at) > instant(now()):
            raise ValueError("证据须在写入准备之后实际读取")
        value = digest(after)
        if record["status"] == "verified":
            if value == record["after_hash"] and not abandon:
                return record
            raise ValueError("先前已验证写入，当前读到的是另一现场版本")
        if record["status"] == "abandoned":
            raise ValueError("该任务已核销")
        if abandon:
            if value != record["before_hash"]:
                raise ValueError("现场和备份不同，请先确认是否已经保存或发生冲突")
            record.update(status="abandoned", evidence=evidence, rechecked_at=observed_at)
        else:
            if value != record["desired_hash"]:
                raise ValueError("重新加载后读到的值未达到预期")
            run["content_generation"] = run.get("content_generation", 0) + 1
            store.write("run-state.json", run)
            record.update(status="verified", after_hash=value, evidence=evidence, rechecked_at=observed_at,
                          verified_facts_version=revision)
        if proof is not None:
            record["readback_admin_check"] = proof
        store.write(f"actions/{identifier}.json", record)
        return record
