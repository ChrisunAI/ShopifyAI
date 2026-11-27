import hashlib
import re
from html import unescape
import struct
from xml.etree import ElementTree
from .storage import public_url

VIEWS = {"front": "main", "side": "angle", "back": "angle", "detail": "detail",
         "scale": "specification", "lifestyle": "use", "package": "package"}
SOURCE_KINDS = {"merchant_photo", "supplier_photo", "shopify_uploaded", "ai", "unknown", "restricted"}
CHECKS = {"shape", "color", "details", "quantity", "view", "crop"}
LIVE_EXTRA_CHECKS = {"no_foreign_text", "no_watermark"}
QUALITY_OPTIONAL_CHECKS = {"no_garbled_text", "target_market_localized", "consistent_studio_style"}
OPERATIONS = {"original", "crop", "background", "composite"}
IPTC_FIELD = "{http://iptc.org/std/Iptc4xmpExt/2008-02-29/}DigitalSourceType"
AI_TYPES = {"trainedAlgorithmicMedia", "compositeSynthetic", "compositeWithTrainedAlgorithmicMedia"}
CJK_PATTERN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
TEMP_FILENAME = re.compile(r"(?:^|[-_])test(?:[-_.]|$)", re.I)
TITLE_NOISE = re.compile(r"(?:【|】|\||1688|跨境专供|包邮|爆款|新品首发|\bSKU\s*:)", re.I)
STOREFRONT_TITLE_MAX_LATIN = 58
STOREFRONT_TITLE_MAX_CJK = 28
SEO_TITLE_MAX_LATIN = 75
SEO_TITLE_MAX_CJK = 40


LISTING_FIELDS = ("title", "description_html", "seo_title", "seo_description")
CORE_SPECS = ("dimensions", "material", "whats_in_box")
# Merchants may supply a bespoke sequence when none of these categories fits.
SHOT_GUIDES = {
    "home": ["统一棚拍立体主图", "目标市场真实家居大景", "材质织纹与工艺微距特写", "核心功能或使用演示", "真实配件或收纳细节图"],
    "window-coverings": ["统一暖浅底立体主图（非死板矩形）", "目标市场卧室或客厅窗框安装大景", "面料肌理与遮光层微距特写", "免打孔安装结构与光效对比", "裁剪测量或绑带使用细节"],
    "apparel": ["4:5 竖版正面版型穿搭主图", "4:5 侧面与背面廓形展示", "面料织纹与走线微距特写", "目标市场街头或日常穿搭场景", "领口、袖口或五金细节特写"],
    "beauty": ["极简柔光瓶身洁净棚拍主图", "膏体/精华质地微距微光特写", "洗漱台或梳妆台真实生活场景", "日常护肤步骤上脸/手背使用演示", "全套成分质感氛围或礼盒包装图"],
    "electronics": ["极简科技感 45° 立体硬件主图", "欧美现代桌面真实多设备使用场景", "接口、按键与工艺外壳微距特写", "核心功率/折叠/便携尺寸对比场景", "包装内整套主机与线材平铺静物图"],
    "kitchen": ["暖调自然光器皿洁净立体主图", "欧美开放式厨房/餐桌真实烹饪场景", "釉面/涂层/木柄材质微距特写", "盛装食材或操作握持实景演示", "叠放收纳与全套器皿尺寸比例图"],
    "pet": ["统一柔和棚拍宠物用品洁净主图", "欧美家居/户外真实宠物使用场景", "耐磨面料、扣具或安全边缘特写", "穿戴/拆洗/互动功能演示", "尺寸比例参考与配件平铺图"],
    "outdoor": ["高质感硬朗棚拍装备主图", "真实山野/露营/徒步使用场景大景", "防水面料、拉链或金属五金特写", "收纳折叠与轻量化携带演示", "全套配件与户外搭配实景图"],
    "jewelry": ["高留白微距柔光珠宝棚拍主图", "真实颈部/手部自然光佩戴特写", "金属光泽、镶嵌与扣件微距特写", "日常穿搭氛围半身 Lookbook 场景", "精致礼盒包装与叠戴搭配图"],
    "accessories": ["统一洁净棚拍主图", "材质与五金细节特写", "结构、分层或连接特写", "目标市场真实日常佩戴/使用场景", "收纳容量与搭配展示图"],
    "baby": ["柔和低饱和暖浅底洁净主图", "欧美温馨婴儿房/居家安全使用场景", "母婴级柔和面料与圆润边缘特写", "轻松穿脱/清洗/调节功能演示", "尺寸参照与配件平铺图"],
    "fitness": ["简洁现代力量感器材主图", "欧美明亮居家健身房真实使用场景", "防滑纹理、受力结构与材质特写", "多动作训练姿态使用演示", "折叠收纳与整套配件展示图"],
}
AMAZON_HOSTS = {"amazon.com", "amazon.ca", "amazon.com.mx", "amazon.com.br", "amazon.co.uk",
                "amazon.de", "amazon.fr", "amazon.it", "amazon.es", "amazon.nl", "amazon.se",
                "amazon.pl", "amazon.com.be", "amazon.ie", "amazon.co.jp", "amazon.com.au",
                "amazon.in", "amazon.sg", "amazon.ae", "amazon.sa", "amazon.com.tr", "amazon.co.za"}


