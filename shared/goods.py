import hashlib
from collections import Counter
from html import escape, unescape
import re
import struct
from urllib.parse import urlsplit
from xml.etree import ElementTree
from .storage import public_url

VIEWS = {"front": "main", "side": "angle", "back": "angle", "detail": "detail",
         "scale": "specification", "lifestyle": "use", "package": "package"}
SOURCE_KINDS = {"merchant_photo", "supplier_photo", "shopify_uploaded", "ai", "unknown", "restricted"}
CHECKS = {"shape", "color", "details", "quantity", "view", "crop"}
LIVE_EXTRA_CHECKS = {"no_foreign_text", "no_watermark"}
QUALITY_OPTIONAL_CHECKS = {
    "no_garbled_text", "target_market_localized", "consistent_studio_style",
    "no_third_party_brand", "no_logo_overlay",
}
OPERATIONS = {"original", "crop", "background", "composite"}
IPTC_FIELD = "{http://iptc.org/std/Iptc4xmpExt/2008-02-29/}DigitalSourceType"
AI_TYPES = {"trainedAlgorithmicMedia", "compositeSynthetic", "compositeWithTrainedAlgorithmicMedia"}
CJK_PATTERN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
TEMP_FILENAME = re.compile(r"(?:^|[-_])test(?:[-_.]|$)", re.I)
TITLE_NOISE = re.compile(r"(?:【|】|\||1688|跨境专供|包邮|爆款|新品首发|\bSKU\s*:)", re.I)
DIRTY_SKU = re.compile(r"(?:1688|taobao|tmall|test|demo|sku\s*:|[\u4e00-\u9fff])", re.I)
IMPERIAL_MARKETS = {"US"}
MARKET_DEFAULT_LANG = {
    "US": "en", "GB": "en", "UK": "en", "CA": "en", "AU": "en", "NZ": "en", "IE": "en",
    "FR": "fr", "BE": "fr", "DE": "de", "AT": "de", "CH": "de",
    "PL": "pl", "ES": "es", "IT": "it", "NL": "nl",
}
LOCALIZED_PRODUCT_TYPES = {
    "window-coverings": {"fr": "Stores et rideaux", "de": "Vorhänge & Rollos", "pl": "Zasłony i rolety", "es": "Estores y cortinas", "it": "Tende e oscuranti", "nl": "Gordijnen & rolgordijnen"},
    "home": {"fr": "Décoration intérieure", "de": "Wohnaccessoires", "pl": "Dekoracje domu", "es": "Decoración del hogar", "it": "Arredo casa", "nl": "Woonaccessoires"},
    "apparel": {"fr": "Vêtements", "de": "Bekleidung", "pl": "Odzież", "es": "Ropa", "it": "Abbigliamento", "nl": "Kleding"},
    "beauty": {"fr": "Soins de la peau", "de": "Hautpflege", "pl": "Pielęgnacja skóry", "es": "Cuidado de la piel", "it": "Cura della pelle", "nl": "Huidverzorging"},
    "electronics": {"fr": "Accessoires électroniques", "de": "Elektronikzubehör", "pl": "Akcesoria elektroniczne", "es": "Accesorios electrónicos", "it": "Accessori elettronici", "nl": "Elektronica-accessoires"},
    "kitchen": {"fr": "Cuisine et salle à manger", "de": "Küche & Essen", "pl": "Kuchnia i jadalnia", "es": "Cocina y comedor", "it": "Cucina e tavola", "nl": "Keuken & tafelen"},
    "pet": {"fr": "Accessoires pour animaux", "de": "Haustierbedarf", "pl": "Akcesoria dla zwierząt", "es": "Accesorios para mascotas", "it": "Accessori per animali", "nl": "Dierenbenodigdheden"},
    "outdoor": {"fr": "Équipement plein air", "de": "Outdoor-Ausrüstung", "pl": "Sprzęt outdoorowy", "es": "Equipamiento exterior", "it": "Attrezzatura outdoor", "nl": "Outdoor uitrusting"},
    "jewelry": {"fr": "Bijoux", "de": "Schmuck", "pl": "Biżuteria", "es": "Joyería", "it": "Gioielli", "nl": "Sieraden"},
    "accessories": {"fr": "Accessoires", "de": "Accessoires", "pl": "Akcesoria", "es": "Accesorios", "it": "Accessori", "nl": "Accessoires"},
    "baby": {"fr": "Essentiels bébé", "de": "Babyausstattung", "pl": "Artykuły dla niemowląt", "es": "Esenciales de bebé", "it": "Essenziali neonato", "nl": "Babybenodigdheden"},
    "fitness": {"fr": "Équipement fitness", "de": "Fitnessgeräte", "pl": "Sprzęt fitness", "es": "Equipamiento fitness", "it": "Attrezzatura fitness", "nl": "Fitnessapparatuur"},
}
LOCALIZED_DEFAULT_TAGS = {
    "fr": ["Nouveauté", "Essentiel", "Qualité"],
    "de": ["Neuheit", "Alltag", "Qualität"],
    "pl": ["Nowość", "Codzienność", "Jakość"],
    "es": ["Novedad", "Esencial", "Calidad"],
    "it": ["Novità", "Essenziale", "Qualità"],
    "nl": ["Nieuw", "Dagelijks", "Kwaliteit"],
}

# 基于跨境主流品类的同类商品打包重量与尺寸合理调研参考区间（单位：lb / in，公制市场自动换算 kg / cm）
CATEGORY_PRODUCT_DEFAULTS = {
    "window-coverings": {
        "code": "WND", "product_type": "Window Shades",
        "taxonomy": "Home & Garden > Decor > Window Treatments > Window Shades",
        "weight_lb": 1.35, "packed_in": (11.5, 9.0, 2.5),
        "default_tags": ["Window Shades", "Blackout", "Home Decor", "Easy Install"],
        "metafields": ["What's Included", "Light Control", "Installation", "Material", "Dimensions"],
    },
    "home": {
        "code": "HOM", "product_type": "Home Decor",
        "taxonomy": "Home & Garden > Decor",
        "weight_lb": 1.5, "packed_in": (12.0, 9.5, 3.0),
        "default_tags": ["Home Decor", "Living Essentials", "Everyday Home"],
        "metafields": ["What's Included", "Material", "Dimensions", "Care Instructions"],
    },
    "apparel": {
        "code": "APP", "product_type": "Apparel",
        "taxonomy": "Apparel & Accessories > Clothing",
        "weight_lb": 0.65, "packed_in": (11.0, 9.0, 1.5),
        "default_tags": ["Apparel", "Everyday Wear", "Wardrobe Essentials"],
        "metafields": ["Fabric", "Fit", "Dimensions", "Care Instructions"],
    },
    "beauty": {
        "code": "BTY", "product_type": "Skincare",
        "taxonomy": "Health & Beauty > Personal Care > Cosmetics > Skin Care",
        "weight_lb": 0.35, "packed_in": (5.5, 3.0, 2.5),
        "default_tags": ["Skincare", "Daily Routine", "Personal Care"],
        "metafields": ["Key Ingredients", "Skin Type", "Volume", "How to Use"],
    },
    "electronics": {
        "code": "ELC", "product_type": "Electronics Accessories",
        "taxonomy": "Electronics > Electronics Accessories",
        "weight_lb": 0.55, "packed_in": (6.5, 4.5, 2.0),
        "default_tags": ["Electronics", "Tech Accessories", "Everyday Carry"],
        "metafields": ["What's Included", "Power Output", "Compatibility", "Dimensions", "Weight"],
    },
    "kitchen": {
        "code": "KTC", "product_type": "Kitchen & Dining",
        "taxonomy": "Home & Garden > Kitchen & Dining",
        "weight_lb": 2.2, "packed_in": (13.0, 11.0, 4.0),
        "default_tags": ["Kitchen", "Cookware", "Dining Essentials"],
        "metafields": ["What's Included", "Material", "Dimensions", "Care Instructions"],
    },
    "pet": {
        "code": "PET", "product_type": "Pet Supplies",
        "taxonomy": "Animals & Pet Supplies > Pet Supplies",
        "weight_lb": 0.8, "packed_in": (9.5, 7.5, 2.5),
        "default_tags": ["Pet Supplies", "Daily Walk", "Pet Comfort"],
        "metafields": ["What's Included", "Material", "Dimensions", "Care Instructions"],
    },
    "outdoor": {
        "code": "OUT", "product_type": "Outdoor Gear",
        "taxonomy": "Sporting Goods > Outdoor Recreation",
        "weight_lb": 1.8, "packed_in": (12.5, 8.5, 4.0),
        "default_tags": ["Outdoor Gear", "Travel", "Durable"],
        "metafields": ["What's Included", "Material", "Dimensions", "Weather Resistance"],
    },
    "jewelry": {
        "code": "JWL", "product_type": "Jewelry",
        "taxonomy": "Apparel & Accessories > Jewelry",
        "weight_lb": 0.15, "packed_in": (4.0, 4.0, 1.5),
        "default_tags": ["Jewelry", "Everyday Fine", "Gift Ready"],
        "metafields": ["Material", "Finish", "Dimensions", "Care Instructions"],
    },
    "accessories": {
        "code": "ACC", "product_type": "Accessories",
        "taxonomy": "Apparel & Accessories > Clothing Accessories",
        "weight_lb": 0.45, "packed_in": (8.5, 6.5, 2.0),
        "default_tags": ["Accessories", "Everyday Carry"],
        "metafields": ["What's Included", "Material", "Dimensions", "Care Instructions"],
    },
    "baby": {
        "code": "BBY", "product_type": "Baby Essentials",
        "taxonomy": "Baby & Toddler > Baby Essentials",
        "weight_lb": 0.9, "packed_in": (10.0, 8.0, 2.5),
        "default_tags": ["Baby Essentials", "Nursery", "Gentle Care"],
        "metafields": ["What's Included", "Material", "Dimensions", "Care Instructions"],
    },
    "fitness": {
        "code": "FIT", "product_type": "Fitness Equipment",
        "taxonomy": "Sporting Goods > Exercise & Fitness",
        "weight_lb": 2.4, "packed_in": (13.5, 8.0, 4.5),
        "default_tags": ["Fitness", "Home Workout", "Training"],
        "metafields": ["What's Included", "Material", "Dimensions", "Weight"],
    },
}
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


def _alnum_code(text, length=3, fallback="PRD"):
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(text or "")).upper()
    return (cleaned[:length] or fallback).ljust(length, "X")[:length]