def shot_briefs(product):
    briefs = product.get("shot_briefs", SHOT_GUIDES.get(product.get("category"), []))
    if not isinstance(briefs, list) or any(not isinstance(v, str) or not v.strip() for v in briefs):
        raise ValueError("镜头计划需要清晰的拍摄目的")
    if briefs and (not 5 <= len(briefs) <= 7 or len({v.strip().casefold() for v in briefs}) != len(briefs)):
        raise ValueError("每件商品规划 5–7 个互异的镜头目的")
    return briefs


def fingerprint(store, path):
    return hashlib.sha256(store.file(store.evidence(path)).read_bytes()).hexdigest()


def plan(product):
    for key in ("sku", "title"):
        if not product.get(key):
            raise ValueError(f"商品原始记录缺少 {key}")
    images = product.get("source_images", [])
    shots = [{"kind": VIEWS[image["view"]], "source": image["file"], "view": image["view"],
              "variant_id": image.get("variant_id")}
             for image in images if image.get("view") in VIEWS and image.get("file")]
    shots.sort(key=lambda shot: shot["kind"] != "main")
    if not shots and images and images[0].get("file"):
        shots = [{"kind": "review_original", "source": images[0]["file"], "view": "unknown",
                  "variant_id": images[0].get("variant_id")}]
    variants = set(product.get("variant_ids", []))
    frontal_ids = {shot["variant_id"] for shot in shots if shot["kind"] == "main"}
    attrs = product.get("verified_attributes", {})
    missing_specs = [key for key in CORE_SPECS if not str(attrs.get(key, "")).strip()]
    return dict(sku=product["sku"], shots=shots[:7], target_range=[5, 7],
                missing_variant_photos=sorted(variants - frontal_ids),
                missing_specs=missing_specs,
                source_attributes=attrs,
                request_if_needed="需要展示背面、尺寸或包装时，请提供对应实拍或已核实资料。" if len(shots) < 5 else "",
                check_each_sku=["变体颜色", "结构保真", "附件数量", "无中文/无水印", "原创构图", "前台媒体替换"])


def _binary_image(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and len(data) >= 33:
        size = struct.unpack(">II", data[16:24])
        offset = 8
        xmp = []
        while offset + 12 <= len(data):
            length, tag = struct.unpack(">I4s", data[offset:offset + 8])
            if offset + length + 12 > len(data):
                break
            value = data[offset + 8:offset + 8 + length]
            if tag == b"iTXt" and value.startswith(b"XML:com.adobe.xmp\0\0\0"):
                parts = value.split(b"\0", 5)
                if len(parts) == 6:
                    xmp.append(parts[-1])
            if tag == b"IEND":
                return size, xmp
            offset += length + 12
    if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
        offset, size, xmp = 2, None, []
        while offset + 4 <= len(data) and data[offset] == 255:
            tag = data[offset + 1]
            if tag == 0xDA:
                if size:
                    return size, xmp
                break
            if tag == 255:
                offset += 1
                continue
            length = int.from_bytes(data[offset + 2:offset + 4], "big")
            if length < 2 or offset + 2 + length > len(data):
                break
            value = data[offset + 4:offset + 2 + length]
            if tag in {0xC0, 0xC1, 0xC2, 0xC3} and len(value) >= 5:
                height, width = struct.unpack(">HH", value[1:5])
                size = (width, height)
            if tag == 0xE1 and value.startswith(b"http://ns.adobe.com/xap/1.0/\0"):
                xmp.append(value.split(b"\0", 1)[1])
            offset += 2 + length
    raise ValueError("图片应为有效的 JPEG 或 PNG；保留其他格式的原件，制作同图核对副本")


def inspect_media(store, filename):
    data = store.file(store.evidence(filename)).read_bytes()
    (width, height), packets = _binary_image(data)
    if min(width, height) <= 0:
        raise ValueError("图片尺寸无效")
    types = set()
    for packet in packets:
        try:
            root = ElementTree.fromstring(packet)
        except ElementTree.ParseError:
            continue
        for item in root.iter():
            raw = item.text if item.tag == IPTC_FIELD else item.attrib.get(IPTC_FIELD)
            if not raw and item.tag == IPTC_FIELD:
                raw = item.attrib.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}resource")
            if raw and raw.strip().startswith("http://cv.iptc.org/newscodes/digitalsourcetype/"):
                types.add(raw.strip().rsplit("/", 1)[-1])
    return dict(dimensions=[width, height], sha256=hashlib.sha256(data).hexdigest(),
                ai_metadata=sorted(types & AI_TYPES))


def bound_version(store, payload):
    from .state import current
    data = store.read("store-facts.json")
    version = data["version"]
    if payload["shop_domain"] != store.shop or not current(data, "sample", payload.get("facts_version")):
        raise ValueError("目录或图片审查过期，或属于另一店铺")
    return version


def catalog(store, payload):
    version = bound_version(store, payload)
    products = []
    live = store.read("run-state.json")["mode"] == "live"
    seen = set()
    for product in payload["products"]:
        result = plan(product)
        result.update(category=product.get("category", ""), shot_briefs=shot_briefs(product),
                      source_title=product["title"])
        product_id = str(product.get("product_id") or product["sku"])
        variants = product.get("variant_ids", [])
        if live and (not product.get("product_id") or not variants):
            raise ValueError("真实商品需要 Shopify 商品 ID 及实际变体 ID，包括默认变体")
        if not product_id.strip() or product_id in seen:
            raise ValueError("商品目录需要稳定且唯一的 Shopify 商品 ID")
        if len(variants) != len(set(variants)) or any(not isinstance(v, str) or not v.strip() for v in variants):
            raise ValueError("商品变体 ID 必须是唯一的非空字符串")
        seen.add(product_id)
        sources = []
        keys = set()
        for entry in product.get("source_images", []):
            filename = entry["file"]
            variant_id = entry.get("variant_id")
            view = entry["view"]
            if variant_id is not None and variant_id not in variants:
                raise ValueError("商品原图变体与该商品不符")
            if view not in VIEWS and view != "unknown":
                raise ValueError("无法识别原图角度")
            key = (filename, variant_id, view)
            if key in keys:
                continue
            keys.add(key)
            source_kind = entry.get("source_kind") or "merchant_photo"
            if source_kind not in SOURCE_KINDS:
                raise ValueError("商品原图来源标识无效")
            rights_status = entry.get("rights_status") or ("revoked" if source_kind == "restricted" else "authorized_by_store")
            if rights_status not in {"authorized_by_store", "explicit_evidence", "revoked"}:
                raise ValueError("商品原图授权状态无效")
            source = dict(file=filename, variant_id=variant_id, view=view, source_kind=source_kind,
                          rights_status=rights_status,
                          rights_evidence=entry.get("rights_evidence"),
                          source_has_chinese_text=bool(entry.get("source_has_chinese_text", False)),
                          **inspect_media(store, filename))
            if source["rights_evidence"]:
                source["rights_sha256"] = fingerprint(store, source["rights_evidence"])
            sources.append(source)
        result.update(product_id=product_id, variant_ids=variants, sources=sources,
                      rights_pending=[s["file"] for s in sources if s["source_kind"] == "restricted" or s.get("rights_status") == "revoked"])
        products.append(result)
    output = dict(shop_domain=store.shop, facts_version=version, products=products)
    if payload.get("inventory_evidence"):
        output["inventory_evidence"] = payload["inventory_evidence"]
        output["inventory_sha256"] = fingerprint(store, payload["inventory_evidence"])
        if type(payload.get("inventory_count")) != int or len(products) != payload["inventory_count"]:
            raise ValueError("商品数与 Shopify 完整目录记录不符，请检查分页及过滤条件")
    store.write("goods-plan.json", output)
    return output