def find_forbidden_brands(text, forbidden_brands, allowed_brand=""):
    """Detect residual competitor or legacy store brand names in product copy."""
    if not text or not forbidden_brands:
        return []
    allowed_norm = str(allowed_brand or "").strip().casefold()
    hits = []
    for raw in forbidden_brands:
        term = str(raw or "").strip()
        if len(term) < 2 or term.casefold() == allowed_norm:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.I)
        if pattern.search(text):
            hits.append(term)
    return hits


def scrub_brand_names(text, brand_name, forbidden_brands):
    """Replace competitor or legacy store brand names with the active store brand."""
    result = str(text or "")
    target = str(brand_name or "").strip()
    if not result or not target or not forbidden_brands:
        return result
    target_norm = target.casefold()
    # Replace longest terms first to avoid partial overlap
    ordered = sorted({str(b or "").strip() for b in forbidden_brands if len(str(b or "").strip()) >= 2},
                     key=len, reverse=True)
    for term in ordered:
        if term.casefold() == target_norm:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.I)
        result = pattern.sub(target, result)
    return result


def recommend_product_attributes(category, title="", brand="", market="US", existing=None, sequence=1, variant_label=""):
    """Fill missing Shopify right-side Product organisation, SKU, Shipping weight/packed size, and metafield plan.

    Uses category-researched baseline weight & packed dimensions when merchant did not supply them,
    converting units automatically for US (lb/in) vs metric markets (kg/cm).
    """
    existing = dict(existing or {})
    cat_key = str(category or "home").strip().lower()
    profile = CATEGORY_PRODUCT_DEFAULTS.get(cat_key, CATEGORY_PRODUCT_DEFAULTS["home"])
    market_code = str(market or "US").strip().upper()
    imperial = market_code in IMPERIAL_MARKETS

    # Scale weight slightly when large panel dimensions appear in title (e.g. 50" x 78")
    weight_lb = profile["weight_lb"]
    length_in, width_in, height_in = profile["packed_in"]
    dim_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:\"|in|inch|cm)?\s*[x×]\s*(\d+(?:\.\d+)?)", str(title or ""), re.I)
    if dim_match and cat_key in {"window-coverings", "home"}:
        area = float(dim_match.group(1)) * float(dim_match.group(2))
        if area >= 3000:
            weight_lb = round(weight_lb * 1.25, 2)
            height_in = round(height_in + 0.5, 1)

    estimated_fields = []

    raw_weight = existing.get("weight")
    try:
        has_weight = raw_weight is not None and float(raw_weight) > 0
    except (TypeError, ValueError):
        has_weight = False
    if has_weight:
        weight = round(float(raw_weight), 2)
        weight_unit = str(existing.get("weight_unit") or ("lb" if imperial else "kg")).lower()
    else:
        weight = round(weight_lb, 2) if imperial else round(weight_lb * 0.4536, 2)
        weight_unit = "lb" if imperial else "kg"
        estimated_fields.append("weight")

    raw_dims = existing.get("packed_dimensions")
    has_dims = (
        isinstance(raw_dims, dict)
        and all(isinstance(raw_dims.get(k), (int, float)) and float(raw_dims.get(k)) > 0 for k in ("length", "width", "height"))
    )
    if has_dims:
        packed_dimensions = {
            "length": round(float(raw_dims["length"]), 1),
            "width": round(float(raw_dims["width"]), 1),
            "height": round(float(raw_dims["height"]), 1),
            "unit": str(raw_dims.get("unit") or ("in" if imperial else "cm")).lower(),
        }
    else:
        factor = 1.0 if imperial else 2.54
        packed_dimensions = {
            "length": round(length_in * factor, 1),
            "width": round(width_in * factor, 1),
            "height": round(height_in * factor, 1),
            "unit": "in" if imperial else "cm",
        }
        estimated_fields.append("packed_dimensions")

    raw_sku = str(existing.get("sku") or "").strip()
    if raw_sku and not DIRTY_SKU.search(raw_sku):
        sku = raw_sku
    else:
        brand_code = _alnum_code(brand, 3, "BRD")
        cat_code = profile["code"]
        seq_str = f"{max(1, int(sequence)):03d}"
        var_suffix = f"-{_alnum_code(variant_label, 3, 'STD')}" if str(variant_label or "").strip() else ""
        sku = f"{brand_code}-{cat_code}-{seq_str}{var_suffix}"
        estimated_fields.append("sku")

    vendor = str(brand or "").strip() or str(existing.get("vendor") or "").strip()
    lang_code = MARKET_DEFAULT_LANG.get(market_code, "en")
    localized_type = LOCALIZED_PRODUCT_TYPES.get(cat_key, {}).get(lang_code) or profile["product_type"]
    product_type = str(existing.get("product_type") or "").strip()
    if not product_type or CJK_PATTERN.search(product_type):
        product_type = localized_type
        estimated_fields.append("product_type")

    raw_tags = existing.get("tags") or []
    if isinstance(raw_tags, str):
        raw_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    clean_tags = [t for t in raw_tags if isinstance(t, str) and t.strip() and not CJK_PATTERN.search(t)]
    if not clean_tags:
        clean_tags = [localized_type, *LOCALIZED_DEFAULT_TAGS[lang_code]] if lang_code in LOCALIZED_DEFAULT_TAGS else list(profile["default_tags"])
        estimated_fields.append("tags")

    product_category = str(existing.get("product_category") or "").strip() or profile["taxonomy"]
    if not existing.get("product_category"):
        estimated_fields.append("product_category")

    return {
        "category": cat_key,
        "market": market_code,
        "vendor": vendor,
        "product_type": product_type,
        "product_category": product_category,
        "tags": clean_tags,
        "sku": sku,
        "requires_shipping": True,
        "weight": weight,
        "weight_unit": weight_unit,
        "packed_dimensions": packed_dimensions,
        "recommended_metafields": list(profile["metafields"]),
        "estimated_fields": estimated_fields,
        "estimation_note": (
            "已按同类产品合理区间自动补齐缺省属性（非零重量/打包尺寸/规范SKU/右侧归类），写入前请确认无明显偏离。"
            if estimated_fields else "商品已有完整非零重量、打包尺寸与规范 SKU。"
        ),
    }


def shot_briefs(product):
    briefs = product.get("shot_briefs", SHOT_GUIDES.get(product.get("category"), []))
    if not isinstance(briefs, list) or any(not isinstance(v, str) or not v.strip() for v in briefs):
        raise ValueError("镜头计划需要清晰的拍摄目的")
    if briefs and (not 5 <= len(briefs) <= 7 or len({v.strip().casefold() for v in briefs}) != len(briefs)):
        raise ValueError("每件商品规划 5–7 个互异的镜头目的")
    return briefs


def fingerprint(store, path):
    return hashlib.sha256(store.file(store.evidence(path)).read_bytes()).hexdigest()


SIZE_OPTIONS = {"size", "sizes", "shoe size", "尺寸", "尺码", "大小", "taille",
                "größe", "talla", "taglia", "maat", "rozmiar", "サイズ", "사이즈",
                "dimensions", "width", "height", "length", "inseam", "宽度", "高度", "长度"}


def visual_groups(variants, options, frontal_ids):
    if not isinstance(options, dict) or set(options) != set(variants):
        raise ValueError("变体选项须包含 Shopify 中的每个变体 ID")
    groups = {}
    axes = None
    for variant in variants:
        values = options[variant]
        if not isinstance(values, dict) or not values or any(
                not isinstance(name, str) or not name.strip()
                or not isinstance(value, str) or not value.strip() for name, value in values.items()):
            raise ValueError("变体选项须提供真实的选项名称和取值")
        normalized = {name.strip().casefold(): value.strip().casefold() for name, value in values.items()}
        if len(normalized) != len(values) or axes is not None and normalized.keys() != axes:
            raise ValueError("同一商品的全部变体须使用相同的选项名称")
        axes = normalized.keys()
        identity = tuple(sorted((name, value) for name, value in normalized.items() if name not in SIZE_OPTIONS))
        groups.setdefault(identity, []).append(variant)
    return [dict(representative=next((variant for variant in members if variant in frontal_ids), members[0]),
                 variant_ids=members) for members in groups.values()]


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
    variants = list(product.get("variant_ids", []))
    variant_set = set(variants)
    frontal_ids = {shot["variant_id"] for shot in shots if shot["kind"] == "main"}
    groups = visual_groups(variants, product["variant_options"], frontal_ids) if "variant_options" in product else None
    attrs = product.get("verified_attributes", {})
    missing_specs = [key for key in CORE_SPECS if not str(attrs.get(key, "")).strip()]
    visual_variant_count = max(1, len(groups) if groups is not None
                               else int(product.get("visual_variant_count") or len(variant_set) or 1))
    extra_visual_variants = max(0, visual_variant_count - 1)
    # Every product (0/1 variant, 1 color x N sizes, or M colors x N sizes) MUST have a complete
    # 5–7 shot primary gallery (1 hero main + 4–6 shared scene/detail/craft/usage shots with variant_id=null),
    # plus ONLY 1 matching studio hero main shot for each additional visual color/style (0 extra scene sets).
    primary_range = [5, 7]
    shared_range = [4, 6]
    target_range = [count + extra_visual_variants for count in primary_range]
    missing_variant_photos = sorted(
        {group["representative"] for group in groups if not frontal_ids.intersection(group["variant_ids"])
         and not (len(groups) == 1 and None in frontal_ids)}
        if groups is not None else variant_set - frontal_ids)
    image_budget = dict(
        variant_heroes_only=False,
        primary_set_range=primary_range,
        shared_gallery_range=shared_range,
        extra_visual_variant_main_shots=extra_visual_variants,
        recommended_total_range=target_range,
        variant_rule=(
            "全商品共享 1 套 4–6 张场景/细节/工艺/使用展示图（variant_id 设 null），"
            "同时每个视觉颜色或款式各制 1 张同影棚主图（同色同款多尺码直接共用主图，严禁为其余颜色重复制作场景/细节图）。"
            if extra_visual_variants > 0 else
            "单款或仅尺码变体商品必须制作完整 5–7 张套图（1 张影棚主图 + 4–6 张场景/细节/工艺/使用图，同款多尺码共用主图），严禁只做 1 张主图。"
        ),
    )
    if groups:
        front_shots = {}
        shared_shots = []
        for shot in shots:
            if shot["kind"] == "main":
                front_shots.setdefault(shot["variant_id"], shot)
            else:
                shared_shots.append(shot)
        group_heroes = [front_shots[group["representative"]] for group in groups if group["representative"] in front_shots]
        if not group_heroes and len(groups) == 1 and None in front_shots:
            group_heroes = [front_shots[None]]
        shots = group_heroes + shared_shots[:6]
    else:
        shots = shots[:7]
    request = ""
    if missing_variant_photos or len(shots) < 5 or missing_specs:
        request = "待核验的必填规格、缺失的颜色原图或背面等实拍角度随样板 C 集中确认，严禁因此暂停追问员工；继续处理已齐备的商品。"
    return dict(sku=product["sku"], shots=shots, target_range=target_range,
                image_budget=image_budget, visual_groups=groups,
                missing_variant_photos=missing_variant_photos,
                missing_specs=missing_specs,
                source_attributes=attrs,
                spec_fill_policy="从商品后台、可辨识的原图或供应商资料提取真实规格。缺失规格保持待核验，分类和内部 SKU 可按规则补齐，严禁逐款追问员工琐碎参数。",
                request_if_needed=request,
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
    if data.startswith(b"\xff\xd8") and b"\xff\xd9" in data[2:]:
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
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return (width, height), []
        if chunk == b"VP8 " and len(data) >= 30:
            width, height = struct.unpack("<HH", data[26:30])
            return (width & 0x3FFF, height & 0x3FFF), []
        if chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
            bits = int.from_bytes(data[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return (width, height), []
    raise ValueError("图片应为有效的 JPEG、PNG 或 WebP；保留其他格式的原件，制作同图核对副本")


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
    run = store.read("run-state.json")
    live = run["mode"] == "live"
    seen = set()
    for product in payload["products"]:
        result = plan(product)
        result.update(category=product.get("category", ""), shot_briefs=shot_briefs(product),
                      source_title=product["title"])
        product_id = str(product.get("product_id") or product["sku"])
        variants = product.get("variant_ids", [])
        if live and (not product.get("product_id") or not variants):
            raise ValueError("真实商品需要 Shopify 商品 ID 及实际变体 ID，包括默认变体")
        if live and run.get("shop_use") == "new_store" and len(variants) > 1 and "variant_options" not in product:
            raise ValueError("请从 Shopify 读取完整的变体选项名称和值，再计算原创图配额")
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
                      source_vendor=str(product.get("source_vendor") or "").strip(),
                      forbidden_brands=[str(b).strip() for b in product.get("forbidden_brands", []) if str(b).strip()],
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
        groups = product.get("visual_groups") or []
        if not sources and len(groups) == 1 and groups[0]["representative"] == variant:
            sources = [entry for entry in product["sources"] if entry["file"] == item["source"] and entry["variant_id"] is None]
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
    allowed = {
        "title", "description_html", "media", "replace_media", "seo_title", "seo_description",
        "alt_text", "translations",
        # 图一右侧 Product organisation、Inventory(SKU)、Shipping(重量/打包尺寸) 与 Metafields 结构化补全字段
        "vendor", "product_type", "collections", "tags", "product_category",
        "sku", "weight", "weight_unit", "packed_dimensions", "requires_shipping",
        "metafields", "category_metafields",
    }
    if proposal.keys() - allowed:
        raise ValueError("商品方案只能改变展示及结构化合规属性字段")
    facts = store.read("store-facts.json")["fields"]
    brand_name = str(facts.get("brand.display_name", {}).get("value") or "").strip()
    if "vendor" in proposal:
        proposed_vendor = str(proposal["vendor"] or "").strip()
        if not proposed_vendor:
            raise ValueError("商品 Vendor 不能为空，请统一填写当前店铺品牌名")
        if brand_name and proposed_vendor.casefold() != brand_name.casefold():
            raise ValueError(f"商品 Vendor（{proposed_vendor}）必须与当前店铺品牌名（{brand_name}）一致，严禁保留供应商或旧店铺品牌名")
    if "weight" in proposal:
        try:
            weight_val = float(proposal["weight"])
        except (TypeError, ValueError) as exc:
            raise ValueError("商品重量必须为大于 0 的数字") from exc
        if weight_val <= 0:
            raise ValueError("商品重量不可为 0，须来自核验过的数据")
    if "weight_unit" in proposal and str(proposal["weight_unit"]).lower() not in {"lb", "oz", "kg", "g"}:
        raise ValueError("商品重量单位无效，仅支持 lb/oz/kg/g")
    if "packed_dimensions" in proposal:
        dims = proposal["packed_dimensions"]
        if (not isinstance(dims, dict)
                or any(not isinstance(dims.get(k), (int, float)) or float(dims.get(k)) <= 0 for k in ("length", "width", "height"))
                or str(dims.get("unit", "")).lower() not in {"in", "cm"}):
            raise ValueError("打包尺寸需提供大于 0 的 length/width/height 及有效单位（in 或 cm）")
    if "sku" in proposal:
        sku_val = str(proposal["sku"] or "").strip()
        if not sku_val or DIRTY_SKU.search(sku_val):
            raise ValueError(f"商品 SKU 无效或含供应商/中文杂讯：{sku_val}")
    lang_values = [
        str(rec.get("value") or "").lower()
        for k, rec in facts.items()
        if (k == "shop.language" or (k.startswith("market.") and k.endswith(".language"))) and isinstance(rec, dict)
    ]
    is_zh_only = bool(lang_values) and all(lv.startswith("zh") for lv in lang_values)
    if not is_zh_only:
        if "tags" in proposal and isinstance(proposal["tags"], list):
            if any(CJK_PATTERN.search(str(t)) for t in proposal["tags"]):
                raise ValueError("外贸站商品 Tags 不可残留中文")
        if "product_type" in proposal and CJK_PATTERN.search(str(proposal["product_type"] or "")):
            raise ValueError("外贸站商品 Type 不可残留中文")
    if store.read("run-state.json")["mode"] == "live":
        sample = require_product_sample(store, target)
        if {"weight", "weight_unit", "packed_dimensions"} & proposal.keys():
            attrs = product_record(store, target)["source_attributes"]
            for field in {"weight", "weight_unit", "packed_dimensions"} & proposal.keys():
                if proposal[field] != attrs.get(field):
                    raise ValueError("发货重量、单位和打包尺寸须与已核验的商品资料相符")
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


def listing_record(store, payload, *, product=None):
    from . import qa
    bound_version(store, payload)
    version = payload.get("facts_version")
    if product is None:
        product = product_record(store, payload["product_id"])
    elif product["product_id"] != str(payload["product_id"]):
        raise ValueError("文案与当前 Shopify 商品不一致")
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
    brand_name = str(facts.get("brand.display_name", {}).get("value") or "").strip()
    forbidden_brands = list(product.get("forbidden_brands") or []) + list(payload.get("forbidden_brands") or [])
    source_vendor = str(product.get("source_vendor") or "").strip()
    if source_vendor and brand_name and source_vendor.casefold() != brand_name.casefold():
        forbidden_brands.append(source_vendor)
    for key, text in listing.items():
        visible = unescape(re.sub(r"<[^>]+>", " ", text))
        if qa.PLACEHOLDERS.search(visible):
            raise ValueError(f"{key} 含模板占位文字，请替换为真实本地化文案")
        if non_zh and CJK_PATTERN.search(visible):
            raise ValueError(f"{key} 为非中文市场文案，禁止残留中文字符")
        leaked = find_forbidden_brands(visible, forbidden_brands, allowed_brand=brand_name)
        if leaked:
            raise ValueError(
                f"{key} 残留其他店铺或竞品品牌名（{', '.join(leaked)}），"
                f"请用当前店铺品牌名（{brand_name or '本店品牌'}）或中性工艺表述彻底替换"
            )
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
    if payload.get("forbidden_brands"):
        record["forbidden_brands"] = list(payload["forbidden_brands"])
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


def require_product_sample(store, product_id, *, product=None):
    product = product if product is not None else product_record(store, product_id)
    key = product["product_id"]
    listing = store.read(store.evidence(product_file(key, "listing")))
    if listing_record(store, listing, product=product) != listing or listing["product_id"] != key:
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
                or listing_record(store, translated, product=product) != translated):
            raise ValueError("市场商品文案或证据已更改，请重新核对 " + market)
        translations[market] = translated["listing"]
        translation_reviews[market] = product_hash(translated)
    review = store.read(store.evidence(review_path(key)))
    bound_version(store, review)
    if review.get("catalog_hash") != product_hash(product) or review["product_id"] != key:
        raise ValueError("原商品目录已更新，请重新核对商品图")
    approved = review["approved_media"]
    groups = product.get("visual_groups")
    min_shots = (len(groups) + 4) if groups else 5
    max_shots = (len(groups) + 6) if groups else 40
    if (not min_shots <= len(approved) <= max_shots
            or not isinstance(product.get("category"), str) or not product["category"].strip()
            or not product.get("shot_briefs")):
        raise ValueError("每件商品需要品类镜头计划和完整套图（主款/单款 5–7 张，含 4–6 张共享场景/细节图；其他视觉颜色/款式各 1 张主图），严禁漏做细节/场景图，缺图先保留原件")
    hashes, variant_roles, distinct_roles, proofs = set(), set(), set(), {}
    frontal_heroes = 0
    for media in approved:
        row = next(i for i in review["images"] if i["file"] == media["file"] and
                   i.get("variant_id") == media["variant_id"] and i["status"] == "verified")
        source = next((s for s in product["sources"] if (s["file"], s["view"], s["variant_id"]) ==
                       (row["source"], row["view"], row.get("variant_id"))), None)
        if source is None and row.get("variant_id") is None:
            source = next(s for s in product["sources"] if (s["file"], s["view"]) == (row["source"], row["view"]))
        if source is None and groups and len(groups) == 1 and row.get("variant_id") == groups[0]["representative"]:
            source = next((s for s in product["sources"] if (s["file"], s["view"], s["variant_id"]) ==
                           (row["source"], row["view"], None)), None)
        if source is None:
            raise ValueError("商品成图缺少该视觉变体的原图证据")
        require_rights(store, source)
        role = row.get("shot_brief")
        frontal_heroes += int(media.get("variant_id") is not None and VIEWS.get(row["view"]) == "main")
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
    if groups:
        representatives = Counter(group["representative"] for group in groups)
        hero_media = [media for media in approved if media.get("variant_id") is not None]
        shared_count = len(approved) - len(hero_media)
        if (Counter(media["variant_id"] for media in hero_media) != representatives
                or frontal_heroes != len(hero_media)
                or not 4 <= shared_count <= 6):
            raise ValueError("每组颜色或视觉款式需 1 张代表主图，并配齐 4–6 张全商品共享场景/细节图（variant_id 设 null），严禁漏做细节图或为多颜色重复做整套场景图")
    elif len(product.get("variant_ids", [])) > 1:
        variant_counts = Counter(m["variant_id"] for m in approved if m.get("variant_id") is not None)
        multi_shot_variants = [vid for vid, cnt in variant_counts.items() if cnt > 1]
        if len(multi_shot_variants) > 1:
            raise ValueError(
                "多变体商品严禁为每个颜色/款式分别制作多张场景/细节图："
                "仅主款保留完整 5–7 张套图（共享场景/细节图请将 variant_id 设为 null），"
                "其余每个视觉颜色/款式变体只需生成 1 张同影棚主图即可（超标变体："
                + ", ".join(multi_shot_variants) + "）"
            )
    return dict(product_id=key, category=product["category"], listing=listing["listing"],
                base_market=listing["market"], translations=translations, translation_reviews=translation_reviews,
                listing_review=product_hash(listing), approved_media=approved, proof_hashes=proofs,
                media_review=product_hash(review))


def completion_record(store, payload):
    return _completion_record(store, payload)


def _completion_record(store, payload, sample=None, product=None):
    from .state import current
    bound_version(store, payload)
    fact_data = store.read("store-facts.json")
    record_version = payload.get("facts_version")
    product = product if product is not None else product_record(store, payload["product_id"])
    key = product["product_id"]
    sample = sample if sample is not None else require_product_sample(store, key, product=product)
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
    action_version_ok = (
        current(fact_data, "sample", record_version)
        and current(fact_data, "sample", action.get("facts_version"))
    )
    if ((action["shop_domain"], action["target"], action["kind"], action["status"]) !=
            (store.shop, key, "product_content", "verified")
            or not action_version_ok
            or action["after_hash"] != product_hash(after)):
        raise ValueError("该商品仍缺少实际写入回读")
    proofs = {action["evidence"]: fingerprint(store, action["evidence"])}
    views = payload["variant_evidence"]
    if not product["variant_ids"] or set(views) != set(product["variant_ids"]):
        raise ValueError("请逐变体切换前台并检查媒体、价格、库存与购买状态")
    if product.get("visual_groups"):
        verified_by_report = {}
        for path in set(views.values()):
            report = store.read(store.evidence(path))
            if (not report.get("coverage_verified") or not report.get("all_images_ok")
                    or not report.get("variant_images_consistent") or not report.get("all_prices_visible")
                    or not report.get("availability_consistent") or report.get("any_cjk_options")):
                raise ValueError("请先修复前台变体报告中的图、价格、可购买状态、翻译或覆盖缺口")
            verified_by_report[path] = {row["variant_id"]: row for row in report["variants"] if row.get("rendered")}
        if any(variant not in verified_by_report[path] for variant, path in views.items()):
            raise ValueError("变体证据报告没有包含对应的 Shopify 变体")
        if len(product.get("variant_ids", [])) > 1:
            group_images = []
            for group in product["visual_groups"]:
                images = {urlsplit(verified_by_report[views[variant]][variant].get("image_src") or "").path
                          for variant in group["variant_ids"]}
                if len(images) != 1 or "" in images:
                    raise ValueError("同颜色同款式的各尺码须共同显示该组主图")
                group_images.append(images.pop())
            if len(set(group_images)) != len(group_images):
                raise ValueError("不同颜色或视觉款式须呈现各自的主图")
    translated_views = payload.get("translation_evidence", {})
    if not isinstance(translated_views, dict) or set(translated_views) != set(sample["translations"]):
        raise ValueError("请逐市场打开实际译文并记录四项文案回读")
    for path in set(views.values()) | set(translated_views.values()):
        proofs[path] = fingerprint(store, path)
    return dict(shop_domain=store.shop, facts_version=record_version, product_id=key, action_id=identifier,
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


def require_completion(store, key, *, sample=None, product=None):
    record = store.read(store.evidence(product_file(key, "complete")))
    if record["product_id"] != key or _completion_record(store, record, sample, product) != record:
        raise ValueError(f"商品 {key} 的图文或证据已有变化，请重新验收")


def catalog_status(store):
    rows = []
    for product in catalog_products(store):
        key = product["product_id"]
        row = dict(product_id=key, sku=product["sku"], title=product["source_title"])
        try:
            sample = require_product_sample(store, key, product=product)
        except (ValueError, OSError, KeyError, TypeError) as error:
            row.update(status="needs_review", next_action=f"补齐商品对标、原始规格、套图或文案审查。{error}")
        else:
            try:
                require_completion(store, key, sample=sample, product=product)
            except (ValueError, OSError, KeyError, TypeError) as error:
                row.update(status="ready_to_write", next_action=f"核对 Shopify 当前原生图文，按需写入并逐变体读回。{error}")
            else:
                row.update(status="done_verified", next_action=None)
        rows.append(row)
    return rows


def require_catalog_complete(store):
    products = catalog_products(store)
    for product in products:
        require_completion(store, product["product_id"], product=product)
    return [product["product_id"] for product in products]


def media_plan(store):
    """Compute the exact anti-bloat image generation budget for every registered product."""
    inventory = store.read(store.evidence("goods-plan.json"))
    bound_version(store, inventory)
    rows = []
    min_total = 0
    max_total = 0
    for product in inventory.get("products", []):
        variants = list(product.get("variant_ids", []))
        groups = product.get("visual_groups")
        budget = product.get("image_budget", {})
        visual_variants = (budget["extra_visual_variant_main_shots"] + 1
                           if "extra_visual_variant_main_shots" in budget else max(1, len(variants)))
        extra_variants = max(0, visual_variants - 1)
        primary_range = budget.get("primary_set_range", [5, 7])
        shared_range = budget.get("shared_gallery_range", [4, 6])
        prod_min, prod_max = budget.get("recommended_total_range", [5 + extra_variants, 7 + extra_variants])
        min_total += prod_min
        max_total += prod_max
        rows.append(dict(
            product_id=product["product_id"],
            sku=product["sku"],
            title=product.get("source_title", ""),
            category=product.get("category", ""),
            total_shopify_variants=len(variants),
            distinct_visual_variants=visual_variants,
            visual_groups=groups,
            primary_full_set=primary_range,
            shared_gallery_shots=shared_range,
            extra_variant_main_shots=extra_variants,
            extra_variant_scene_shots=0,
            recommended_image_range=[prod_min, prod_max],
            rule=budget.get("variant_rule", "沿用此商品已登记的图片配额，同款同色尺码共用主图。"),
        ))
    return dict(
        shop_domain=store.shop,
        facts_version=inventory["facts_version"],
        product_count=len(rows),
        store_recommended_image_range=[min_total, max_total],
        batch_policy="确认样板 C 后，静默批量生成剩余商品并直接通过无头后台上传，严禁每完成 1 款就停下来等「继续」，也严禁在聊天中刷屏贴几十张大图；全部完成后调用 media-gallery 生成本地总览页并直接进入第 4 步。",
        products=rows,
    )


def render_media_gallery(store):
    """Render a zero-dependency local HTML visual overview of all reviewed products to avoid chat image flooding."""
    inventory = store.read(store.evidence("goods-plan.json"))
    bound_version(store, inventory)
    cards = []
    total_approved = 0
    for product in inventory.get("products", []):
        pid = product["product_id"]
        review_file = review_path(pid)
        listing_file = product_file(pid, "listing")
        review = store.read(review_file) if store.file(review_file).is_file() else {}
        listing = store.read(listing_file) if store.file(listing_file).is_file() else {}
        approved = review.get("approved_media", [])
        total_approved += len(approved)
        display_title = (listing.get("listing") or {}).get("title") or product.get("source_title") or pid
        seo_title = (listing.get("listing") or {}).get("seo_title") or ""
        variant_mains = [m for m in approved if m.get("variant_id") is not None]
        shared_shots = [m for m in approved if m.get("variant_id") is None]
        thumbs = []
        for idx, item in enumerate(approved, 1):
            rel = "../" + str(item.get("file", "")).lstrip("/")
            badge = f"变体主图 · {item['variant_id']}" if item.get("variant_id") is not None else f"共享图 #{idx}"
            thumbs.append(
                f'<figure class="thumb"><img src="{escape(rel)}" alt="{escape(item.get("alt", ""))}" loading="lazy">'
                f'<figcaption><span class="badge">{escape(badge)}</span><span>{escape(item.get("file", "").rsplit("/", 1)[-1])}</span></figcaption></figure>'
            )
        cards.append(
            f'<section class="card"><header><div><h2>{escape(display_title)}</h2>'
            f'<p class="meta">ID: {escape(pid)} · SKU: {escape(product.get("sku", ""))} · 变体主图 {len(variant_mains)} 张 · 共享场景/细节图 {len(shared_shots)} 张 · 合计 {len(approved)} 张</p>'
            + (f'<p class="seo">SEO Title: {escape(seo_title)}</p>' if seo_title else '')
            + f'</div></header><div class="grid">{"".join(thumbs) or "<p class=empty>尚未完成媒体审核</p>"}</div></section>'
        )
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(store.shop)} 商品原创套图总览</title>
<style>
body{{margin:0;background:#f7f7f5;color:#1a1a1a;font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;padding:24px}}
.wrap{{max-width:1360px;margin:0 auto}}
.top{{background:#fff;border:1px solid #e6e4de;border-radius:14px;padding:20px 24px;margin-bottom:20px}}
.top h1{{margin:0 0 6px;font-size:22px}}
.card{{background:#fff;border:1px solid #e6e4de;border-radius:14px;padding:18px 20px;margin-bottom:18px}}
.card h2{{margin:0 0 4px;font-size:17px}}
.meta,.seo{{margin:2px 0;color:#555;font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px;margin-top:14px}}
.thumb{{margin:0;border:1px solid #eceae4;border-radius:10px;overflow:hidden;background:#faf9f7}}
.thumb img{{width:100%;aspect-ratio:1/1;object-fit:cover;display:block}}
.thumb figcaption{{padding:8px 10px;font-size:12px;display:flex;flex-direction:column;gap:4px;word-break:break-all}}
.badge{{display:inline-block;background:#1f2937;color:#fff;border-radius:999px;padding:2px 8px;font-size:11px;width:fit-content}}
.empty{{color:#888}}
</style></head><body><div class="wrap">
<div class="top"><h1>{escape(store.shop)} — 商品原创套图审核总览</h1>
<p class="meta">共 {len(cards)} 款商品 · 已审成品图 {total_approved} 张 · 同颜色同款式共用主图</p></div>
{''.join(cards)}
</div></body></html>"""
    rel_out = "goods/media-gallery.html"
    store.text(rel_out, html)
    return dict(
        shop_domain=store.shop,
        gallery_path=str(store.file(rel_out)),
        relative_path=rel_out,
        product_count=len(cards),
        approved_images=total_approved,
    )