def review_path(product_id):
    key = hashlib.sha256(str(product_id).encode()).hexdigest()[:20]
    return f"goods/media-{key}.json"


def review_media(store, payload):
    version = bound_version(store, payload)
    inventory = store.read("goods-plan.json")
    bound_version(store, inventory)
    product_id = str(payload["product_id"])
    product = next((item for item in inventory["products"] if item["product_id"] == product_id), None)
    if product is None:
        raise ValueError("图片审查需要对应商品目录")
    if not payload["images"]:
        raise ValueError("至少提供一项原图或候选图")
    images, approved, seen = [], [], set()
    for item in payload["images"]:
        operation = item["operation"]
        file, variant = item["file"], item.get("variant_id")
        if operation not in OPERATIONS:
            raise ValueError("只接受原图、裁剪、背景或场景编辑")
        if not isinstance(item["alt"], str) or not item["alt"].strip():
            raise ValueError("商品图需要目标语言的准确替代文字")
        sources = [entry for entry in product["sources"] if entry["file"] == item["source"] and entry["variant_id"] == variant]
        if not sources and variant is None:
            # 公共场景/细节/安装图允许基于该商品任意已登记变体原图生成
            sources = [entry for entry in product["sources"] if entry["file"] == item["source"]]
        if not sources:
            raise ValueError("候选图应使用同一 Shopify 变体的原图")
        source = next((entry for entry in sources if entry["view"] == item["view"]), None)
        if source is None or (item["view"] == "unknown" and operation != "original"):
            raise ValueError("候选图不能生成原图未提供的角度")
        if store.read("run-state.json")["mode"] == "live":
            require_rights(store, source)
        original = inspect_media(store, source["file"])
        if original["sha256"] != source["sha256"]:
            raise ValueError("商品原文件已更改，请重新登记")
        info = inspect_media(store, file)
        if info["sha256"] == source["sha256"] and operation != "original":
            raise ValueError("编辑候选与原图相同，请标记为原图")
        if operation == "original" and file != source["file"]:
            raise ValueError("原图应指向目录中的原图文件")
        proof = store.evidence(item["comparison_evidence"])
        # This records the browser/operator visual verdict. A checksum is not a visual similarity test.
        live = store.read("run-state.json")["mode"] == "live"
        checks = item.get("checks", {})
        passed = all(checks.get(check) is True for check in CHECKS)
        # 严格拦截含中文/非目标语言牛皮癣文字、1688 水印贴片、AI乱码文字、穿帮背景、风格不统一以及带 -test 的临时文件名
        if any(checks.get(flag) is False for flag in LIVE_EXTRA_CHECKS | QUALITY_OPTIONAL_CHECKS):
            passed = False
        if live and not all(checks.get(check) is True for check in LIVE_EXTRA_CHECKS):
            passed = False
        filename_only = file.rsplit("/", 1)[-1]
        if live and operation != "original" and (CJK_PATTERN.search(filename_only) or TEMP_FILENAME.search(filename_only)):
            raise ValueError(f"上传商品图文件名不可包含中文或临时测试标记：{filename_only}")
        w, h = info["dimensions"]
        if live and operation != "original" and max(w, h) / min(w, h) > 2.0:
            raise ValueError(f"商品图画幅比例失衡（{w}x{h}）：严禁生成竖向拼接多图，请使用 1:1 或 4:5 单主体实拍构图")
        eligible = passed and min(info["dimensions"]) >= 500
        generated = operation in {"background", "composite"}
        use_file = file if eligible else source["file"]
        actual = info if eligible else original
        originated_in_ai = generated or source["source_kind"] == "ai" or bool(original["ai_metadata"])
        confirmed_photo = source["source_kind"] in {"merchant_photo", "supplier_photo"}
        feed_eligible = eligible and (bool(info["ai_metadata"]) if originated_in_ai else confirmed_photo)
        record = dict(item, **info, use_file=use_file, status="verified" if eligible else "keep_original",
                      comparison_evidence=proof, comparison_sha256=fingerprint(store, proof), feed_eligible=feed_eligible)
        if item.get("generation_evidence"):
            record["generation_sha256"] = fingerprint(store, item["generation_evidence"])
        images.append(record)
        key = (use_file, variant)
        if eligible and key not in seen:
            approved.append(dict(file=use_file, variant_id=variant, alt=item["alt"], sha256=actual["sha256"]))
            seen.add(key)

    output = dict(shop_domain=store.shop, facts_version=version, product_id=product_id,
                  images=images, approved_media=approved, catalog_hash=product_hash(product))
    store.write(review_path(product_id), output)
    return output


def safe_patch(store, target, before, proposal):
    allowed = {"title", "description_html", "media", "replace_media", "seo_title", "seo_description", "alt_text", "translations"}
    if proposal.keys() - allowed:
        raise ValueError("商品方案只能改变展示字段")
    if store.read("run-state.json")["mode"] == "live":
        sample = require_product_sample(store, target)
        if any(proposal[key] != sample["listing"][key] for key in LISTING_FIELDS if key in proposal):
            raise ValueError("商品写入只能使用该商品已核对的四项文案")
        if "translations" in proposal and proposal["translations"] != sample["translations"]:
            raise ValueError("市场翻译与已审核的四项文案不符")
        if "alt_text" in proposal:
            raise ValueError("请在逐图核对时登记实际替代文字")
    if "media" in proposal and before.get("media") != proposal["media"]:
        path = review_path(target)
        review = store.read(store.evidence(path))
        bound_version(store, review)
        existing = before.get("media", [])
        requested = proposal["media"]
        replace_media = proposal.get("replace_media", True)
        if not replace_media and any(item not in requested for item in existing):
            raise ValueError("非替换模式下应保留现有 Shopify 图片")
        new_media = requested if replace_media else [item for item in requested if item not in existing]
        if (review["product_id"] != str(target) or not new_media
                or any(item not in review["approved_media"] for item in new_media)
                or [item for item in review["approved_media"] if item in new_media] != new_media):
            raise ValueError("商品图必须与该商品已核对的原创套图变体、文件和显示顺序一致")
        for media in new_media:
            if inspect_media(store, media["file"])["sha256"] != media["sha256"]:
                raise ValueError("已核对图片文件已更改，重新核对后再写入")


def product_hash(record):
    from .actions import digest
    return digest(record)


def require_rights(store, source):
    """店铺已上架商品图与自拍/供货图默认具备合法使用与改图授权；仅拦截显式受限/撤销素材，或被篡改的显式证明文件。"""
    if source.get("source_kind") == "restricted" or source.get("rights_status") == "revoked":
        raise ValueError("该商品素材已标记为受限或撤销授权，禁止使用")
    proof = source.get("rights_evidence")
    if proof and fingerprint(store, proof) != source.get("rights_sha256"):
        raise ValueError("已登记的商品素材授权文件已更改，请重新核对")


def product_record(store, product_id):
    inventory = store.read(store.evidence("goods-plan.json"))
    bound_version(store, inventory)
    for product in inventory["products"]:
        if product["product_id"] == str(product_id):
            return product
    raise ValueError("请先登记该 Shopify 商品及变体")


def product_file(product_id, name):
    return review_path(product_id).replace("media-", name + "-")


def listing_benchmark(store, review):
    """Support either category-level Amazon Top-1000 brand standard benchmark or explicit ASIN sources."""
    if not isinstance(review, dict):
        raise ValueError("商品文案需要品类级亚马逊头部品牌对标标准及本店应用说明")
    application = review.get("application")
    if not isinstance(application, str) or not application.strip():
        raise ValueError("请记录如何将头部品牌 Listing 标准应用到本店商品图文")
    hashes = {}
    sources = []
    if review.get("sources"):
        ids, brands = set(), set()
        for row in review["sources"]:
            parsed = public_url(row["url"])
            match = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)", parsed.path, re.I)
            host = parsed.hostname.removeprefix("www.")
            if (host not in AMAZON_HOSTS or not match
                    or any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("brand", "takeaway"))):
                raise ValueError("若记录具体 Amazon 页面，需提供真实商品页 URL、品牌与可借鉴要点")
            asin = match[1].upper()
            ids.add(asin)
            brands.add(row["brand"].strip().casefold())
            if row.get("evidence"):
                hashes[row["evidence"]] = fingerprint(store, row["evidence"])
            sources.append(dict(brand=row["brand"], takeaway=row["takeaway"],
                                evidence=row.get("evidence"), url=f"https://www.{host}/dp/{asin}"))
        if len(ids) < 1 or len(brands) < 1:
            raise ValueError("对标来源无效")
    else:
        # 品类级轻量对标：不因 Amazon 反爬卡死，要求明确品类卖点结构与视觉规范
        key_points = review.get("key_selling_points")
        if not isinstance(key_points, list) or len(key_points) < 3 or any(
                not isinstance(item, str) or not item.strip() for item in key_points):
            raise ValueError("品类对标需列出至少 3 条头部品牌核心卖点/决策维度")
    rank = review.get("rank_status", "unverified")
    if rank not in {"verified", "unverified"}:
        raise ValueError("rank_status 应为 verified 或 unverified")
    result = dict(mode="asin" if sources else "category", sources=sources,
                  key_selling_points=review.get("key_selling_points", []),
                  rank_status=rank, application=application, evidence_hashes=hashes)
    if rank == "verified":
        if not review.get("rank_evidence"):
            raise ValueError("需要可追溯的品牌前 1000 榜单证据")
        ref = review["rank_evidence"]
        result["rank_evidence"] = ref
        hashes[ref] = fingerprint(store, ref)
    return result


def listing_record(store, payload):
    from . import qa
    version = bound_version(store, payload)
    product = product_record(store, payload["product_id"])
    language_key = f'market.{payload["market"]}.language'
    facts = store.read("store-facts.json")["fields"]
    language = facts.get(language_key, {})
    if language.get("status") != "confirmed" or payload.get("language") != language["value"]:
        raise ValueError("商品文案应使用已确认市场的语言")
    listing = payload["listing"]
    if set(listing) != set(LISTING_FIELDS) or any(not isinstance(v, str) or
            not unescape(re.sub(r"<[^>]+>", "", v)).strip() for v in listing.values()):
        raise ValueError("需要完整的商品标题、HTML 详情、SEO 标题和 SEO 描述")
    non_zh = not str(payload["language"]).lower().startswith("zh")
    for key, text in listing.items():
        visible = unescape(re.sub(r"<[^>]+>", " ", text))
        if qa.PLACEHOLDERS.search(visible):
            raise ValueError(f"{key} 含模板占位文字，请替换为真实本地化文案")
        if non_zh and CJK_PATTERN.search(visible):
            raise ValueError(f"{key} 为非中文市场文案，禁止残留中文字符")
    # 双标题规范：站内展示标题简短聚焦（品类 + 核心尺寸，确保桌面/手机 1-2 行清爽不杂乱）；SEO 标题面向搜索关键词
    clean_title = " ".join(listing["title"].split())
    clean_seo_title = " ".join(listing["seo_title"].split())
    if TITLE_NOISE.search(clean_title):
        raise ValueError("站内商品标题 title 不可包含供应商货号、竖线堆词或促销符号，请保持简洁品牌风")
    max_title_len = STOREFRONT_TITLE_MAX_LATIN if non_zh else STOREFRONT_TITLE_MAX_CJK
    max_seo_len = SEO_TITLE_MAX_LATIN if non_zh else SEO_TITLE_MAX_CJK
    live = store.read("run-state.json")["mode"] == "live"
    if live and len(clean_title) > max_title_len:
        raise ValueError(
            f"站内商品标题 title 过长（{len(clean_title)} 字符，上限 {max_title_len}）："
            "请精简为「核心品类 + 关键尺寸」（如 Pleated Window Shade (24\" × 59\")），"
            "详细搜索关键词请写入 seo_title"
        )
    if live and len(clean_seo_title) > max_seo_len:
        raise ValueError(
            f"SEO 标题 seo_title 过长（{len(clean_seo_title)} 字符，上限 {max_seo_len}），"
            "建议控制在 50–65 字符以防搜索引擎截断"
        )
    checks = payload.get("field_evidence") or {}
    evidence_hashes = {}
    for key, entries in checks.items():
        if key not in LISTING_FIELDS or not isinstance(entries, list):
            raise ValueError(f"无效的字段证据声明：{key}")
        visible = unescape(re.sub(r"<[^>]+>", " ", listing[key]))
        for claim in entries:
            excerpt = claim.get("text", "")
            if excerpt and excerpt not in visible:
                raise ValueError(f"{key} 声明未对应实际文案")
            if claim.get("evidence"):
                path = claim["evidence"]
                evidence_hashes[path] = fingerprint(store, path)
            for fact_key in claim.get("fact_keys", []):
                if facts.get(fact_key, {}).get("status") != "confirmed":
                    raise ValueError("经营声明只能引用已确认的当前事实")
    if payload.get("all_claims_checked") is not True:
        raise ValueError("请核对所有卖点与经营声明的依据")
    record = dict(shop_domain=store.shop, facts_version=version, product_id=product["product_id"],
                market=payload["market"], language=payload["language"], listing=listing, field_evidence=checks,
                evidence_hashes=evidence_hashes, all_claims_checked=True, catalog_hash=product_hash(product))
    if live or "benchmark" in payload:
        record["benchmark"] = listing_benchmark(store, payload.get("benchmark"))
        sections = re.findall(r"<h[23]\b[^>]*>(.*?)</h[23]>", listing["description_html"], re.I | re.S)
        headings = {unescape(re.sub(r"<[^>]+>", "", item)).strip().casefold() for item in sections} - {""}
        if len(headings) < 3:
            raise ValueError("商品详情需符合头部品牌高转化结构（至少 3 个清晰 H2/H3 决策章节，如核心卖点、规格参数、安装与配送退货）")
    return record


def review_listing(store, payload):
    record = listing_record(store, payload)
    base_path = product_file(record["product_id"], "listing")
    with store.locked():
        path = base_path
        if store.file(base_path).exists() and store.read(base_path)["market"] != record["market"]:
            path = product_file(record["product_id"], "listing-" + record["market"])
        store.write(path, record)
    return record


def require_product_sample(store, product_id):
    product = product_record(store, product_id)
    key = product["product_id"]
    listing = store.read(store.evidence(product_file(key, "listing")))
    if listing_record(store, listing) != listing or listing["product_id"] != key:
        raise ValueError("商品文案或依据已变更，请重新核对四项文案")
    facts = store.read("store-facts.json")["fields"]
    markets = sorted(k.split(".")[1] for k, r in facts.items() if k.startswith("market.")
                     and k.endswith(".language") and r["status"] == "confirmed")
    translations, translation_reviews = {}, {}
    for market in markets:
        if market == listing["market"]:
            continue
        path = product_file(key, "listing-" + market)
        translated = store.read(store.evidence(path))
        if (translated["market"] != market or translated["product_id"] != key
                or listing_record(store, translated) != translated):
            raise ValueError("市场商品文案或证据已更改，请重新核对 " + market)
        translations[market] = translated["listing"]
        translation_reviews[market] = product_hash(translated)
    review = store.read(store.evidence(review_path(key)))
    bound_version(store, review)
    if review.get("catalog_hash") != product_hash(product) or review["product_id"] != key:
        raise ValueError("原商品目录已更新，请重新核对商品图")
    approved = review["approved_media"]
    if not 5 <= len(approved) <= 25 or not isinstance(product.get("category"), str) or not product["category"].strip() or not product.get("shot_briefs"):
        raise ValueError("每件商品需要品类镜头计划及 5–25 张合格图（多变体含各自变体主图 + 公共场景细节图），缺图时保留原件并补素材")
    hashes, variant_roles, distinct_roles, proofs = set(), set(), set(), {}
    for media in approved:
        row = next(i for i in review["images"] if i["file"] == media["file"] and
                   i.get("variant_id") == media["variant_id"] and i["status"] == "verified")
        source = next((s for s in product["sources"] if (s["file"], s["view"], s["variant_id"]) ==
                       (row["source"], row["view"], row.get("variant_id"))), None)
        if source is None and row.get("variant_id") is None:
            source = next(s for s in product["sources"] if (s["file"], s["view"]) == (row["source"], row["view"]))
        require_rights(store, source)
        role = row.get("shot_brief")
        role_key = (role, media.get("variant_id"))
        if (row.get("generator") != "ImageGen" or row["operation"] not in {"background", "composite"}
                or role not in product["shot_briefs"] or role_key in variant_roles or media["sha256"] in hashes):
            raise ValueError("每张成品需由 ImageGen 以该商品原图编辑，并在同一变体/公共图内完成计划内不同镜头")
        for path, expected in [(source["file"], source["sha256"]), (media["file"], media["sha256"]),
                               (row.get("generation_evidence"), row.get("generation_sha256")),
                               (row["comparison_evidence"], row.get("comparison_sha256"))]:
            if not path or fingerprint(store, path) != expected:
                raise ValueError("图片、生成记录或比对证据缺失或已更改")
            proofs[path] = expected
        if source.get("rights_evidence") and source.get("rights_sha256"):
            proofs[source["rights_evidence"]] = source["rights_sha256"]
        hashes.add(media["sha256"])
        variant_roles.add(role_key)
        distinct_roles.add(role)
    min_roles = min(4 if len(product.get("variant_ids", [])) > 1 else 5, len(product["shot_briefs"]))
    if len(distinct_roles) < min_roles:
        raise ValueError(f"每件商品需覆盖至少 {min_roles} 个互异镜头目的，避免同构图凑数")
    return dict(product_id=key, category=product["category"], listing=listing["listing"],
                base_market=listing["market"], translations=translations, translation_reviews=translation_reviews,
                listing_review=product_hash(listing), approved_media=approved, proof_hashes=proofs,
                media_review=product_hash(review))


def completion_record(store, payload):
    version = bound_version(store, payload)
    product = product_record(store, payload["product_id"])
    key = product["product_id"]
    sample = require_product_sample(store, key)
    after = payload["after"]
    if any(after.get(k) != sample["listing"][k] for k in LISTING_FIELDS):
        raise ValueError("后台回读与四项文案不一致")
    if after.get("translations", {}) != sample["translations"]:
        raise ValueError("市场翻译回读与已确认文案不一致")
    media = sample["approved_media"]
    if [m for m in after.get("media", []) if m in media] != media:
        raise ValueError("后台图库须按顺序包含全部已审成品")
    identifier = payload["action_id"]
    if not re.fullmatch(r"[0-9a-f]{20}", identifier):
        raise ValueError("请提供商品写入动作编号")
    action = store.read(store.evidence(f"actions/{identifier}.json"))
    if ((action["shop_domain"], action["target"], action["kind"], action["status"], action["facts_version"]) !=
            (store.shop, key, "product_content", "verified", version) or action["after_hash"] != product_hash(after)):
        raise ValueError("该商品仍缺少实际写入回读")
    proofs = {action["evidence"]: fingerprint(store, action["evidence"])}
    views = payload["variant_evidence"]
    if not product["variant_ids"] or set(views) != set(product["variant_ids"]):
        raise ValueError("请逐变体切换前台并检查媒体、价格、库存与购买状态")
    translated_views = payload.get("translation_evidence", {})
    if not isinstance(translated_views, dict) or set(translated_views) != set(sample["translations"]):
        raise ValueError("请逐市场打开实际译文并记录四项文案回读")
    for path in [*views.values(), *translated_views.values()]:
        proofs[path] = fingerprint(store, path)
    return dict(shop_domain=store.shop, facts_version=version, product_id=key, action_id=identifier,
                after=after, variant_evidence=views, translation_evidence=translated_views,
                sample_hash=product_hash(sample), proof_hashes=proofs)


def complete_product(store, payload):
    record = completion_record(store, payload)
    store.write(product_file(record["product_id"], "complete"), record)
    return record


def catalog_products(store):
    inventory = store.read(store.evidence("goods-plan.json"))
    bound_version(store, inventory)
    proof = inventory.get("inventory_evidence")
    if not inventory["products"] or not proof or fingerprint(store, proof) != inventory.get("inventory_sha256"):
        raise ValueError("需要 Shopify 全量商品清单、分页数量及后台证据")
    return inventory["products"]


def require_completion(store, key):
    record = store.read(store.evidence(product_file(key, "complete")))
    if record["product_id"] != key or completion_record(store, record) != record:
        raise ValueError(f"商品 {key} 的图文或证据已有变化，请重新验收")


def catalog_status(store):
    rows = []
    for product in catalog_products(store):
        key = product["product_id"]
        row = dict(product_id=key, sku=product["sku"], title=product["source_title"])
        try:
            require_product_sample(store, key)
        except (ValueError, OSError, KeyError, TypeError) as error:
            row.update(status="needs_review", next_action=f"补齐商品对标、原始规格、套图或文案审查。{error}")
        else:
            try:
                require_completion(store, key)
            except (ValueError, OSError, KeyError, TypeError) as error:
                row.update(status="ready_to_write", next_action=f"核对 Shopify 当前原生图文，按需写入并逐变体读回。{error}")
            else:
                row.update(status="done_verified", next_action=None)
        rows.append(row)
    return rows


def require_catalog_complete(store):
    keys = [product["product_id"] for product in catalog_products(store)]
    for key in keys:
        require_completion(store, key)
    return keys
