import html
import json
import re
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize
from . import facts, state
from .storage import public_url, dump

ROOT = Path(__file__).resolve().parents[1] / "templates/dawn"
REGIONS = {
    "hero", "value_bar", "category_grid", "collection", "feature_grid",
    "compare", "story", "lookbook", "guide", "faq_guide", "newsletter", "product",
}
LAYOUTS = {"split", "stack", "grid", "image-first", "full"}
SHOP_PATH = re.compile(r"/(?:pages|policies|products|collections|blogs)/[a-z0-9][a-z0-9/-]*\Z")
SHOP_IMAGE = re.compile(r"shopify://shop_images/[\w. ()-]+\Z")
HANDLE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
DETAIL_KEY = re.compile(r"[a-z0-9_-]{2,64}\Z")
GALLERIES = {"stacked", "columns", "thumbnail", "thumbnail_slider"}
VALUE_ICONS = {"none", "shipping", "returns", "quality", "support"}
FEATURE_ICONS = {"sparkle", "shield", "layers", "zap", "leaf", "ruler", "clock", "none"}
PATCH_ASSETS = (
    "sections/sf-story.liquid", "assets/sf-story.css",
    "sections/sf-hero.liquid", "sections/sf-value-bar.liquid",
    "sections/sf-category-grid.liquid", "sections/sf-feature-grid.liquid",
    "sections/sf-compare-grid.liquid", "sections/sf-lookbook.liquid",
    "sections/sf-faq-guide.liquid", "sections/sf-newsletter.liquid",
    "sections/sf-collection-hero.liquid", "sections/sf-product-tabs.liquid",
    "assets/sf-sections.css",
    "sections/sf-product-details.liquid", "snippets/sf-product-support.liquid",
)

# 5 Flagship Brand Design Archetypes — genuine structural & typographic differentiation
# so even multiple stores in the EXACT same category look like independent DTC brands.
DESIGN_ARCHETYPES = {
    "flagship_immersive": {
        "label_zh": "旗舰大片沉浸型",
        "description": "1400px 宽屏 + 全幅沉浸摄影 Hero + 左对齐页眉 + 柔圆角立体卡片 + 深色页脚（对标 Brooklinen / Yeti / Fellow）",
        "page_width": 1400,
        "header_layout": "middle-left",
        "hero_layout": "full",
        "button_shape": "soft",
        "card_style": "elevated",
        "eyebrow_style": "pill",
        "footer_tone": "dark",
        "shopify_header_font": "dm_serif_display_n4",
        "shopify_body_font": "dm_sans_n4",
    },
    "architectural_editorial": {
        "label_zh": "建筑杂志分栏型",
        "description": "1400px 宽屏 + 居中 Logo 页眉 + 100% 通栏 50/50 建筑分栏 Hero + 锐利直角线条卡片 + 细线眉标（对标 Parachute / Barn & Willow）",
        "page_width": 1400,
        "header_layout": "top-center",
        "hero_layout": "split",
        "button_shape": "square",
        "card_style": "bordered",
        "eyebrow_style": "rule",
        "footer_tone": "dark",
        "shopify_header_font": "libre_baskerville_n4",
        "shopify_body_font": "inter_n4",
    },
    "quiet_luxury": {
        "label_zh": "静奢画廊留白型",
        "description": "1300px 大留白画册 + 居中 Logo 页眉 + 无边框纯白画廊卡 + 极细衬线 + 纯白极简页脚（对标 COS / Mejuri / Aesop）",
        "page_width": 1300,
        "header_layout": "top-center",
        "hero_layout": "full",
        "button_shape": "square",
        "card_style": "gallery",
        "eyebrow_style": "plain",
        "footer_tone": "light",
        "shopify_header_font": "cormorant_garamond_n5",
        "shopify_body_font": "plus_jakarta_sans_n4",
    },
    "precision_studio": {
        "label_zh": "精密工程科技型",
        "description": "1400px 宽屏 + 紧凑左对齐页眉 + 几何无衬线 + 胶囊按钮 + 银灰网格线卡片 + 深黑页脚（对标 Apple / Peak Design / Keychron）",
        "page_width": 1400,
        "header_layout": "middle-left",
        "hero_layout": "split",
        "button_shape": "pill",
        "card_style": "gridline",
        "eyebrow_style": "rule",
        "footer_tone": "dark",
        "shopify_header_font": "space_grotesk_n5",
        "shopify_body_font": "inter_n4",
    },
    "warm_craft": {
        "label_zh": "现代温暖生活型",
        "description": "1400px 宽屏 + 居中导航页眉 + 温暖人文衬线/无衬线 + 大圆角友好卡片 + 暖浅石页脚（对标 Our Place / Wild One / Glossier）",
        "page_width": 1400,
        "header_layout": "middle-center",
        "hero_layout": "full",
        "button_shape": "pill",
        "card_style": "soft",
        "eyebrow_style": "pill",
        "footer_tone": "tinted",
        "shopify_header_font": "lora_n5",
        "shopify_body_font": "outfit_n4",
    },
}

ALLOWED_HEADER_LAYOUTS = ("middle-left", "top-left", "top-center", "middle-center")
ALLOWED_CARD_STYLES = ("elevated", "bordered", "gallery", "gridline", "soft")
ALLOWED_EYEBROW_STYLES = ("pill", "rule", "plain")
SHOPIFY_FONT_HANDLE_RE = re.compile(r"^[a-z0-9_]+_[ni][1-9]$")

HOMEPAGE_FLOW_PRESETS = {
    "flagship_story": ["hero", "value_bar", "category_grid", "collection", "feature_grid", "story(dark)", "lookbook", "faq_guide", "newsletter"],
    "catalog_discovery": ["hero", "category_grid", "collection", "compare", "value_bar", "story(dark)", "faq_guide", "newsletter"],
    "single_hero_deep_dive": ["hero", "feature_grid", "collection", "compare", "story(dark)", "lookbook", "faq_guide", "newsletter"],
    "editorial_lookbook": ["hero", "lookbook", "collection", "story(dark)", "feature_grid", "value_bar", "faq_guide", "newsletter"],
}

# 8-category adaptive creative, layout, photography & PDP specification profiles
# Core visual principle: crisp white/porcelain reading canvas (#FFFFFF / #FCFCFA / #FAFAFA)
# + low-saturation architectural neutral secondary surface (#F5F5F3 / #F4F5F7) + deep brand dark band
# + 1 disciplined accent. Brand warmth comes from photography & typography, NEVER solid pink/colored walls.
CATEGORY_PROFILES = {
    "home": {
        "label": "家居软装 / 窗帘家纺",
        "benchmarks": ["Brooklinen", "Parachute", "Barn & Willow", "Cozy Earth"],
        "aesthetic_direction": "洁净建筑杂志风：纯白/极浅瓷白主画布（#FFFFFF / #FCFCFA）+ 建筑暖浅灰次底（#F5F4F0）+ 深松绿/深可可对比区 + 哑光铜/深橄榄强调色（严禁粉色/高饱和米黄铺满页面）",
        "recommended_fonts": {"heading_font": "editorial-serif", "body_font": "modern-grotesk"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "feature_grid", "compare", "story(dark)", "lookbook", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Measuring, Fit & Care", "focus": "尺寸测量、安装方式与面料洗护"},
        "spec_metafields": [("dimensions", "Dimensions"), ("material", "Material"), ("mounting", "Installation"), ("light_control", "Light Control"), ("whats_in_box", "What's Included"), ("care", "Care")],
        "shot_category": "home",
    },
    "apparel": {
        "label": "服装 / 鞋靴 / 箱包",
        "benchmarks": ["Everlane", "COS", "Reformation", "Vuori"],
        "aesthetic_direction": "高留白画廊极简风：纯白主画布（#FFFFFF）+ 淡石浅灰次底（#F5F5F4）+ 深炭黑对比区 + 克制深灰/墨绿强调色",
        "recommended_fonts": {"heading_font": "luxury-didot", "body_font": "modern-grotesk"},
        "image_ratio": "portrait",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "lookbook", "story(dark)", "feature_grid", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Size, Fit & Care", "focus": "尺码对照、版型松紧、模特身高参考与洗涤说明"},
        "spec_metafields": [("fabric", "Fabric & Composition"), ("fit", "Fit & Sizing"), ("dimensions", "Measurements"), ("care", "Garment Care")],
        "shot_category": "apparel",
    },
    "electronics": {
        "label": "3C 数码 / 智能硬件 / 桌面外设",
        "benchmarks": ["Apple", "Peak Design", "Anker", "Keychron"],
        "aesthetic_direction": "精密工程极简风：纯白主画布（#FFFFFF）+ 浅冷银灰次底（#F3F4F6）+ 深曜石黑对比区 + 钴蓝/深石板蓝功能强调色",
        "recommended_fonts": {"heading_font": "geometric-sans", "body_font": "modern-grotesk"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "collection", "feature_grid", "compare", "story(dark)", "category_grid", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Compatibility & Setup", "focus": "兼容设备清单、充电/连接说明与包装配件"},
        "spec_metafields": [("power", "Power & Output"), ("compatibility", "Compatibility"), ("dimensions", "Dimensions"), ("weight", "Weight"), ("material", "Build Material"), ("whats_in_box", "In the Box")],
        "shot_category": "electronics",
    },
    "beauty": {
        "label": "美妆 / 护肤 / 个人护理",
        "benchmarks": ["Aesop", "Glossier", "Summer Fridays", "Rhode"],
        "aesthetic_direction": "通透临床极简美学：纯白/雪瓷白主画布（#FFFFFF / #FCFCFB）+ 极淡雾灰石次底（#F5F4F2）+ 深琥珀/深橄榄对比区 + 克制深棕/植物绿强调色（严禁廉价粉底铺满全页）",
        "recommended_fonts": {"heading_font": "editorial-serif", "body_font": "warm-humanist"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "collection", "feature_grid", "story(dark)", "lookbook", "compare", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Ingredients & How to Use", "focus": "核心成分说明、适用肤质与早晚使用步骤"},
        "spec_metafields": [("key_ingredients", "Key Ingredients"), ("skin_type", "Suitable For"), ("capacity", "Net Volume"), ("usage", "How to Use"), ("finish", "Texture & Finish")],
        "shot_category": "beauty",
    },
    "kitchen": {
        "label": "厨具 / 餐具 / 咖啡茶具",
        "benchmarks": ["Material Kitchen", "Fellow", "Our Place", "Caraway"],
        "aesthetic_direction": "现代质感生活厨房风：纯白/极浅暖白主画布（#FFFFFF / #FCFBFA）+ 浅燕麦石次底（#F5F4F1）+ 深铸铁黑/深松绿对比区 + 暖铜/深铁锈强调色",
        "recommended_fonts": {"heading_font": "editorial-serif", "body_font": "modern-grotesk"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "feature_grid", "story(dark)", "lookbook", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Use, Heat & Care", "focus": "适用炉灶/洗碗机说明、开锅与日常保养"},
        "spec_metafields": [("material", "Material"), ("capacity", "Capacity"), ("dimensions", "Dimensions"), ("weight", "Weight"), ("whats_in_box", "What's Included"), ("care", "Care & Cleaning")],
        "shot_category": "kitchen",
    },
    "pet": {
        "label": "宠物用品 / 出行与护理",
        "benchmarks": ["Wild One", "Fable Pets", "Tuft + Paw"],
        "aesthetic_direction": "清爽友好现代设计风：纯白主画布（#FFFFFF）+ 极浅暖灰石次底（#F5F5F2）+ 深森绿/深海蓝对比区 + 沉稳森林绿/海军蓝强调色",
        "recommended_fonts": {"heading_font": "warm-humanist", "body_font": "modern-grotesk"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "feature_grid", "lookbook", "story(dark)", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Sizing, Safety & Care", "focus": "宠物体重/胸围选码指南、安全材质与拆洗方式"},
        "spec_metafields": [("material", "Pet-Safe Material"), ("dimensions", "Dimensions"), ("age_range", "Recommended Pet Size"), ("whats_in_box", "Included"), ("care", "Cleaning & Care")],
        "shot_category": "pet",
    },
    "outdoor": {
        "label": "户外露营 / 运动装备",
        "benchmarks": ["Yeti", "Bellroy", "Tracksmith", "Cotopaxi"],
        "aesthetic_direction": "硬朗自然机能风：纯白/冷雪白主画布（#FFFFFF / #FAFAFA）+ 岩石浅灰次底（#F2F3F4）+ 深松炭/深海军蓝对比区 + 深森绿/户外信号橙强调色",
        "recommended_fonts": {"heading_font": "geometric-sans", "body_font": "modern-grotesk"},
        "image_ratio": "square",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "feature_grid", "compare", "story(dark)", "lookbook", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Field Use & Care", "focus": "适用气候/地形、承重兼容与清洁收纳指南"},
        "spec_metafields": [("material", "Shell & Hardware"), ("weight", "Weight"), ("dimensions", "Dimensions"), ("capacity", "Capacity"), ("compatibility", "Compatibility"), ("care", "Care")],
        "shot_category": "outdoor",
    },
    "jewelry": {
        "label": "珠宝首饰 / 腕表与轻奢配饰",
        "benchmarks": ["Mejuri", "Missoma", "Monica Vinader"],
        "aesthetic_direction": "轻奢精品画廊风：纯白/珍珠白主画布（#FFFFFF / #FCFCFB）+ 极浅丝绸灰次底（#F6F5F3）+ 深黑曜石/深祖母绿对比区 + 哑光香槟金/深炭黑强调色",
        "recommended_fonts": {"heading_font": "luxury-didot", "body_font": "modern-grotesk"},
        "image_ratio": "portrait",
        "homepage_modules": ["hero", "value_bar", "category_grid", "collection", "lookbook", "story(dark)", "feature_grid", "faq_guide", "newsletter"],
        "pdp_extra_tab": {"title": "Sizing & Jewelry Care", "focus": "戒圈/链长选码参考、防水防氧化保养与礼盒说明"},
        "spec_metafields": [("material", "Metal & Stone"), ("finish", "Finish & Plating"), ("dimensions", "Dimensions / Length"), ("weight", "Weight"), ("care", "Jewelry Care")],
        "shot_category": "jewelry",
    },
}

CATEGORY_ALIASES = {
    "window-coverings": "home",
    "curtains": "home",
    "bedding": "home",
    "furniture": "home",
    "fashion": "apparel",
    "clothing": "apparel",
    "shoes": "apparel",
    "bags": "apparel",
    "skincare": "beauty",
    "cosmetics": "beauty",
    "personal-care": "beauty",
    "tech": "electronics",
    "gadgets": "electronics",
    "audio": "electronics",
    "cookware": "kitchen",
    "tableware": "kitchen",
    "coffee": "kitchen",
    "pets": "pet",
    "camping": "outdoor",
    "sports": "outdoor",
    "fitness": "outdoor",
    "accessories": "jewelry",
    "watches": "jewelry",
    "baby": "home",
}


def category_profile(category):
    """Return adaptive creative, photography, homepage layout & PDP spec guidance for any DTC category."""
    from .goods import SHOT_GUIDES
    raw = str(category or "home").strip().lower().replace("_", "-")
    canonical = CATEGORY_ALIASES.get(raw, raw)
    profile = CATEGORY_PROFILES.get(canonical, CATEGORY_PROFILES["home"])
    shot_key = raw if raw in SHOT_GUIDES else profile["shot_category"]
    archetype_map = {
        "home": ["flagship_immersive", "architectural_editorial", "warm_craft"],
        "apparel": ["quiet_luxury", "architectural_editorial", "flagship_immersive"],
        "electronics": ["precision_studio", "flagship_immersive", "architectural_editorial"],
        "beauty": ["quiet_luxury", "warm_craft", "architectural_editorial"],
        "kitchen": ["warm_craft", "flagship_immersive", "architectural_editorial"],
        "pet": ["warm_craft", "flagship_immersive", "precision_studio"],
        "outdoor": ["flagship_immersive", "precision_studio", "architectural_editorial"],
        "jewelry": ["quiet_luxury", "architectural_editorial", "warm_craft"],
    }
    rec_archetypes = archetype_map.get(canonical, ["flagship_immersive", "architectural_editorial", "quiet_luxury"])
    return dict(
        category=canonical,
        requested=raw,
        **profile,
        recommended_archetypes=[{**DESIGN_ARCHETYPES[k], "id": k} for k in rec_archetypes],
        homepage_flows=HOMEPAGE_FLOW_PRESETS,
        shot_guide=SHOT_GUIDES.get(shot_key, SHOT_GUIDES["home"]),
    )
SUPPORT_RENDER = re.compile(r"\{%\s*render 'sf-product-support'(?:,\s*contact_handle: '[a-z0-9-]+')?\s*%\}")
STOCK_TABS = (
    ("Materials", "leather"), ("Shipping & Returns", "truck"),
    ("Dimensions", "ruler"), ("Care Instructions", "heart"),
)
# Canonical JSON of untouched Shopify Dawn v15.4.1 sections. A change to any
# setting, image, block, or title keeps the merchant's section intact.
STOCK_SECTIONS = {
    "image-with-text": "9af79651f3f493cd5b46cef3177f454dcfa483e169d0b6b371f5d32ab0c36d39",
    "multicolumn": "7207b584b55df381b5d4c528bf78146df10e4225c35c3a1f244d4d5c09cf6df9",
}


def local_link(value):
    if not SHOP_PATH.fullmatch(value) or "//" in value:
        raise ValueError("使用店铺内的实际商品、系列、博客或页面路径")
    return value


def adapt_reference(raw, mode, rights_ref=None):
    if mode not in {"reference", "owned-clone"}:
        raise ValueError("参考站分参考重构或自有站适配")
    url = public_url(raw["url"])
    if mode == "owned-clone" and not rights_ref:
        raise ValueError("自有站精确适配需要授权记录")
    regions = []
    for region in raw["regions"]:
        role = region.get("role")
        if role not in REGIONS:
            continue
        layout = region.get("layout") if region.get("layout") in LAYOUTS else "stack"
        result = dict(role=role, layout=layout)
        for key in ("desktop", "tablet", "mobile", "interaction"):
            if key in region and mode == "owned-clone":
                result[key] = region[key]
        regions.append(result)
    return dict(mode=mode, source_host=url.hostname, rights_ref=rights_ref,
                order=[region["role"] for region in regions], regions=regions)


def _hex_to_rgb(color):
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("颜色使用六位十六进制")
    return tuple(int(color[i:i+2], 16) for i in (1, 3, 5))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, round(v))) for v in rgb))


def _mix_hex(one, other, weight=0.5):
    c1, c2 = _hex_to_rgb(one), _hex_to_rgb(other)
    return _rgb_to_hex(tuple(a * (1 - weight) + b * weight for a, b in zip(c1, c2)))


def _luminance(color):
    vals = [v / 255 for v in _hex_to_rgb(color)]
    normalized = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return sum(v * weight for v, weight in zip(normalized, (0.2126, 0.7152, 0.0722)))


def contrast(one, other):
    low, high = sorted([_luminance(one), _luminance(other)])
    return (high + 0.05) / (low + 0.05)


def _is_clean_neutral_surface(color, *, min_luminance, max_spread, max_pink_rg, max_pink_rb):
    r, g, b = _hex_to_rgb(color)
    spread = max(r, g, b) - min(r, g, b)
    lum = _luminance(color)
    rosy_pink = (r - g > max_pink_rg) and (r - b > max_pink_rb)
    return lum >= min_luminance and spread <= max_spread and not rosy_pink


def resolve_palette(system, *, strict_canvas=False):
    """Resolve a flagship multi-tone brand token palette. When strict_canvas=True (all real storefront
    proposals & builds), enforces a clean white/porcelain reading canvas and restrained architectural
    neutral secondary surface—blocking pastel pink, peach, or muddy colored background walls."""
    paper = system["paper"]
    ink = system["ink"]
    accent = system["accent"]
    on_accent = system["on_accent"]
    if contrast(paper, ink) < 4.5 or contrast(accent, on_accent) < 4.5:
        raise ValueError("品牌规范的文字与底色对比度低于 4.5")
    surface = system.get("surface") or _mix_hex(paper, ink, 0.04)
    if contrast(surface, ink) < 4.5:
        raise ValueError("品牌次级底色（surface）与文字对比度低于 4.5")
    if strict_canvas:
        if not _is_clean_neutral_surface(paper, min_luminance=0.85, max_spread=20, max_pink_rg=8, max_pink_rb=12):
            raise ValueError(
                f"主画布底色 paper ({paper}) 偏暗、偏粉或饱和度过高：旗舰独立站主画布必须保持高纯净白/瓷白（如 #FFFFFF / #FCFCFA / #FAFAFA）"
            )
        if not _is_clean_neutral_surface(surface, min_luminance=0.74, max_spread=20, max_pink_rg=10, max_pink_rb=15):
            raise ValueError(
                f"次级底色 surface ({surface}) 偏粉、偏桃或饱和度过高：次级区块底色应使用克制的建筑中性浅灰/浅石色（如 #F5F5F3 / #F4F5F7 / #F6F5F2），严禁满屏粉色/高饱和纯色底"
            )
    dark_surface = system.get("dark_surface") or (_mix_hex(ink, accent, 0.14) if _luminance(ink) < 0.2 else "#1a1d1f")
    on_dark = system.get("on_dark") or ("#f7f4ee" if contrast(dark_surface, "#f7f4ee") >= 4.5 else "#ffffff")
    if contrast(dark_surface, on_dark) < 4.5:
        raise ValueError("品牌深色对比区（dark_surface / on_dark）对比度低于 4.5")
    accent_secondary = system.get("accent_secondary") or _mix_hex(accent, "#c8a06b", 0.42)
    _hex_to_rgb(accent_secondary)
    footer_tone = system.get("footer_tone", "dark")
    if footer_tone not in {"dark", "tinted", "light"}:
        raise ValueError("页脚风格 footer_tone 仅支持 dark、tinted 或 light")
    ambient_effect = system.get("ambient_effect", "clean")
    if ambient_effect not in {"editorial-glow", "soft-mesh", "subtle-grain", "clean"}:
        raise ValueError("页面氛围特效 ambient_effect 仅支持 clean、editorial-glow、soft-mesh 或 subtle-grain")
    return dict(
        paper=paper, surface=surface, dark_surface=dark_surface, on_dark=on_dark,
        ink=ink, accent=accent, on_accent=on_accent, accent_secondary=accent_secondary,
        footer_tone=footer_tone, ambient_effect=ambient_effect,
    )


def propose_brand_assets(store, payload):
    from .goods import inspect_media
    with store.locked():
        data = store.read("store-facts.json")
        if payload.get("shop_domain") != store.shop or not state.current(data, "design", payload.get("facts_version")):
            raise ValueError("品牌标识方案不属于当前店铺或事实版本")
        options = payload.get("options")
        if not isinstance(options, list) or len(options) != 2:
            raise ValueError("请先提供两套 Logo 和 Favicon")
        proposals = []
        for index, option in enumerate(options, 1):
            if not isinstance(option, dict) or any(not isinstance(option.get(key), str) or not option[key].strip()
                                                  for key in ("name", "logo", "favicon")):
                raise ValueError("每套标识须有名称、Logo 原图和 Favicon 图标")
            logo, favicon = (inspect_media(store, option[key]) for key in ("logo", "favicon"))
            width, height = favicon["dimensions"]
            if width != height or width < 32:
                raise ValueError("Favicon 须为清晰的方形图标")
            proposals.append(dict(id=f"L{index}", name=option["name"], logo=option["logo"], favicon=option["favicon"],
                                  logo_sha256=logo["sha256"], favicon_sha256=favicon["sha256"]))
        if any(proposals[0][key] == proposals[1][key] for key in ("logo_sha256", "favicon_sha256")):
            raise ValueError("两套 Logo 和 Favicon 都须有各自的设计")
        result = dict(shop_domain=store.shop, facts_version=data["version"], options=proposals)
        store.write("design/brand-proposals.json", result)
        return result


def confirmed_brand_assets(store, data):
    from .approvals import file_hash, read_record
    if not store.file("design/brand-selection.json").is_file():
        raise ValueError("请先让员工从两套 Logo 和 Favicon 中确认一套")
    selection = read_record(store, "design/brand-selection.json")
    proposals = read_record(store, "design/brand-proposals.json")
    option = next((item for item in proposals["options"] if item["id"] == selection["option_id"]), None)
    if (not option or not state.current(data, "design", selection["facts_version"])
            or not state.current(data, "design", proposals["facts_version"])
            or file_hash(store, selection["evidence"]) != selection["evidence_sha256"]
            or any(file_hash(store, option[key]) != option[f"{key}_sha256"] for key in ("logo", "favicon"))):
        raise ValueError("标识图或确认记录已变更，请恢复员工选定的版本")
    if selection["option_sha256"] != sha256(dump(option).encode()).hexdigest():
        raise ValueError("标识方案已变更，请保留员工选定的版本")
    if selection.get("upload_evidence") and file_hash(store, selection["upload_evidence"]) != selection["upload_sha256"]:
        raise ValueError("标识上传读回证据已变更，请重新核对")
    digest = sha256(dump([selection["option_sha256"], selection["evidence_sha256"]]).encode()).hexdigest()
    return {**option, **selection, "choice_sha256": digest}


def choose_brand_assets(store, payload):
    from .approvals import file_hash, read_record
    with store.locked():
        run = store.read("run-state.json")
        if run["mode"] == "live":
            state.require_binding(store, run, payload.get("binding_id"))
        proposals = read_record(store, "design/brand-proposals.json")
        data = store.read("store-facts.json")
        if not state.current(data, "design", proposals["facts_version"]):
            raise ValueError("请按当前品牌资料重新展示标识")
        choice = normalize("NFKC", str(payload.get("option_id") or "")).strip().upper()
        option = next((item for item in proposals["options"] if item["id"] == choice), None)
        if not option:
            raise ValueError("请选择已经展示的 L1 或 L2")
        if any(file_hash(store, option[key]) != option[f"{key}_sha256"] for key in ("logo", "favicon")):
            raise ValueError("员工选择的标识图片已变更")
        evidence = store.evidence(payload["evidence"])
        result = dict(shop_domain=store.shop, facts_version=data["version"], option_id=choice,
                      option_sha256=sha256(dump(option).encode()).hexdigest(),
                      evidence=evidence, evidence_sha256=file_hash(store, evidence))
        previous = store.read("design/brand-selection.json") if store.file("design/brand-selection.json").is_file() else {}
        same_choice = all(previous.get(key) == result[key] for key in ("option_id", "option_sha256", "evidence_sha256"))
        if same_choice:
            result = dict(previous, **result)
        if "shopify_assets" in payload:
            assets = payload["shopify_assets"]
            if (not isinstance(assets, dict) or set(assets) != {"logo", "favicon"}
                    or any(not SHOP_IMAGE.fullmatch(str(value)) for value in assets.values())):
                raise ValueError("请记录同一套已上传的 Logo 和 Favicon 的 Shopify Files 引用")
            upload_evidence = store.evidence(payload["upload_evidence"])
            result.update(shopify_assets=assets, upload_evidence=upload_evidence,
                          upload_sha256=file_hash(store, upload_evidence))
        store.write("design/brand-selection.json", result)
        phase = run["phases"].get("design", {})
        if not same_choice and phase.get("status") == "needs_approval":
            phase.update(status="running", next_action="")
            store.write("run-state.json", run)
        return result


def propose_designs(store, payload):
    """Validate and save 2–3 structured visual design options (with module breakdown & ImageGen banner plan)
    for employee selection before any Dawn theme code is edited. Enforces genuine cross-option visual
    & structural diversity so stores never look cookie-cutter."""
    fact_data = store.read("store-facts.json")
    run = store.read("run-state.json") if store.file("run-state.json").exists() else {}
    run_mode = run.get("mode", "demo")
    new_store = run_mode == "live" and run.get("shop_use") == "new_store"
    if payload.get("shop_domain") != store.shop or not state.current(fact_data, "design", payload.get("facts_version")):
        raise ValueError("设计提案不属于当前店铺或事实版本")
    options = payload.get("options")
    if not isinstance(options, list) or not 2 <= len(options) <= 3:
        raise ValueError("请提供 2–3 套有明显差异的网站视觉设计方案供员工选择")
    brand = confirmed_brand_assets(store, fact_data) if new_store or store.file("design/brand-selection.json").is_file() else None
    seen_ids = set()
    seen_archetypes = set()
    seen_accents = set()
    seen_typographies = set()
    seen_hero_layouts = set()
    preview_hashes = set()
    cleaned = []
    for index, option in enumerate(options, start=1):
        if not isinstance(option, dict):
            raise ValueError("每个设计方案须为结构化对象")
        opt_id = str(option.get("id") or f"option-{index}").strip()
        choice_key = normalize("NFKC", opt_id).casefold()
        if not choice_key or choice_key in seen_ids:
            raise ValueError("设计方案编号重复或为空")
        seen_ids.add(choice_key)
        for key in ("name", "style_summary", "typography", *(() if brand else ("logo_concept",))):
            if not isinstance(option.get(key), str) or not option[key].strip():
                raise ValueError(f"设计方案 {opt_id} 缺少 {key}")
        archetype = option.get("archetype")
        if new_store and (archetype is None or not option.get("preview_image")):
            raise ValueError(f"设计方案 {opt_id} 须提供独立原型及员工可查看的预览")
        if brand and any(option.get(key) != brand[key] for key in ("logo", "favicon")):
            raise ValueError(f"网站方案 {opt_id} 须沿用员工已选的 Logo 和 Favicon")
        if archetype is not None:
            if archetype not in DESIGN_ARCHETYPES:
                raise ValueError(f"设计方案 {opt_id} 的设计原型 archetype 无效，可选：{', '.join(DESIGN_ARCHETYPES)}")
            if archetype in seen_archetypes:
                raise ValueError(f"多套设计方案不可重复使用同一设计原型 '{archetype}'，请拉开骨架与视觉差异")
            seen_archetypes.add(archetype)
        palette = option.get("palette")
        if not isinstance(palette, dict) or not {"paper", "ink", "accent", "on_accent"} <= palette.keys():
            raise ValueError(f"设计方案 {opt_id} 缺少完整品牌配色")
        try:
            resolve_palette(palette, strict_canvas=True)
        except ValueError as err:
            raise ValueError(f"设计方案 {opt_id} 配色不符合高对比度与洁净白底品牌标准：{err}") from err
        seen_accents.add(str(palette["accent"]).strip().lower())
        seen_typographies.add(option["typography"].strip().casefold())
        if option.get("hero_layout"):
            seen_hero_layouts.add(str(option["hero_layout"]).strip().lower())
        modules = option.get("modules")
        if not isinstance(modules, list) or len(modules) < 4:
            raise ValueError(f"设计方案 {opt_id} 须列出至少 4 个首页模块（说明模块名称、展示内容与 ImageGen 素材计划）")
        has_hero_image = False
        for mod in modules:
            if not isinstance(mod, dict) or any(not isinstance(mod.get(k), str) or not mod[k].strip()
                                                for k in ("role", "title", "purpose")):
                raise ValueError(f"设计方案 {opt_id} 的模块清单缺少 role、title 或 purpose")
            if mod["role"] == "hero" and isinstance(mod.get("image_plan"), str) and mod["image_plan"].strip():
                has_hero_image = True
        if not has_hero_image:
            raise ValueError(f"设计方案 {opt_id} 的 Hero 首屏须说明 ImageGen 定制横幅素材方案")
        if option.get("preview_image"):
            preview = store.file(store.evidence(option["preview_image"]))
            preview_content = sha256(preview.read_bytes()).hexdigest()
            if new_store and preview_content in preview_hashes:
                raise ValueError("不同设计方案须提供内容各自独立的预览")
            preview_hashes.add(preview_content)
        cleaned.append(dict(option, id=opt_id))
    if run_mode == "live" or seen_archetypes or seen_hero_layouts:
        if len(seen_accents) < 2 and len(seen_typographies) < 2 and len(seen_archetypes) < 2 and len(seen_hero_layouts) < 2:
            raise ValueError("多套视觉方案过于雷同：请至少在设计原型（archetype）、品牌强调色、字体组合或 Hero 版式上拉开明显差异")
    record = dict(shop_domain=store.shop, facts_version=fact_data["version"],
                  dawn_detected=bool(payload.get("dawn_detected", True)),
                  options=cleaned)
    if new_store:
        record["needs_employee_choice"] = True
    if brand:
        record["brand_choice_sha256"] = brand["choice_sha256"]
        record["confirmed_logo_asset"] = brand.get("shopify_assets", {}).get("logo") or brand["logo"]
    logo_rec = fact_data.get("fields", {}).get("brand.logo_asset")
    if not brand and isinstance(logo_rec, dict) and logo_rec.get("status") == "confirmed" and logo_rec.get("value"):
        record["confirmed_logo_asset"] = logo_rec["value"]
    store.write("design/proposals.json", record)
    return record


def choose_design(store, payload):
    with store.locked():
        run = store.read("run-state.json")
        if run["mode"] == "live":
            state.require_binding(store, run, payload.get("binding_id"))
        proposals = store.read(store.evidence("design/proposals.json"))
        data = store.read("store-facts.json")
        if (proposals["shop_domain"] != store.shop
                or not state.current(data, "design", proposals["facts_version"])):
            raise ValueError("请按当前店铺资料重新展示视觉方案")
        if proposals.get("brand_choice_sha256") and proposals["brand_choice_sha256"] != confirmed_brand_assets(store, data)["choice_sha256"]:
            raise ValueError("品牌标识选择已变更，请用已选标识更新网站预览")
        choice_key = normalize("NFKC", str(payload.get("option_id") or "")).strip().casefold()
        option = next((item for item in proposals["options"]
                       if normalize("NFKC", item["id"]).casefold() == choice_key), None)
        if not option:
            raise ValueError("员工选择须对应已展示的 B 方案")
        from .approvals import file_hash
        evidence = store.evidence(payload["evidence"])
        record = dict(shop_domain=store.shop, facts_version=data["version"], option_id=option["id"],
                      option_sha256=sha256(dump(option).encode()).hexdigest(),
                      evidence=evidence, evidence_sha256=file_hash(store, evidence))
        store.write("design/employee-selection.json", record)
        phase = run["phases"].get("design", {})
        if phase.get("status") == "needs_approval":
            phase.update(status="running", next_action="")
            store.write("run-state.json", run)
        return record


def hero_section(entry):
    layout = entry.get("layout", "full")
    if layout not in {"split", "full"}:
        layout = "full"
    bg, fg = entry["background"], entry["foreground"]
    if contrast(bg, fg) < 4.5:
        raise ValueError("首屏文字和背景对比度低于 4.5")
    cta_bg = entry.get("cta_background", fg)
    cta_fg = entry.get("cta_foreground", bg)
    if contrast(cta_bg, cta_fg) < 4.5:
        raise ValueError("首屏按钮文字与背景对比度低于 4.5")
    links = entry.get("links", [])
    primary = links[0] if links else {}
    secondary = links[1] if len(links) > 1 else {}
    image = entry.get("image")
    if image and not SHOP_IMAGE.fullmatch(image):
        raise ValueError("首屏横幅图须通过 ImageGen 制作并上传到店铺文件")
    style_variant = entry.get("style_variant", "editorial")
    if style_variant not in {"editorial", "immersive", "framed"}:
        style_variant = "editorial"
    settings = dict(
        layout=layout,
        style_variant=style_variant,
        eyebrow=entry.get("eyebrow", ""),
        heading=entry["heading"],
        body=f"<p>{html.escape(entry.get('body', ''))}</p>" if entry.get("body") else "",
        image_position=entry.get("image_position", "center center"),
        primary_label=primary.get("label", ""),
        primary_link=local_link(primary["url"]) if primary.get("url") else "",
        secondary_label=secondary.get("label", ""),
        secondary_link=local_link(secondary["url"]) if secondary.get("url") else "",
        trust_note=entry.get("trust_note", ""),
        background=bg, foreground=fg, cta_background=cta_bg, cta_foreground=cta_fg,
    )
    if image:
        settings["image"] = image
    return dict(type="sf-hero", settings=settings)


def _infer_value_icon(label, url=""):
    text = f"{label} {url}".lower()
    if any(k in text for k in ("ship", "deliver", "livraison", "versand", "wysyłk", "envío", "spedizion", "verzend")):
        return "shipping"
    if any(k in text for k in ("return", "refund", "retour", "rückgabe", "zwrot", "devoluci", "reso", "rimbors")):
        return "returns"
    if any(k in text for k in ("support", "contact", "help", "service", "kontakt", "contacto", "contatt", "klantenservice")):
        return "support"
    return "quality"


def value_bar_section(entry):
    items = entry.get("items", [])
    if not isinstance(items, list) or not 2 <= len(items) <= 4:
        raise ValueError("信任保障条需配置 2–4 项核心承诺")
    bg = entry.get("background", "#f4f1ea")
    fg = entry.get("foreground", "#1f2722")
    if contrast(bg, fg) < 4.5:
        raise ValueError("信任保障条对比度低于 4.5")
    blocks = {}
    for i, item in enumerate(items):
        if not isinstance(item, dict) or not str(item.get("label", "")).strip():
            raise ValueError("信任保障条每项需填写标题")
        icon = item.get("icon") if item.get("icon") in VALUE_ICONS else _infer_value_icon(item["label"], item.get("url", ""))
        settings = dict(icon=icon, label=item["label"], subtext=item.get("subtext", ""),
                        link=local_link(item["url"]) if item.get("url") else "")
        blocks[f"item{i}"] = dict(type="item", settings=settings)
    return dict(type="sf-value-bar", settings=dict(background=bg, foreground=fg),
                blocks=blocks, block_order=list(blocks))


def compare_section(entry):
    cards = entry.get("cards", [])
    if not isinstance(cards, list) or not 2 <= len(cards) <= 6:
        raise ValueError("产品对比模块需提供 2–6 张卡片")
    bg = entry.get("background", "#faf8f3")
    fg = entry.get("foreground", "#1e2320")
    if contrast(bg, fg) < 4.5:
        raise ValueError("产品对比模块对比度低于 4.5")
    blocks = {}
    for i, card in enumerate(cards):
        settings = dict(
            tag=card.get("tag", ""),
            heading=card["heading"],
            body=card.get("body", ""),
            link_label=card.get("link_label", ""),
            link=local_link(card["url"]) if card.get("url") else "",
        )
        if card.get("product"):
            if not HANDLE.fullmatch(card["product"]):
                raise ValueError("对比卡片的商品 handle 无效")
            settings["product"] = card["product"]
        if card.get("image"):
            if not SHOP_IMAGE.fullmatch(card["image"]):
                raise ValueError("对比卡片自定义图须上传至店铺文件")
            settings["image"] = card["image"]
        blocks[f"card{i}"] = dict(type="card", settings=settings)
    return dict(type="sf-compare-grid",
                settings=dict(eyebrow=entry.get("eyebrow", ""), heading=entry["heading"],
                              subtitle=entry.get("subtitle", ""), background=bg, foreground=fg),
                blocks=blocks, block_order=list(blocks))


def faq_guide_section(entry):
    faqs = entry.get("faqs", [])
    if not isinstance(faqs, list) or not 1 <= len(faqs) <= 8:
        raise ValueError("选购指南与问答模块需提供 1–8 条问答")
    bg = entry.get("background", "#f4f1ea")
    fg = entry.get("foreground", "#1e2320")
    if contrast(bg, fg) < 4.5:
        raise ValueError("问答指南模块对比度低于 4.5")
    settings = dict(
        eyebrow=entry.get("eyebrow", ""),
        heading=entry["heading"],
        body=f"<p>{html.escape(entry.get('body', ''))}</p>" if entry.get("body") else "",
        cta_label=entry.get("cta_label", ""),
        cta_link=local_link(entry["cta_url"]) if entry.get("cta_url") else "",
        background=bg, foreground=fg,
    )
    if entry.get("image"):
        if not SHOP_IMAGE.fullmatch(entry["image"]):
            raise ValueError("指南配图须上传至店铺文件")
        settings["image"] = entry["image"]
    blocks = {}
    for i, qa_item in enumerate(faqs):
        if not str(qa_item.get("question", "")).strip() or not str(qa_item.get("answer", "")).strip():
            raise ValueError("每条常见问题须包含问题和回答")
        blocks[f"faq{i}"] = dict(type="faq", settings=dict(
            question=qa_item["question"], answer=f"<p>{html.escape(qa_item['answer'])}</p>"))
    return dict(type="sf-faq-guide", settings=settings, blocks=blocks, block_order=list(blocks))


def story(entry):
    layout = entry["layout"]
    if layout not in LAYOUTS or not entry["heading"].strip():
        raise ValueError("区块需要有效布局与真实标题")
    bg, ink = entry["background"], entry["foreground"]
    if contrast(bg, ink) < 4.5:
        raise ValueError("文字和背景对比度低于 4.5")
    blocks = {}
    for i, value in enumerate(entry.get("links", [])):
        blocks[f"link{i}"] = dict(type="link", settings=dict(label=value["label"], link=local_link(value["url"])))
    if len(blocks) > 3:
        raise ValueError("单区块最多三条链接")
    image = entry.get("image")
    if image and not SHOP_IMAGE.fullmatch(image):
        raise ValueError("图片须来自当前店铺文件")
    surface_tone = entry.get("surface_tone")
    if surface_tone not in {"auto", "dark", "tinted"}:
        surface_tone = "dark" if _luminance(bg) < 0.22 else "tinted"
    raw_highlights = entry.get("highlights", "")
    if isinstance(raw_highlights, list):
        highlights_text = "\n".join(str(item).strip() for item in raw_highlights if str(item).strip())
    else:
        highlights_text = str(raw_highlights or "").strip()
    settings = dict(eyebrow=entry.get("eyebrow", ""), heading=entry["heading"], layout=layout,
                    surface_tone=surface_tone, background=bg, foreground=ink,
                    highlights=highlights_text,
                    body=f"<p>{html.escape(entry.get('body', ''))}</p>" if entry.get("body") else "",
                    is_hero=entry["role"] == "hero")
    if image:
        settings["image"] = image
    return dict(type="sf-story", settings=settings, blocks=blocks, block_order=list(blocks))


def category_grid_section(entry, lang="en"):
    tiles = entry.get("categories") or entry.get("tiles") or []
    if not isinstance(tiles, list) or not 2 <= len(tiles) <= 6:
        raise ValueError("品类视觉入口模块需配置 2–6 个品类卡片")
    bg = entry.get("background", "#faf8f4")
    fg = entry.get("foreground", "#1e2320")
    if contrast(bg, fg) < 4.5:
        raise ValueError("品类视觉入口模块对比度低于 4.5")
    aspect_ratio = entry.get("aspect_ratio", "portrait")
    if aspect_ratio not in {"portrait", "square", "landscape"}:
        aspect_ratio = "portrait"
    surface_tone = entry.get("surface_tone")
    if surface_tone not in {"light", "tinted", "dark"}:
        surface_tone = "dark" if _luminance(bg) < 0.22 else "light"
    default_cta = {
        "fr": "Découvrir", "de": "Entdecken", "pl": "Odkryj",
        "es": "Explorar", "it": "Scopri", "nl": "Ontdek",
    }.get(lang, "Explore")
    blocks = {}
    for i, tile in enumerate(tiles):
        if not isinstance(tile, dict) or not (str(tile.get("title", "")).strip() or tile.get("collection")):
            raise ValueError("每个品类卡片须提供 title 或 collection handle")
        settings = dict(
            tag=tile.get("tag", ""),
            title=tile.get("title", ""),
            subtitle=tile.get("subtitle", ""),
            cta_label=tile.get("cta_label", default_cta),
            link=local_link(tile["url"]) if tile.get("url") else "",
        )
        if tile.get("collection"):
            if not HANDLE.fullmatch(tile["collection"]):
                raise ValueError("品类卡片的 Shopify collection handle 无效")
            settings["collection"] = tile["collection"]
        if tile.get("image"):
            if not SHOP_IMAGE.fullmatch(tile["image"]):
                raise ValueError("品类卡片图须上传至店铺文件")
            settings["image"] = tile["image"]
        blocks[f"cat{i}"] = dict(type="category", settings=settings)
    return dict(
        type="sf-category-grid",
        settings=dict(
            eyebrow=entry.get("eyebrow", ""),
            heading=entry.get("heading", ""),
            subtitle=entry.get("subtitle", ""),
            cta_label=entry.get("cta_label", ""),
            cta_link=local_link(entry["cta_url"]) if entry.get("cta_url") else "",
            aspect_ratio=aspect_ratio,
            surface_tone=surface_tone,
            background=bg,
            foreground=fg,
        ),
        blocks=blocks,
        block_order=list(blocks),
    )


def feature_grid_section(entry):
    items = entry.get("items") or entry.get("features") or entry.get("steps") or []
    if not isinstance(items, list) or not 3 <= len(items) <= 4:
        raise ValueError("核心卖点/使用步骤模块需配置 3–4 项")
    bg = entry.get("background", "#efe9df")
    fg = entry.get("foreground", "#1e2320")
    if contrast(bg, fg) < 4.5:
        raise ValueError("核心卖点/使用步骤模块对比度低于 4.5")
    layout_style = entry.get("layout_style") or ("steps" if entry.get("steps") else "pillars")
    if layout_style not in {"pillars", "steps"}:
        layout_style = "pillars"
    surface_tone = entry.get("surface_tone")
    if surface_tone not in {"light", "tinted", "dark"}:
        surface_tone = "dark" if _luminance(bg) < 0.22 else "tinted"
    blocks = {}
    for i, item in enumerate(items):
        if not isinstance(item, dict) or not str(item.get("title", "")).strip():
            raise ValueError("每项核心卖点/步骤均需填写 title")
        icon = item.get("icon", "sparkle")
        if icon not in FEATURE_ICONS:
            icon = "sparkle"
        blocks[f"feat{i}"] = dict(
            type="feature",
            settings=dict(
                icon=icon,
                metric=str(item.get("metric", "")),
                title=item["title"],
                body=item.get("body", ""),
            ),
        )
    return dict(
        type="sf-feature-grid",
        settings=dict(
            layout_style=layout_style,
            surface_tone=surface_tone,
            eyebrow=entry.get("eyebrow", ""),
            heading=entry.get("heading", ""),
            subtitle=entry.get("subtitle", ""),
            cta_label=entry.get("cta_label", ""),
            cta_link=local_link(entry["cta_url"]) if entry.get("cta_url") else "",
            background=bg,
            foreground=fg,
        ),
        blocks=blocks,
        block_order=list(blocks),
    )


def lookbook_section(entry, lang="en"):
    tiles = entry.get("tiles") or entry.get("scenes") or []
    if not isinstance(tiles, list) or not 3 <= len(tiles) <= 6:
        raise ValueError("品牌生活方式场景画廊（Lookbook）需配置 3–6 张场景图")
    bg = entry.get("background", "#faf8f4")
    fg = entry.get("foreground", "#1e2320")
    if contrast(bg, fg) < 4.5:
        raise ValueError("场景画廊模块对比度低于 4.5")
    default_shop = {
        "fr": "Voir le produit", "de": "Zum Produkt", "pl": "Zobacz produkt",
        "es": "Ver producto", "it": "Scopri il prodotto", "nl": "Bekijk product",
    }.get(lang, "Shop look")
    blocks = {}
    for i, tile in enumerate(tiles):
        if not isinstance(tile, dict) or not (tile.get("image") or tile.get("product")):
            raise ValueError("每张画廊场景须提供 image 或关联 product")
        settings = dict(
            tag=tile.get("tag", ""),
            caption=tile.get("caption", ""),
            link_label=tile.get("link_label", default_shop),
            link=local_link(tile["url"]) if tile.get("url") else "",
        )
        if tile.get("product"):
            if not HANDLE.fullmatch(tile["product"]):
                raise ValueError("画廊场景关联商品 handle 无效")
            settings["product"] = tile["product"]
        if tile.get("image"):
            if not SHOP_IMAGE.fullmatch(tile["image"]):
                raise ValueError("画廊场景图须上传至店铺文件")
            settings["image"] = tile["image"]
        blocks[f"tile{i}"] = dict(type="tile", settings=settings)
    return dict(
        type="sf-lookbook",
        settings=dict(
            eyebrow=entry.get("eyebrow", ""),
            heading=entry.get("heading", ""),
            subtitle=entry.get("subtitle", ""),
            cta_label=entry.get("cta_label", ""),
            cta_link=local_link(entry["cta_url"]) if entry.get("cta_url") else "",
            background=bg,
            foreground=fg,
        ),
        blocks=blocks,
        block_order=list(blocks),
    )


def newsletter_section(entry, lang="en"):
    bg = entry.get("background", "#1e181b")
    fg = entry.get("foreground", "#f7f4ee")
    if contrast(bg, fg) < 4.5:
        raise ValueError("底部品牌订阅区块文字与背景对比度低于 4.5")
    cta_bg = entry.get("cta_background", fg)
    cta_fg = entry.get("cta_foreground", bg)
    if contrast(cta_bg, cta_fg) < 4.5:
        raise ValueError("底部品牌订阅按钮对比度低于 4.5")
    surface_tone = entry.get("surface_tone")
    if surface_tone not in {"dark", "tinted", "light"}:
        surface_tone = "dark" if _luminance(bg) < 0.22 else "tinted"
    defaults = {
        "fr": ("Restez informé", "Votre adresse e-mail", "S'inscrire", "Merci pour votre inscription."),
        "de": ("Auf dem Laufenden bleiben", "Ihre E-Mail-Adresse", "Anmelden", "Vielen Dank für Ihre Anmeldung."),
        "pl": ("Bądź na bieżąco", "Twój adres e-mail", "Zapisz się", "Dziękujemy za zapisanie się."),
        "es": ("Mantente al día", "Tu correo electrónico", "Suscribirse", "Gracias por suscribirte."),
        "it": ("Resta aggiornato", "Il tuo indirizzo e-mail", "Iscriviti", "Grazie per l'iscrizione."),
        "nl": ("Blijf op de hoogte", "Uw e-mailadres", "Aanmelden", "Bedankt voor uw aanmelding."),
    }.get(lang, ("Stay in the loop", "Enter your email address", "Subscribe", "Thank you for subscribing."))
    return dict(
        type="sf-newsletter",
        settings=dict(
            surface_tone=surface_tone,
            eyebrow=entry.get("eyebrow", ""),
            heading=entry.get("heading", defaults[0]),
            body=f"<p>{html.escape(entry.get('body', ''))}</p>" if entry.get("body") else "",
            placeholder=entry.get("placeholder", defaults[1]),
            button_label=entry.get("button_label", defaults[2]),
            success_message=entry.get("success_message", defaults[3]),
            note=entry.get("note", ""),
            background=bg,
            foreground=fg,
            cta_background=cta_bg,
            cta_foreground=cta_fg,
        ),
    )


def check_home(store, entries):
    hero = entries[0]
    has_guide = any(
        entry["role"] in {"guide", "faq_guide"}
        and (
            str(entry.get("body") or "").strip()
            or str(entry.get("subtitle") or "").strip()
            or (entry["role"] == "faq_guide" and bool(entry.get("faqs")))
        )
        for entry in entries[1:]
    )
    if not has_guide:
        raise ValueError("首页需有解决本类目实际问题的选购指南")
    shopping_paths = {f"/collections/{entry['collection']}" for entry in entries[1:]
                      if entry["role"] == "collection" and entry.get("collection")}
    shopping_paths.update(link["url"] for entry in entries[1:] if entry["role"] == "product"
                          for link in entry.get("links", []) if link["url"].startswith("/products/"))
    shopping_paths.update(card["url"] for entry in entries[1:] if entry["role"] == "compare"
                          for card in entry.get("cards", []) if card.get("url", "").startswith(("/products/", "/collections/")))
    shopping_paths.update(f"/products/{card['product']}" for entry in entries[1:] if entry["role"] == "compare"
                          for card in entry.get("cards", []) if card.get("product"))
    for entry in entries[1:]:
        if entry["role"] == "category_grid":
            if entry.get("cta_url", "").startswith("/collections/"):
                shopping_paths.add(entry["cta_url"])
            for tile in (entry.get("categories") or entry.get("tiles") or []):
                if tile.get("collection"):
                    shopping_paths.add(f"/collections/{tile['collection']}")
                if tile.get("url", "").startswith(("/collections/", "/products/")):
                    shopping_paths.add(tile["url"])
        elif entry["role"] == "lookbook":
            for tile in (entry.get("tiles") or entry.get("scenes") or []):
                if tile.get("product"):
                    shopping_paths.add(f"/products/{tile['product']}")
                if tile.get("url", "").startswith(("/collections/", "/products/")):
                    shopping_paths.add(tile["url"])
    links = hero.get("links", [])
    if not hero.get("image") or not links or links[0]["url"] not in shopping_paths:
        raise ValueError("首屏需要实物或 ImageGen 定制图，主按钮指向首页实际展示的商品或系列")
    if hero.get("image_rights_ref"):
        store.evidence(hero["image_rights_ref"])
    seen_images = {}
    for idx, entry in enumerate(entries):
        if not entry.get("scope_evidence"):
            raise ValueError("首页各模块需要事实、实际商品或导航依据")
        store.evidence(entry["scope_evidence"])
        role = entry["role"]
        section_imgs = []
        if entry.get("image"):
            section_imgs.append(entry["image"])
        for sub_key in ("categories", "tiles", "scenes", "cards"):
            for item in (entry.get(sub_key) or []):
                if isinstance(item, dict) and item.get("image"):
                    section_imgs.append(item["image"])
        for img_ref in section_imgs:
            prev = seen_images.get(img_ref)
            if prev is not None:
                raise ValueError(f"首页模块 {prev} 与 {role}（#{idx}）重复使用了同一张图片 {img_ref}，请为各模块配置独立视觉素材或精简首页模块")
            seen_images[img_ref] = f"{role}（#{idx}）"


def _primary_language(confirmed):
    markets = facts.market_countries(confirmed)
    lang = str(confirmed.get("shop.language") or (confirmed.get(f"market.{markets[0]}.language") if markets else "en")).lower()
    return lang.split("-", 1)[0]


def _format_shipping_fee_text(value, lang="en"):
    from .delivery import format_value
    if isinstance(value, dict) and {"amount", "currency"} <= value.keys():
        try:
            amt = float(str(value["amount"]).replace(",", "."))
        except (TypeError, ValueError):
            amt = None
        if amt == 0:
            cur = str(value["currency"]).upper()
            free_word = {
                "fr": "Gratuit", "de": "Kostenlos", "pl": "Darmowa",
                "es": "Gratis", "it": "Gratuita", "nl": "Gratis",
            }.get(lang, "Free")
            return f"{free_word} ($0 USD)" if (lang == "en" and cur == "USD") else f"{free_word} (0 {cur})"
    return format_value(value)


def _confirmed_payment_types(confirmed):
    """Map confirmed payment methods from store-facts.json to official Shopify payment_type_svg_tag keys.
    Only includes card networks/wallets explicitly backed by confirmed facts—never fabricates methods."""
    raw_methods = []
    shop_methods = confirmed.get("payment.enabled_methods")
    if isinstance(shop_methods, list):
        raw_methods.extend(str(m).strip() for m in shop_methods if str(m).strip())
    markets = facts.market_countries(confirmed)
    for m in markets:
        m_methods = confirmed.get(f"market.{m}.payment_methods")
        if isinstance(m_methods, list):
            raw_methods.extend(str(item).strip() for item in m_methods if str(item).strip())
    if not raw_methods:
        return []
    joined = " | ".join(raw_methods).lower()
    explicit_cards = []
    card_matchers = (
        ("visa", (r"\bvisa\b",)),
        ("master", (r"\bmaster\s?card\b", r"\bmaster\b")),
        ("american_express", (r"\bamerican\s+express\b", r"\bamex\b")),
        ("discover", (r"\bdiscover\b",)),
        ("maestro", (r"\bmaestro\b",)),
        ("jcb", (r"\bjcb\b",)),
        ("diners_club", (r"\bdiners\b",)),
        ("unionpay", (r"\bunion\s?pay\b|银联",)),
    )
    for key, patterns in card_matchers:
        if any(re.search(pat, joined) for pat in patterns):
            explicit_cards.append(key)
    has_shopify_payments = bool(re.search(r"\bshopify\s+payments?\b", joined))
    generic_card = has_shopify_payments or bool(re.search(
        r"\b(?:credit|debit|card|cards|stripe|carte\s+bancaire|kreditkarte|karta)\b|信用卡|借记卡",
        joined,
    ))
    types = []
    if re.search(r"\bpaypal\b|贝宝", joined):
        types.append("paypal")
    if explicit_cards:
        types.extend(explicit_cards)
    elif generic_card:
        # Standard Shopify Payments / PayPal card networks for confirmed credit/debit card checkout
        eu_only = bool(markets) and set(markets) <= {"FR", "DE", "PL", "ES", "IT", "NL", "BE", "AT", "SE"}
        types.extend(["visa", "master", "american_express"] if eu_only else ["visa", "master", "american_express", "discover"])
    if has_shopify_payments:
        types.append("shopify_pay")
    wallet_matchers = (
        ("shopify_pay", (r"\bshop\s?pay\b", r"\bshopify[_\s]?pay\b")),
        ("apple_pay", (r"\bapple[_\s]?pay\b",)),
        ("google_pay", (r"\bgoogle[_\s]?pay\b", r"\bgpay\b")),
        ("venmo", (r"\bvenmo\b",)),
        ("amazon_pay", (r"\bamazon[_\s]?pay\b",)),
        ("meta_pay", (r"\bmeta[_\s]?pay\b", r"\bfacebook[_\s]?pay\b")),
        ("klarna", (r"\bklarna\b",)),
        ("afterpay", (r"\bafterpay\b", r"\bclearpay\b")),
        ("ideal", (r"\bideal\b",)),
        ("bancontact", (r"\bbancontact\b",)),
        ("blik", (r"\bblik\b",)),
        ("przelewy24", (r"\bprzelewy\s?24\b", r"\bp24\b")),
        ("eps", (r"\beps\b",)),
        ("sofort", (r"\bsofort\b",)),
    )
    for key, patterns in wallet_matchers:
        if any(re.search(pat, joined) for pat in patterns):
            types.append(key)
    return list(dict.fromkeys(types))


def _patch_footer_liquid(base, confirmed):
    """Safely patch Dawn's native sections/footer.liquid (0 Theme Check warnings) to:
    1) Remove default 'Powered by Shopify' branding;
    2) Align footer payment icons strictly with confirmed real payment gateways
       (e.g. PayPal-only stays PayPal-only without bogus cards; PayPal+Cards and Shopify Payments
       render exact card networks & wallets alongside shop.enabled_payment_types without omission);
    3) Convert link_list nav columns into native <details class='sf-footer-acc'> accordions on mobile
       (<=749px) while keeping the business/address contact column always visible and desktop 4-col open."""
    footer_path = base / "sections/footer.liquid"
    if not footer_path.is_file():
        return None
    source = footer_path.read_text(encoding="utf-8")
    updated = re.sub(
        r"\n?[ \t]*<small[^>]*>\s*\{\{\s*powered_by_link\s*\}\}\s*</small>",
        "",
        source,
    )
    payment_types = _confirmed_payment_types(confirmed)
    if payment_types:
        joined_keys = ",".join(payment_types)
        card_set = {"visa", "master", "american_express", "discover", "maestro", "jcb", "diners_club", "unionpay"}
        confirmed_has_cards = any(t in card_set for t in payment_types)
        if not confirmed_has_cards:
            # Strictly honor non-card stores (e.g. PayPal-only) so footer never fabricates card icons
            replacement = (
                "{%- liquid\n"
                f"                assign sf_payment_types = '{joined_keys}' | split: ',' | uniq\n"
                "              -%}\n"
                "              {%- for type in sf_payment_types -%}"
            )
        else:
            replacement = (
                "{%- liquid\n"
                "                assign sf_payment_types = shop.enabled_payment_types\n"
                f"                assign sf_confirmed_types = '{joined_keys}' | split: ','\n"
                "                assign sf_payment_types = sf_payment_types | concat: sf_confirmed_types | uniq\n"
                "              -%}\n"
                "              {%- for type in sf_payment_types -%}"
            )
        patched_pattern = re.compile(
            r"\{%-?\s*liquid\s+assign\s+sf_payment_types\s*=.*?-?%\}\s*\{%-?\s*for\s+type\s+in\s+sf_payment_types\s*-?%\}",
            re.S,
        )
        native_pattern = re.compile(r"\{%-?\s*for\s+type\s+in\s+shop\.enabled_payment_types\s*-?%\}")
        if patched_pattern.search(updated):
            updated = patched_pattern.sub(replacement, updated, count=1)
        elif native_pattern.search(updated):
            updated = native_pattern.sub(replacement, updated, count=1)

    if "sf-footer-acc" not in updated:
        heading_pat = re.compile(
            r"(\{%-?\s*if\s+block\.settings\.heading\s*!=\s*blank\s*)(-?%\}\s*<h2\s+class=\"footer-block__heading[^\"]*\"[^>]*>.*?</h2>\s*\{%-?\s*endif\s*-?%\})",
            re.S,
        )
        link_list_pat = re.compile(
            r"(\{%-?\s*when\s+'link_list'\s*-?%\}\s*\{%-?\s*if\s+block\.settings\.menu\s*!=\s*blank\s*-?%\}\s*)(<ul\s+class=\"footer-block__details-content\s+list-unstyled\"[^>]*>.*?</ul>)(\s*\{%-?\s*endif\s*-?%\})",
            re.S,
        )
        if heading_pat.search(updated) and link_list_pat.search(updated):
            updated = heading_pat.sub(r"\1and block.type != 'link_list' \2", updated, count=1)
            acc_replacement = (
                r'\1<details class="sf-footer-acc" open>'
                r'<summary class="sf-footer-acc__trigger">'
                r'{%- if block.settings.heading != blank -%}<h2 class="footer-block__heading inline-richtext">{{- block.settings.heading -}}</h2>{%- endif -%}'
                r'<span class="sf-footer-acc__icon" aria-hidden="true"></span>'
                r'</summary>\2</details>\3'
            )
            updated = link_list_pat.sub(acc_replacement, updated, count=1)
            acc_script = (
                "\n<script>\n"
                "  (() => {\n"
                "    const mq = window.matchMedia('(max-width: 749px)');\n"
                "    const sync = () => {\n"
                "      document.querySelectorAll('footer.footer details.sf-footer-acc').forEach((el, idx) => {\n"
                "        el.open = mq.matches ? idx === 0 : true;\n"
                "      });\n"
                "    };\n"
                "    sync();\n"
                "    if (mq.addEventListener) mq.addEventListener('change', sync);\n"
                "  })();\n"
                "</script>\n"
            )
            if "{% schema %}" in updated:
                updated = updated.replace("{% schema %}", acc_script + "\n{% schema %}", 1)
            else:
                updated += acc_script
    return updated


def _footer_contact_labels(lang):
    if lang == "fr":
        return "Exploité par", "E-mail", "Téléphone", "Adresse", "Contact & Informations"
    if lang == "de":
        return "Betrieben von", "E-Mail", "Telefon", "Adresse", "Kontakt & Impressum"
    if lang == "pl":
        return "Operatorem sklepu jest", "E-mail", "Telefon", "Adres", "Kontakt i dane firmy"
    if lang == "es":
        return "Operado por", "Correo", "Teléfono", "Dirección", "Contacto e información"
    if lang == "it":
        return "Gestito da", "E-mail", "Telefono", "Indirizzo", "Contatti e azienda"
    if lang == "nl":
        return "Geëxploiteerd door", "E-mail", "Telefoon", "Adres", "Contact & bedrijfsgegevens"
    return "Operated by", "Email", "Phone", "Address", "Contact & Business Info"


def build_footer(base, confirmed, footer_columns=None):
    """Embed GMC-compliant Operating Entity, Email, Phone & Address directly inside Dawn's native
    footer column grid (alongside Shop / Customer Care / Legal menus, ABOVE the copyright & payment bar)."""
    path = base / "sections/footer-group.json"
    if not path.is_file():
        raise ValueError("需要下载实际 Dawn 页脚组，以补充已确认客服联系方式")
    group = shopify_json(path)
    email = confirmed.get("company.support_email", "")
    phone = confirmed.get("company.phone", "")
    if not (re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email)
            and re.fullmatch(r"\+?[0-9(). -]{5,32}", phone) and len(re.sub(r"\D", "", phone)) >= 5):
        raise ValueError("页脚需要已确认的公开客服邮箱和电话")
    if group.get("type") != "footer":
        raise ValueError("Dawn 页脚组或客服联系区占用状态需要现场核对")
    # 清理旧版本挂在版权栏下方的独立 sfPublicContact 区块，确保经营主体与联系方式回到页脚导航同排
    legacy_key = "sfPublicContact"
    if legacy_key in group.get("sections", {}):
        if group["sections"][legacy_key].get("type") != "sf-footer-contact":
            raise ValueError("Dawn 页脚组或客服联系区占用状态需要现场核对")
        del group["sections"][legacy_key]
        group["order"] = [item for item in group.get("order", []) if item != legacy_key]

    footer_key = next((k for k, sec in group.get("sections", {}).items() if sec.get("type") == "footer"), None)
    if footer_key is None:
        raise ValueError("Dawn 页脚组缺少主 footer 区块")
    footer_sec = group["sections"][footer_key]
    blocks = footer_sec.setdefault("blocks", {})
    block_order = footer_sec.setdefault("block_order", list(blocks.keys()))
    settings = footer_sec.setdefault("settings", {})
    settings["payment_enable"] = True
    settings["newsletter_enable"] = False
    settings["enable_follow_on_shop"] = False

    lang = _primary_language(confirmed)
    op_label, email_label, phone_label, addr_label, default_heading = _footer_contact_labels(lang)
    brand_name = confirmed.get("brand.display_name") or default_heading
    legal_name = confirmed.get("company.legal_name", "")
    address = confirmed.get("company.public_contact_address", "")
    tel_href = re.sub(r"[^+0-9]", "", phone)

    # Shopify Dawn richtext setting supports <p>, <strong>, <em>, <a href="...">
    paras = []
    if legal_name:
        paras.append(f"<p><strong>{html.escape(op_label)}:</strong> {html.escape(legal_name)}</p>")
    paras.append(
        f'<p><strong>{html.escape(email_label)}:</strong> '
        f'<a href="mailto:{html.escape(email, quote=True)}">{html.escape(email)}</a></p>'
    )
    paras.append(
        f'<p><strong>{html.escape(phone_label)}:</strong> '
        f'<a href="tel:{html.escape(tel_href, quote=True)}">{html.escape(phone)}</a></p>'
    )
    if address:
        paras.append(f"<p><strong>{html.escape(addr_label)}:</strong> {html.escape(address)}</p>")

    contact_block_key = "sf_public_contact"
    blocks[contact_block_key] = dict(
        type="text",
        settings=dict(heading=brand_name, subtext="".join(paras)),
    )
    if isinstance(footer_columns, list) and footer_columns:
        if not 1 <= len(footer_columns) <= 4:
            raise ValueError("页脚导航栏 footer_columns 应配置 1–4 列原生 link_list 菜单")
        new_order = [contact_block_key]
        # Replace old link_list blocks cleanly with native Dawn link_list blocks so all 4 columns share identical DOM & styles
        for old_key in [k for k, blk in list(blocks.items()) if k != contact_block_key and blk.get("type") == "link_list"]:
            del blocks[old_key]
        for idx, col in enumerate(footer_columns, start=1):
            if (not isinstance(col, dict) or not str(col.get("heading", "")).strip()
                    or not isinstance(col.get("menu"), str) or not HANDLE.fullmatch(col["menu"])):
                raise ValueError("页脚导航每列需填写标题 heading 与已创建的 Shopify 菜单 handle")
            ckey = f"sf_footer_col_{idx}"
            blocks[ckey] = dict(type="link_list", settings=dict(heading=col["heading"].strip(), menu=col["menu"]))
            new_order.append(ckey)
        for leftover in block_order:
            if leftover in blocks and leftover not in new_order:
                new_order.append(leftover)
        block_order = new_order
    else:
        # 放在页脚第一列，与 Shop / Customer Care / Company & Legal 并列同排（位于版权栏和支付图标上方）
        block_order = [contact_block_key] + [key for key in block_order if key != contact_block_key]
    footer_sec["block_order"] = block_order

    section = "sections/sf-footer-contact.liquid"
    output = {"sections/footer-group.json": dump(group), section: (ROOT / section).read_text(encoding="utf-8")}
    patched_footer = _patch_footer_liquid(base, confirmed)
    if patched_footer is not None:
        output["sections/footer.liquid"] = patched_footer
    return output


def shopify_json(path):
    raw = path.read_text(encoding="utf-8")
    return json.loads(re.sub(r"^\s*/\*.*?\*/\s*", "", raw, count=1, flags=re.S))


def align_reference(entries, regions):
    remaining = list(entries)
    matching = []
    for region in regions:
        if region["role"] == "hero":
            continue
        index = next((i for i, entry in enumerate(remaining) if entry["role"] == region["role"]), None)
        if index is not None:
            matching.append(dict(remaining.pop(index), layout=region["layout"]))
    hero = next((region for region in regions if region["role"] == "hero"), None)
    if hero and remaining and remaining[0]["role"] == "hero":
        remaining[0] = dict(remaining[0], layout=hero["layout"])
    return remaining[:1] + matching + remaining[1:]


def remove_stock_product_content(product, main):
    for index, (heading, icon) in enumerate(STOCK_TABS):
        key = f"collapsible-row-{index}"
        standard = dict(type="collapsible_tab", settings=dict(heading=heading, icon=icon, content="", page=""))
        if main["blocks"].get(key) == standard:
            del main["blocks"][key]
            if key in main["block_order"]:
                main["block_order"].remove(key)
    for key, fingerprint in STOCK_SECTIONS.items():
        section = product["sections"].get(key)
        canonical = json.dumps(section, sort_keys=True, separators=(",", ":"))
        if sha256(canonical.encode("utf-8")).hexdigest() == fingerprint:
            del product["sections"][key]
            if key in product["order"]:
                product["order"].remove(key)


def product_support(main, options, confirmed):
    handle = options.get("product_contact_page")
    if handle is not None and (not isinstance(handle, str) or not HANDLE.fullmatch(handle)
                               or not confirmed.get("company.support_email")):
        raise ValueError("商品页客服入口需要实际客服页面 handle 和已确认的客服邮箱")
    order, blocks = main["block_order"], main["blocks"]
    buy = next((key for key in order if blocks[key]["type"] == "buy_buttons"), None)
    if buy is None:
        return
    key = "sf_support"
    existing = blocks.get(key)
    if existing:
        if "product_contact_page" not in options:
            return
        source = existing.get("settings", {}).get("custom_liquid", "")
        if existing["type"] != "custom_liquid" or not isinstance(source, str) or not SUPPORT_RENDER.fullmatch(source):
            raise ValueError("商品购买区的客服区块 ID 已由店铺使用")
    elif len(blocks) >= 50:
        raise ValueError("Dawn 主商品区块已满，无法加入客服入口")
    argument = f", contact_handle: '{handle}'" if handle else ""
    settings = dict(existing.get("settings", {}) if existing else {},
                    custom_liquid="{% render 'sf-product-support'" + argument + " %}")
    blocks[key] = dict(existing or {}, type="custom_liquid", settings=settings)
    if key not in order:
        order.insert(order.index(buy) + 1, key)


def product_details(config):
    heading = config.get("heading") if isinstance(config, dict) else None
    rows = config.get("rows") if isinstance(config, dict) else None
    if not isinstance(heading, str) or not heading.strip() or not isinstance(rows, list) or not 1 <= len(rows) <= 8:
        raise ValueError("商品详情需要标题及 1–8 行商品字段")
    blocks = {}
    used = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {"key", "label"}:
            raise ValueError("商品详情只接受已公开的商品字段 key 和本地化标签")
        key, label = row["key"], row["label"]
        if (not isinstance(key, str) or not DETAIL_KEY.fullmatch(key) or key in used
                or not isinstance(label, str) or not label.strip()):
            raise ValueError("商品详情字段须为唯一的 factory_details key，且标签不能为空")
        used.add(key)
        blocks[f"detail{index + 1}"] = dict(type="detail", settings=dict(key=key, label=label))
    return dict(type="sf-product-details", settings=dict(heading=heading), blocks=blocks, block_order=list(blocks))


LOCALIZED_SPEC_LABELS = {
    "fr": {
        "dimensions": "Dimensions", "material": "Matériau", "fabric": "Tissu et composition",
        "fit": "Coupe et taille", "finish": "Finition", "weight": "Poids",
        "capacity": "Capacité / Volume", "power": "Puissance et sortie",
        "compatibility": "Compatibilité", "mounting": "Installation",
        "light_control": "Contrôle de la lumière", "key_ingredients": "Ingrédients clés",
        "skin_type": "Type de peau", "usage": "Conseils d'utilisation",
        "age_range": "Recommandé pour", "whats_in_box": "Contenu du colis",
        "care": "Entretien", "warranty": "Garantie et assistance",
    },
    "de": {
        "dimensions": "Abmessungen", "material": "Material", "fabric": "Stoff & Zusammensetzung",
        "fit": "Passform & Größe", "finish": "Oberfläche", "weight": "Gewicht",
        "capacity": "Fassungsvermögen", "power": "Leistung & Ausgang",
        "compatibility": "Kompatibilität", "mounting": "Montage",
        "light_control": "Lichtkontrolle", "key_ingredients": "Hauptinhaltsstoffe",
        "skin_type": "Geeignet für", "usage": "Anwendung",
        "age_range": "Empfohlen für", "whats_in_box": "Lieferumfang",
        "care": "Pflegehinweise", "warranty": "Support & Garantie",
    },
    "pl": {
        "dimensions": "Wymiary", "material": "Materiał", "fabric": "Skład materiału",
        "fit": "Krój i rozmiar", "finish": "Wykończenie", "weight": "Waga",
        "capacity": "Pojemność", "power": "Moc i wyjście",
        "compatibility": "Kompatybilność", "mounting": "Montaż",
        "light_control": "Kontrola światła", "key_ingredients": "Kluczowe składniki",
        "skin_type": "Przeznaczenie", "usage": "Sposób użycia",
        "age_range": "Zalecane dla", "whats_in_box": "Zawartość zestawu",
        "care": "Pielęgnacja", "warranty": "Wsparcie i gwarancja",
    },
    "es": {
        "dimensions": "Dimensiones", "material": "Material", "fabric": "Tejido y composición",
        "fit": "Ajuste y talla", "finish": "Acabado", "weight": "Peso",
        "capacity": "Capacidad / Volumen", "power": "Potencia y salida",
        "compatibility": "Compatibilidad", "mounting": "Instalación",
        "light_control": "Control de luz", "key_ingredients": "Ingredientes clave",
        "skin_type": "Apto para", "usage": "Modo de uso",
        "age_range": "Recomendado para", "whats_in_box": "Contenido de la caja",
        "care": "Cuidado", "warranty": "Soporte y garantía",
    },
    "it": {
        "dimensions": "Dimensioni", "material": "Materiale", "fabric": "Tessuto e composizione",
        "fit": "Vestibilità e taglia", "finish": "Finitura", "weight": "Peso",
        "capacity": "Capacità / Volume", "power": "Potenza e uscita",
        "compatibility": "Compatibilità", "mounting": "Installazione",
        "light_control": "Controllo luce", "key_ingredients": "Ingredienti chiave",
        "skin_type": "Adatto a", "usage": "Modalità d'uso",
        "age_range": "Consigliato per", "whats_in_box": "Contenuto della confezione",
        "care": "Cura e manutenzione", "warranty": "Assistenza e garanzia",
    },
    "nl": {
        "dimensions": "Afmetingen", "material": "Materiaal", "fabric": "Stof & samenstelling",
        "fit": "Pasvorm & maat", "finish": "Afwerking", "weight": "Gewicht",
        "capacity": "Inhoud / Capaciteit", "power": "Vermogen & output",
        "compatibility": "Compatibiliteit", "mounting": "Montage",
        "light_control": "Lichtregulatie", "key_ingredients": "Belangrijkste ingrediënten",
        "skin_type": "Geschikt voor", "usage": "Gebruikswijze",
        "age_range": "Aanbevolen voor", "whats_in_box": "In de doos",
        "care": "Onderhoud", "warranty": "Service & garantie",
    },
}


def _localized_spec_metafield_lines(category, lang):
    """Build localized factory_details metafield mapping lines for PDP Specifications tab across EN/FR/DE/PL."""
    if category:
        pairs = category_profile(category)["spec_metafields"]
    elif lang in LOCALIZED_SPEC_LABELS:
        pairs = list(LOCALIZED_SPEC_LABELS[lang].items())
    else:
        return ""
    loc_map = LOCALIZED_SPEC_LABELS.get(lang, {})
    return "\n".join(f"{k}: {loc_map.get(k, label)}" for k, label in pairs)


def _default_product_tabs(confirmed, visual_system=None, category=None):
    """Build a flagship full-width PDP tabbed info section grounded strictly in confirmed store facts
    and automatically tailored to the store's product category."""
    from .delivery import format_value
    lang = _primary_language(confirmed)
    markets = facts.market_countries(confirmed)
    m = markets[0] if markets else ""
    handling = format_value(confirmed[f"market.{m}.shipping.handling_days"]) if f"market.{m}.shipping.handling_days" in confirmed else ""
    transit = format_value(confirmed[f"market.{m}.shipping.transit_days"]) if f"market.{m}.shipping.transit_days" in confirmed else ""
    h_raw = confirmed.get(f"market.{m}.shipping.handling_days")
    t_raw = confirmed.get(f"market.{m}.shipping.transit_days")
    total_str = ""
    if isinstance(h_raw, list) and len(h_raw) == 2 and isinstance(t_raw, list) and len(t_raw) == 2:
        total_str = f"{h_raw[0] + t_raw[0]}–{h_raw[1] + t_raw[1]}"
    fee = _format_shipping_fee_text(confirmed[f"market.{m}.shipping.fee"], lang) if f"market.{m}.shipping.fee" in confirmed else ""
    window = confirmed.get(f"market.{m}.returns.window_days", "")
    payer = confirmed.get(f"market.{m}.returns.shipping_payer", "")
    refund_time = confirmed.get(f"market.{m}.returns.refund_timeline", "")
    restocking_fee = confirmed.get(f"market.{m}.returns.restocking_fee", "")
    email = confirmed.get("company.support_email", "")

    if lang == "fr":
        t_details, t_specs, t_ship_tab = "Détails du produit", "Caractéristiques", "Livraison & Retours"
        h_ship, l_ship = "Livraison", "Voir la politique de livraison complète"
        h_ret, l_ret = "Retours & Remboursements", "Voir la politique de retour complète"
        ship_p = f"<p>Préparation : {html.escape(handling)} jours ouvrés. Livraison estimée : {html.escape(transit)} jours ouvrés. Frais : {html.escape(fee)}.</p>" if handling and transit else "<p>Consultez notre politique de livraison pour les délais et tarifs confirmés.</p>"
        ret_p = f"<p>Retour possible sous {html.escape(str(window))} jours. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Consultez notre politique de retour pour les modalités complètes.</p>"
        brand_label = "Marque"
    elif lang == "de":
        t_details, t_specs, t_ship_tab = "Produktdetails", "Spezifikationen", "Versand & Rückgabe"
        h_ship, l_ship = "Versand & Lieferzeit", "Vollständige Versandbedingungen lesen"
        h_ret, l_ret = "Rückgabe & Erstattung", "Vollständige Rückgaberichtlinie lesen"
        ship_p = f"<p>Bearbeitung: {html.escape(handling)} Werktage. Lieferzeit: {html.escape(transit)} Werktage. Versandkosten: {html.escape(fee)}.</p>" if handling and transit else "<p>Alle Versandzeiten und -kosten finden Sie in unseren Versandbedingungen.</p>"
        ret_p = f"<p>Rückgabe innerhalb von {html.escape(str(window))} Tagen. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Alle Rückgabebedingungen finden Sie in unserer Rückgaberichtlinie.</p>"
        brand_label = "Marke"
    elif lang == "pl":
        t_details, t_specs, t_ship_tab = "Szczegóły produktu", "Specyfikacja", "Dostawa i zwroty"
        h_ship, l_ship = "Dostawa", "Pełna polityka dostawy"
        h_ret, l_ret = "Zwroty i reklamacje", "Pełna polityka zwrotów"
        ship_p = f"<p>Realizacja: {html.escape(handling)} dni roboczych. Dostawa: {html.escape(transit)} dni roboczych. Koszt: {html.escape(fee)}.</p>" if handling and transit else "<p>Sprawdź szczegóły w naszej polityce dostawy.</p>"
        ret_p = f"<p>Zwrot w ciągu {html.escape(str(window))} dni. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Sprawdź pełne warunki w polityce zwrotów.</p>"
        brand_label = "Marka"
    elif lang == "es":
        t_details, t_specs, t_ship_tab = "Detalles del producto", "Especificaciones", "Envío y devoluciones"
        h_ship, l_ship = "Envío y entrega", "Ver política de envío completa"
        h_ret, l_ret = "Devoluciones y reembolsos", "Ver política de devoluciones"
        ship_p = f"<p>Preparación: {html.escape(handling)} días laborables. Tránsito estimado: {html.escape(transit)} días laborables. Envío estándar: {html.escape(fee)}.</p>" if handling and transit else "<p>Consulte nuestra política de envío para plazos y tarifas.</p>"
        ret_p = f"<p>Devolución en {html.escape(str(window))} días. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Consulte las condiciones completas en nuestra política de devoluciones.</p>"
        brand_label = "Marca"
    elif lang == "it":
        t_details, t_specs, t_ship_tab = "Dettagli prodotto", "Specifiche", "Spedizione e resi"
        h_ship, l_ship = "Spedizione e consegna", "Leggi la politica di spedizione"
        h_ret, l_ret = "Resi e rimborsi", "Leggi la politica di reso"
        ship_p = f"<p>Elaborazione: {html.escape(handling)} giorni lavorativi. Transito stimato: {html.escape(transit)} giorni lavorativi. Costo standard: {html.escape(fee)}.</p>" if handling and transit else "<p>Consulta la nostra politica di spedizione per tempi e tariffe.</p>"
        ret_p = f"<p>Reso entro {html.escape(str(window))} giorni. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Consulta le condizioni complete nella politica di reso.</p>"
        brand_label = "Brand"
    elif lang == "nl":
        t_details, t_specs, t_ship_tab = "Productdetails", "Specificaties", "Verzending & retouren"
        h_ship, l_ship = "Verzending & levering", "Lees het volledige verzendbeleid"
        h_ret, l_ret = "Retouren & terugbetaling", "Lees het volledige retourbeleid"
        ship_p = f"<p>Verwerking: {html.escape(handling)} werkdagen. Geschat transport: {html.escape(transit)} werkdagen. Standaardtarief: {html.escape(fee)}.</p>" if handling and transit else "<p>Bekijk alle levertijden en tarieven in ons verzendbeleid.</p>"
        ret_p = f"<p>Retourneren binnen {html.escape(str(window))} dagen. {html.escape(payer)} {html.escape(refund_time)}</p>" if window else "<p>Bekijk alle voorwaarden in ons retourbeleid.</p>"
        brand_label = "Merk"
    else:
        t_details, t_specs, t_ship_tab = "Product Details", "Specifications", "Shipping & Returns"
        h_ship, l_ship = "Shipping & Delivery", "Read full Shipping Policy"
        h_ret, l_ret = "Returns & Refunds", "Read full Return & Refund Policy"
        total_note = f" ({total_str} business days total)" if total_str else ""
        ship_p = f"<p>Order handling takes {html.escape(handling)} business days, with an estimated {html.escape(transit)} business days in transit{html.escape(total_note)}. Standard shipping fee: {html.escape(fee)}.</p>" if handling and transit else "<p>View full dispatch timelines, carriers, and rates in our Shipping Policy.</p>"
        ret_bits = []
        if window:
            ret_bits.append(f"Request a return within {window} days of delivery.")
        if payer:
            payer_clean = str(payer).strip().rstrip(".") + "."
            ret_bits.append(payer_clean)
        if refund_time:
            rt_clean = str(refund_time).strip().rstrip(".")
            if rt_clean[0].isdigit():
                ret_bits.append(f"Approved refunds are processed within {rt_clean}.")
            else:
                ret_bits.append(f"{rt_clean}.")
        elif email:
            ret_bits.append(f"Contact {email} with your order number to start a return.")
        restock_note = f"Restocking fee: {str(restocking_fee).strip().rstrip('.')}." if restocking_fee else "Restocking fee: No restocking fee ($0)."
        ret_bits.append(restock_note)
        ret_p = f"<p>{html.escape(' '.join(ret_bits))}</p>" if ret_bits else "<p>View full return conditions and refund timing in our Return & Refund Policy.</p>"
        brand_label = "Brand"

    pal = resolve_palette(visual_system) if isinstance(visual_system, dict) and {"paper", "ink", "accent", "on_accent"} <= visual_system.keys() else None
    bg = pal["surface"] if pal else (visual_system or {}).get("paper", "#F5F5F3")
    fg = pal["ink"] if pal else (visual_system or {}).get("ink", "#1e2320")
    mf_lines = _localized_spec_metafield_lines(category, lang)
    blocks = {
        "tab_details": dict(type="description", settings=dict(title=t_details, fallback_body="")),
        "tab_specs": dict(type="specs", settings=dict(title=t_specs, spec_lines="", metafield_keys=mf_lines, show_brand=True, brand_label=brand_label, show_sku=True)),
        "tab_shipping": dict(type="shipping_returns", settings=dict(
            title=t_ship_tab, shipping_heading=h_ship, shipping_body=ship_p, shipping_link_label=l_ship,
            returns_heading=h_ret, returns_body=ret_p, returns_link_label=l_ret,
        )),
    }
    return dict(type="sf-product-tabs", settings=dict(aria_label=t_details, background=bg, foreground=fg),
                blocks=blocks, block_order=list(blocks))


def product_tabs_section(config, confirmed, visual_system=None, category=None):
    if config is True or config is None:
        return _default_product_tabs(confirmed, visual_system, category=category)
    if not isinstance(config, dict):
        raise ValueError("商品详情 Tab 配置格式无效")
    pal = resolve_palette(visual_system) if isinstance(visual_system, dict) and {"paper", "ink", "accent", "on_accent"} <= visual_system.keys() else None
    bg = config.get("background") or (pal["surface"] if pal else (visual_system or {}).get("paper", "#f2ede5"))
    fg = config.get("foreground") or (pal["ink"] if pal else (visual_system or {}).get("ink", "#1e2320"))
    if contrast(bg, fg) < 4.5:
        raise ValueError("商品详情 Tab 区域文字与背景对比度低于 4.5")
    tabs = config.get("tabs")
    if not isinstance(tabs, list) or not 2 <= len(tabs) <= 6:
        raise ValueError("商品详情 Tab 区需提供 2–6 个有效选项卡")
    blocks = {}
    for i, tab in enumerate(tabs):
        if not isinstance(tab, dict) or not str(tab.get("title", "")).strip():
            raise ValueError("每个商品 Tab 都需要标题")
        kind = tab.get("type", "richtext")
        if kind == "description":
            blocks[f"tab{i}"] = dict(type="description", settings=dict(
                title=tab["title"], fallback_body=f"<p>{html.escape(tab.get('fallback_body', ''))}</p>" if tab.get("fallback_body") else ""))
        elif kind == "specs":
            lang = _primary_language(confirmed)
            default_brand = {
                "fr": "Marque", "de": "Marke", "pl": "Marka",
                "es": "Marca", "it": "Brand", "nl": "Merk",
            }.get(lang, "Brand")
            spec_lines = "\n".join(f"{row['label']}: {row['value']}" for row in tab.get("rows", [])
                                   if isinstance(row, dict) and row.get("label") and row.get("value")) if isinstance(tab.get("rows"), list) else str(tab.get("spec_lines", ""))
            mf_lines = "\n".join(f"{row['key']}: {row['label']}" for row in tab.get("metafields", [])
                                 if isinstance(row, dict) and row.get("key") and row.get("label")) if isinstance(tab.get("metafields"), list) else str(tab.get("metafield_keys", ""))
            if not mf_lines.strip():
                mf_lines = _localized_spec_metafield_lines(category, lang)
            blocks[f"tab{i}"] = dict(type="specs", settings=dict(
                title=tab["title"], spec_lines=spec_lines, metafield_keys=mf_lines,
                show_brand=bool(tab.get("show_brand", True)), brand_label=tab.get("brand_label", default_brand),
                show_sku=bool(tab.get("show_sku", True))))
        elif kind == "shipping_returns":
            default_ship = _default_product_tabs(confirmed, visual_system)["blocks"]["tab_shipping"]["settings"]
            blocks[f"tab{i}"] = dict(type="shipping_returns", settings=dict(
                title=tab["title"],
                shipping_heading=tab.get("shipping_heading") or default_ship["shipping_heading"],
                shipping_body=f"<p>{html.escape(tab['shipping_body'])}</p>" if tab.get("shipping_body") else default_ship["shipping_body"],
                shipping_link_label=tab.get("shipping_link_label") or default_ship["shipping_link_label"],
                returns_heading=tab.get("returns_heading") or default_ship["returns_heading"],
                returns_body=f"<p>{html.escape(tab['returns_body'])}</p>" if tab.get("returns_body") else default_ship["returns_body"],
                returns_link_label=tab.get("returns_link_label") or default_ship["returns_link_label"],
            ))
        elif kind == "faq":
            faqs = tab.get("faqs", [])
            if not isinstance(faqs, list) or not 1 <= len(faqs) <= 4:
                raise ValueError("商品 FAQ Tab 需提供 1–4 条问答")
            faq_settings = dict(title=tab["title"])
            for idx, item in enumerate(faqs, start=1):
                faq_settings[f"q{idx}"] = str(item.get("question", "")).strip()
                faq_settings[f"a{idx}"] = f"<p>{html.escape(str(item.get('answer', '')).strip())}</p>"
            blocks[f"tab{i}"] = dict(type="faq", settings=faq_settings)
        elif kind == "richtext":
            body_text = str(tab.get("body", "")).strip()
            body_html = "".join(f"<p>{html.escape(p.strip())}</p>" for p in body_text.split("\n") if p.strip()) if body_text else ""
            settings = dict(title=tab["title"], body=body_html)
            if tab.get("page"):
                if not HANDLE.fullmatch(tab["page"]):
                    raise ValueError("Tab 关联页面 handle 无效")
                settings["page"] = tab["page"]
            blocks[f"tab{i}"] = dict(type="richtext", settings=settings)
        else:
            raise ValueError(f"不支持的商品 Tab 类型：{kind}")
    return dict(type="sf-product-tabs", settings=dict(aria_label=config.get("aria_label", "Product details"),
                                                      background=bg, foreground=fg),
                blocks=blocks, block_order=list(blocks))


def add_product_section(product, key, section, after):
    sections, order = product["sections"], product["order"]
    existing = sections.get(key)
    if existing and existing["type"] != section["type"]:
        raise ValueError(f"商品模板区块 ID {key} 已由店铺使用")
    if key not in order:
        if not existing and len(sections) >= 25:
            raise ValueError("Dawn 商品模板区块已满")
        order.insert(order.index(after) + 1, key)
    if existing and section["type"] == "sf-product-details":
        section["settings"] = existing.get("settings", {}) | section["settings"]
    sections[key] = dict(existing or {}, **section)


def build_product(store, source, options, confirmed, live):
    product = shopify_json(source)
    sections, order = product["sections"], product["order"]
    mains = [key for key, section in sections.items() if section["type"] == "main-product"]
    if len(mains) != 1 or mains[0] not in order:
        raise ValueError("需要恰好一个已排序的 Dawn 主商品区块")
    anchor = mains[0]
    main = sections[anchor]
    if "product_gallery" in options:
        gallery = options["product_gallery"]
        if not isinstance(gallery, str) or gallery not in GALLERIES:
            raise ValueError("请选择 Dawn 商品图库方式")
        main.setdefault("settings", {})["gallery_layout"] = gallery
    main.setdefault("blocks", {})
    main.setdefault("block_order", list(main["blocks"]))
    remove_stock_product_content(product, main)
    product_support(main, options, confirmed)

    # 品牌独立站标准产品页：左 55% 洁净图库 / 右 45% 舒展核心购买区，把冗长详情移至下方全宽多 Tab 卡片区
    use_tabs = options.get("storefront") is True or "product_tabs" in options
    if use_tabs:
        main_settings = main.setdefault("settings", {})
        main_settings["mobile_thumbnails"] = "show"
        media_size = options.get("product_media_size", "medium")
        if media_size in {"small", "medium", "large"}:
            main_settings["media_size"] = media_size
        main_settings.setdefault("constrain_to_viewport", True)
        main_settings.setdefault("media_fit", "contain")
        main_settings.setdefault("enable_sticky_info", True)
        desc_keys = [k for k, blk in list(main["blocks"].items()) if blk.get("type") == "description"]
        for dk in desc_keys:
            del main["blocks"][dk]
            if dk in main["block_order"]:
                main["block_order"].remove(dk)
        tabs_section = product_tabs_section(
            options.get("product_tabs", True), confirmed, options.get("visual_system"),
            category=options.get("category") or (options.get("brief") or {}).get("category"),
        )
        add_product_section(product, "sf_product_tabs", tabs_section, anchor)
        anchor = "sf_product_tabs"

    # Sync Dawn's native related-products grid with store discovery ratio & columns (e.g. 4:5 portrait for apparel, 3 cols for small catalogs)
    discovery = options.get("discovery")
    if isinstance(discovery, dict):
        for sec in sections.values():
            if sec.get("type") == "related-products":
                rel_settings = sec.setdefault("settings", {})
                if discovery.get("image_ratio") in {"adapt", "portrait", "square"}:
                    rel_settings["image_ratio"] = discovery["image_ratio"]
                if isinstance(discovery.get("columns_desktop"), int):
                    rel_settings["columns_desktop"] = max(2, min(discovery["columns_desktop"], 4))
                    rel_settings["products_to_show"] = rel_settings["columns_desktop"]
                if discovery.get("columns_mobile") in {"1", "2"}:
                    rel_settings["columns_mobile"] = discovery["columns_mobile"]
                rel_settings["show_secondary_image"] = True

    if "product_details" in options:
        add_product_section(product, "sf_product_details", product_details(options["product_details"]), anchor)
        anchor = "sf_product_details"
    if options.get("product_story"):
        entry = dict(options["product_story"], role="story")
        if live:
            if not entry.get("scope_evidence"):
                raise ValueError("共用商品文案需要商家确认其适用范围的证据，可改用逐商品详情字段")
            store.evidence(entry["scope_evidence"])
            if entry.get("image") and entry.get("image_rights_ref"):
                store.evidence(entry["image_rights_ref"])
        add_product_section(product, "sf_product", story(entry), anchor)
    return product


def store_announcement(confirmed, lang):
    from .qa import money

    markets = facts.market_countries(confirmed)
    languages = {str(confirmed.get(f"market.{market}.language", lang)).lower().split("-", 1)[0] for market in markets}
    brand = confirmed.get("brand.display_name", "")
    messages = {
        "en": ("Free Standard Shipping", "{days}-Day Returns"),
        "fr": ("Livraison standard offerte", "Retours sous {days} jours"),
        "de": ("Kostenloser Standardversand", "{days} Tage Rückgaberecht"),
        "pl": ("Darmowa dostawa standardowa", "{days} dni na zwrot"),
        "es": ("Envío estándar gratuito", "Devoluciones en {days} días"),
        "it": ("Spedizione standard gratuita", "Resi entro {days} giorni"),
        "nl": ("Gratis standaardverzending", "{days} dagen retourrecht"),
    }
    language = next(iter(languages), "")
    if len(languages) != 1 or language not in messages:
        return brand
    shipping, returns = messages[language]
    fees = [confirmed.get(f"market.{market}.shipping.fee") for market in markets]
    windows = {confirmed.get(f"market.{market}.returns.window_days") for market in markets}
    parts = []
    if all(fee is not None and money(fee)[0] == "0" for fee in fees):
        parts.append(shipping)
    if len(windows) == 1:
        days = windows.pop()
        if type(days) is int and days > 0:
            parts.append(returns.format(days=days))
    return " · ".join(parts) or brand


def build(store, base, blueprint):
    run = store.read("run-state.json")
    base = Path(base).resolve()
    theme_info = next((item for item in shopify_json(base / "config/settings_schema.json") if item.get("name") == "theme_info"), {})
    if theme_info.get("theme_name") != "Dawn" or not (base / "sections/main-product.liquid").is_file():
        raise ValueError("需要下载并备份的 Dawn 基础主题")
    fact_data = store.read("store-facts.json")
    if blueprint["shop_domain"] != store.shop or not state.current(fact_data, "design", blueprint.get("facts_version")):
        raise ValueError("主题蓝图不属于此店铺或当前事实版本")
    if blueprint["mode"] not in {"original", "reference", "owned-clone"}:
        raise ValueError("无效设计模式")
    reference = None
    if blueprint["mode"] != "original":
        reference = store.read(store.evidence(blueprint["reference_spec"]))
        if reference["mode"] != blueprint["mode"]:
            raise ValueError("设计模式与参考规格不一致")
    if blueprint["mode"] == "owned-clone":
        store.evidence(blueprint["rights_ref"])
    for entry in blueprint["home"]:
        if entry.get("image") and entry.get("image_rights_ref") and run["mode"] == "live":
            store.evidence(entry["image_rights_ref"])

    sections = {}
    entries = blueprint["home"]
    if not 2 <= len(entries) <= 12 or sum(entry["role"] == "hero" for entry in entries) != 1 or entries[0]["role"] != "hero":
        raise ValueError("首页需要一个首屏和独立的后续区块")
    if reference:
        entries = align_reference(entries, reference["regions"])
    confirmed = facts.confirmed(fact_data)
    lang = _primary_language(confirmed)
    storefront = blueprint.get("storefront") is True
    if storefront:
        check_home(store, entries)
    for i, entry in enumerate(entries):
        role = entry["role"]
        if role == "hero" and entry.get("section_type", "sf-hero") == "sf-hero" and (
                entry.get("eyebrow") or entry.get("cta_background") or entry.get("trust_note")
                or entry.get("layout") == "full" or entry.get("section_type") == "sf-hero"):
            sections[f"sf{i}"] = hero_section(entry)
        elif role == "value_bar":
            sections[f"sf{i}"] = value_bar_section(entry)
        elif role == "category_grid":
            sections[f"sf{i}"] = category_grid_section(entry, lang=lang)
        elif role == "feature_grid":
            sections[f"sf{i}"] = feature_grid_section(entry)
        elif role == "compare":
            sections[f"sf{i}"] = compare_section(entry)
        elif role == "lookbook":
            sections[f"sf{i}"] = lookbook_section(entry, lang=lang)
        elif role == "faq_guide":
            sections[f"sf{i}"] = faq_guide_section(entry)
        elif role == "newsletter":
            sections[f"sf{i}"] = newsletter_section(entry, lang=lang)
        elif role == "collection":
            handle = entry["collection"]
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", handle):
                raise ValueError("使用已存在的 Shopify 商品系列 handle")
            columns = entry.get("columns", 4)
            if columns not in {2, 3, 4, 5, 6}:
                raise ValueError("商品系列桌面列数应为 2–6")
            sections[f"sf{i}"] = dict(type="featured-collection", settings=dict(
                title=entry["heading"], collection=handle, columns_desktop=columns,
                show_view_all=True, image_ratio=entry.get("image_ratio", "square"),
                show_secondary_image=True, products_to_show=columns, columns_mobile="2"))
        elif role in REGIONS:
            sections[f"sf{i}"] = story(entry)
        else:
            raise ValueError("未知首页区块")

    live = run["mode"] == "live"
    default_template = "templates/product.json"
    default_gallery = blueprint["product_gallery"]
    files = {
        "templates/index.json": dump(dict(sections=sections, order=list(sections))),
        default_template: dump(build_product(store, base / default_template, blueprint, confirmed, live)),
    }
    if storefront:
        files.update(build_footer(base, confirmed, footer_columns=blueprint.get("footer_columns")))
    if "discovery" in blueprint:
        files.update(build_discovery(base, blueprint["discovery"], confirmed=confirmed,
                                     visual_system=blueprint.get("visual_system"),
                                     collection_hero=blueprint.get("collection_hero"),
                                     storefront=storefront))
    alternate_templates = blueprint.get("product_templates", {})
    if not isinstance(alternate_templates, dict):
        raise ValueError("商品备用模板需要按模板后缀配置")
    defaults = {}
    if "product_contact_page" in blueprint:
        defaults["product_contact_page"] = blueprint["product_contact_page"]
    if storefront:
        defaults["storefront"] = True
        if blueprint.get("visual_system"):
            defaults["visual_system"] = blueprint["visual_system"]
    for suffix, options in alternate_templates.items():
        if (not isinstance(suffix, str) or not HANDLE.fullmatch(suffix) or not isinstance(options, dict)
                or options.keys() - {"product_gallery", "product_contact_page", "product_details", "product_story", "product_tabs"}):
            raise ValueError("商品备用模板需要有效后缀及图库、客服入口或详情配置")
        path = f"templates/product.{suffix}.json"
        source = base / path
        if source.with_suffix(".liquid").is_file():
            raise ValueError(f"已有同名 Liquid 商品模板 {suffix}")
        options = defaults | options
        if not source.is_file():
            source = base / default_template
            options.setdefault("product_gallery", default_gallery)
        files[path] = dump(build_product(store, source, options, confirmed, live))
    for path in PATCH_ASSETS:
        files[path] = (ROOT / path).read_text(encoding="utf-8")
    layout_name = "layout/theme.liquid"
    system = blueprint.get("visual_system")
    if system is not None:
        files["assets/sf-brand.css"] = brand_styles(system, strict_canvas=storefront)
        if not (base / layout_name).is_file():
            raise ValueError("品牌规范需要 Dawn 实际主题布局")
    if (base / layout_name).is_file():
        layout = (base / layout_name).read_text(encoding="utf-8")
        if layout.count("</head>") != 1:
            raise ValueError("Dawn 布局没有可安全插入政策样式的唯一 head")
        asset = "assets/sf-policy.css"
        include = "{{ 'sf-policy.css' | asset_url | stylesheet_tag }}"
        if include not in layout:
            layout = layout.replace("</head>", f"  {include}\n  </head>", 1)
        if system is not None:
            brand_include = "{{ 'sf-brand.css' | asset_url | stylesheet_tag }}"
            if brand_include not in layout:
                layout = layout.replace("</head>", f"  {brand_include}\n  </head>", 1)
        files[layout_name] = layout
        files[asset] = (ROOT / asset).read_text(encoding="utf-8")

    # 自动把品牌 Logo、浏览器 Favicon、社交分享图、Shopify 原生品牌字体以及高转化全局主题开关写入 config/settings_data.json
    settings_path = base / "config/settings_data.json"
    brand_assets = blueprint.get("brand_assets") or {}
    favicon_ref = str(blueprint.get("favicon") or brand_assets.get("favicon") or "").strip()
    logo_ref = str(blueprint.get("logo") or brand_assets.get("logo") or "").strip()
    og_ref = str(blueprint.get("social_sharing_image") or brand_assets.get("social_sharing_image") or "").strip()
    if not logo_ref:
        fact_logo = str(confirmed.get("brand.logo_asset") or "").strip()
        if fact_logo.startswith("shopify://shop_images/"):
            logo_ref = fact_logo
    for label, ref in (("favicon", favicon_ref), ("logo", logo_ref), ("social_sharing_image", og_ref)):
        if ref and not SHOP_IMAGE.fullmatch(ref):
            raise ValueError(f"品牌视觉素材 {label} 须先上传至 Shopify Files（shopify://shop_images/...）")
    design_profile = resolve_design_profile(system)
    if settings_path.is_file() and (storefront or favicon_ref or logo_ref or og_ref or design_profile["has_shopify_fonts"]):
        settings_doc = shopify_json(settings_path)
        current = settings_doc.get("current")
        if isinstance(current, dict):
            changed_settings = False
            if favicon_ref:
                current["favicon"] = favicon_ref
                changed_settings = True
            if logo_ref:
                current["logo"] = logo_ref
                if not current.get("logo_width") or int(current.get("logo_width", 0) or 0) < 100:
                    current["logo_width"] = 130
                changed_settings = True
            if og_ref:
                current["share_image"] = og_ref
                changed_settings = True
            if design_profile["shopify_header_font"]:
                current["type_header_font"] = design_profile["shopify_header_font"]
                changed_settings = True
            if design_profile["shopify_body_font"]:
                current["type_body_font"] = design_profile["shopify_body_font"]
                changed_settings = True
            if storefront:
                current["page_width"] = design_profile["page_width"]
                current["cart_type"] = "drawer"
                current["animations_reveal_on_scroll"] = False
                current["spacing_grid_horizontal"] = 28
                current["spacing_grid_vertical"] = 36
                changed_settings = True
            if changed_settings:
                files["config/settings_data.json"] = dump(settings_doc)

    # 按设计原型自动配置 Dawn 原生 Header 页眉布局、粘性页眉、主菜单，并自动替换默认 "Welcome to our store" 公告栏
    header_group_path = base / "sections/header-group.json"
    if header_group_path.is_file() and (storefront or design_profile["explicit_header_layout"]):
        header_doc = shopify_json(header_group_path)
        header_changed = False
        specified_announcement = str(blueprint.get("announcement") or "").strip()
        announcement = specified_announcement or store_announcement(confirmed, lang)
        header_menu_handle = str(blueprint.get("header_menu") or "").strip()
        for sec in (header_doc.get("sections") or {}).values():
            if not isinstance(sec, dict):
                continue
            if sec.get("type") == "header":
                sec_settings = sec.setdefault("settings", {})
                sec_settings["logo_position"] = design_profile["header_layout"]
                if storefront:
                    sec_settings.setdefault("sticky_header_type", "on-scroll-up")
                if header_menu_handle and HANDLE.fullmatch(header_menu_handle):
                    sec_settings["menu"] = header_menu_handle
                header_changed = True
            elif sec.get("type") == "announcement-bar" and storefront:
                for blk in (sec.get("blocks") or {}).values():
                    if isinstance(blk, dict) and blk.get("type") == "announcement":
                        bset = blk.setdefault("settings", {})
                        cur_text = str(bset.get("text") or "").strip()
                        if (run.get("shop_use") == "new_store" or not cur_text
                                or re.search(r"welcome to our store", cur_text, re.I) or specified_announcement):
                            bset["text"] = announcement
                            header_changed = True
        if header_changed:
            files["sections/header-group.json"] = dump(header_doc)

    manifest = dict(
        shop_domain=store.shop,
        facts_version=blueprint["facts_version"],
        base_version=theme_info.get("theme_version"),
        base_dir=str(base.resolve()),
        files=list(files),
        purpose="live_dawn" if run.get("shop_use") == "new_store" else "unpublished_dawn",
        brand_assets_wired=dict(
            logo=bool(logo_ref),
            favicon=bool(favicon_ref),
            social_sharing_image=bool(og_ref),
        ),
    )
    manifest["blueprint_sha256"] = sha256(dump(blueprint).encode()).hexdigest()
    manifest["file_hashes"] = {path: sha256(content.encode()).hexdigest() for path, content in files.items()}
    with store.locked():
        if store.read("store-facts.json")["version"] != fact_data["version"]:
            raise ValueError("生成主题时事实库有新版本，请刷新蓝图")
        for path, content in files.items():
            store.text(f"dawn-patch/{path}", content)
        store.write("design/blueprint.json", blueprint)
        store.write("dawn-patch-manifest.json", manifest)
    return manifest


# CSS stacks use high-craft editorial / modern grotesk / luxury serif pairings without external CDN fonts.
FONT_STACKS = {
    "dawn-heading": "var(--font-heading-family)",
    "dawn-body": "var(--font-body-family)",
    "editorial-serif": '"Iowan Old Style", "Palatino Linotype", "Book Antiqua", Georgia, serif',
    "luxury-didot": '"Didot", "Bodoni MT", "Iowan Old Style", Georgia, serif',
    "modern-grotesk": '"Avenir Next", "Helvetica Neue", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    "geometric-sans": '"Futura", "Avenir Next", "Century Gothic", "Helvetica Neue", sans-serif',
    "warm-humanist": '"Optima", "Gill Sans", "Trebuchet MS", system-ui, sans-serif',
    "humanist-sans": '"Trebuchet MS", system-ui, sans-serif',
    "system-sans": '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
}


ALLOWED_PAGE_WIDTHS = (1200, 1300, 1400, 1500, 1600)
DEFAULT_PAGE_WIDTH = 1400


def resolve_page_width(system=None):
    """Resolve flagship container width in px (Dawn steps 1200..1600, default 1400 modern DTC widescreen)."""
    if not isinstance(system, dict):
        return DEFAULT_PAGE_WIDTH
    if system.get("page_width") in (None, ""):
        arch_key = system.get("archetype")
        if arch_key in DESIGN_ARCHETYPES:
            return DESIGN_ARCHETYPES[arch_key]["page_width"]
        return DEFAULT_PAGE_WIDTH
    raw = system.get("page_width")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError("visual_system.page_width 需为整数 1200 / 1300 / 1400 / 1500 / 1600（默认推荐 1400）")
    width = int(raw)
    if width not in ALLOWED_PAGE_WIDTHS:
        raise ValueError("visual_system.page_width 需为 1200 / 1300 / 1400 / 1500 / 1600（默认推荐 1400）")
    return width


def resolve_design_profile(system=None):
    """Resolve brand archetype, header layout, card skin, eyebrow style, page width & Shopify native fonts."""
    if not isinstance(system, dict):
        return dict(
            archetype="",
            page_width=DEFAULT_PAGE_WIDTH,
            header_layout="middle-left",
            explicit_header_layout=False,
            card_style="elevated",
            eyebrow_style="pill",
            footer_tone="dark",
            button_shape="soft",
            shopify_header_font="",
            shopify_body_font="",
            has_shopify_fonts=False,
        )
    arch_key = str(system.get("archetype") or "").strip()
    if arch_key and arch_key not in DESIGN_ARCHETYPES:
        raise ValueError(f"visual_system.archetype 无效，可选：{', '.join(DESIGN_ARCHETYPES)}")
    arch = DESIGN_ARCHETYPES.get(arch_key, {})

    header_layout = str(system.get("header_layout") or arch.get("header_layout") or "middle-left").strip()
    if header_layout not in ALLOWED_HEADER_LAYOUTS:
        raise ValueError(f"visual_system.header_layout 无效，可选：{', '.join(ALLOWED_HEADER_LAYOUTS)}")

    card_style = str(system.get("card_style") or arch.get("card_style") or "elevated").strip()
    if card_style not in ALLOWED_CARD_STYLES:
        raise ValueError(f"visual_system.card_style 无效，可选：{', '.join(ALLOWED_CARD_STYLES)}")

    eyebrow_style = str(system.get("eyebrow_style") or arch.get("eyebrow_style") or "pill").strip()
    if eyebrow_style not in ALLOWED_EYEBROW_STYLES:
        raise ValueError(f"visual_system.eyebrow_style 无效，可选：{', '.join(ALLOWED_EYEBROW_STYLES)}")

    sh_font = str(system.get("shopify_header_font") or arch.get("shopify_header_font") or "").strip()
    sb_font = str(system.get("shopify_body_font") or arch.get("shopify_body_font") or "").strip()
    for fname, fval in (("shopify_header_font", sh_font), ("shopify_body_font", sb_font)):
        if fval and not SHOPIFY_FONT_HANDLE_RE.fullmatch(fval):
            raise ValueError(f"visual_system.{fname} 格式无效（需为 Shopify 原生字体标识，如 dm_serif_display_n4 / inter_n4）")

    return dict(
        archetype=arch_key,
        page_width=resolve_page_width(system),
        header_layout=header_layout,
        explicit_header_layout=bool(system.get("header_layout") or arch_key),
        card_style=card_style,
        eyebrow_style=eyebrow_style,
        footer_tone=system.get("footer_tone") or arch.get("footer_tone") or "dark",
        button_shape=system.get("button_shape") or arch.get("button_shape") or "soft",
        shopify_header_font=sh_font,
        shopify_body_font=sb_font,
        has_shopify_fonts=bool(sh_font or sb_font),
    )


def _skin_css(card_style, eyebrow_style, ink, accent):
    """Emit genuinely distinct card, eyebrow & surface styling per design archetype."""
    parts = []
    if card_style == "gallery":
        parts.append(
            "/* Archetype Skin: Quiet Luxury Gallery (borderless pure-white editorial cards) */\n"
            ".sf-features__card, .sf-compare__card, .product-grid .card-wrapper .card, .main-blog .article-card-wrapper .card {\n"
            "  border: none !important;\n"
            "  box-shadow: none !important;\n"
            "  border-radius: 0 !important;\n"
            "  background: transparent !important;\n"
            "}\n"
            ".sf-features__card, .sf-compare__card { padding-inline: 0.4rem; }\n"
            ".product-grid .card__media, .collection .card__media, .sf-cat-tile, .sf-lookbook__tile { border-radius: 0.2rem !important; }"
        )
    elif card_style == "bordered":
        parts.append(
            "/* Archetype Skin: Architectural Editorial (crisp hairline frames, sharp geometry) */\n"
            ".sf-features__card, .sf-compare__card, .sf-summary-card, .sf-faq-item, .main-blog .article-card-wrapper .card {\n"
            f"  border: 1px solid color-mix(in srgb, {ink} 18%, transparent) !important;\n"
            "  box-shadow: none !important;\n"
            "  border-radius: 0.2rem !important;\n"
            "}\n"
            ".product-grid .card__media, .collection .card__media, .sf-cat-tile, .sf-lookbook__tile { border-radius: 0.2rem !important; }"
        )
    elif card_style == "gridline":
        parts.append(
            "/* Archetype Skin: Precision Studio (technical silver hairline grid & crisp accent top rule) */\n"
            ".sf-features__card, .sf-compare__card {\n"
            f"  border: 1px solid color-mix(in srgb, {ink} 14%, transparent) !important;\n"
            f"  border-top: 2px solid {accent} !important;\n"
            "  box-shadow: none !important;\n"
            "  border-radius: 0.5rem !important;\n"
            "}"
        )
    elif card_style == "soft":
        parts.append(
            "/* Archetype Skin: Warm Modern Craft (generous friendly corners & soft surface lift) */\n"
            ".sf-features__card, .sf-compare__card, .sf-cat-tile, .sf-lookbook__tile, .product-grid .card__media, .collection .card__media {\n"
            "  border-radius: 1.6rem !important;\n"
            "}"
        )

    if eyebrow_style == "rule":
        parts.append(
            "/* Eyebrow Style: Architectural Rule (zero pill bubble) */\n"
            ".sf-hero__eyebrow {\n"
            "  padding: 0 0 0.5rem !important;\n"
            "  border: none !important;\n"
            "  border-bottom: 1.5px solid currentColor !important;\n"
            "  border-radius: 0 !important;\n"
            "  background: transparent !important;\n"
            "  backdrop-filter: none !important;\n"
            "}\n"
            ".sf-hero__eyebrow-dot { display: none !important; }"
        )
    elif eyebrow_style == "plain":
        parts.append(
            "/* Eyebrow Style: Quiet Luxury Spaced Uppercase Kicker */\n"
            ".sf-hero__eyebrow {\n"
            "  padding: 0 !important;\n"
            "  border: none !important;\n"
            "  border-radius: 0 !important;\n"
            "  background: transparent !important;\n"
            "  backdrop-filter: none !important;\n"
            "  letter-spacing: 0.22em !important;\n"
            "}\n"
            ".sf-hero__eyebrow-dot, .sf-eyebrow::before { display: none !important; }"
        )
    return "\n\n".join(parts)


def brand_styles(system, *, strict_canvas=False):
    if not isinstance(system, dict):
        raise ValueError("蓝图需要视觉规范")
    profile = resolve_design_profile(system)
    page_width = profile["page_width"]
    effective = dict(system)
    effective.setdefault("footer_tone", profile["footer_tone"])
    effective.setdefault("button_shape", profile["button_shape"])
    effective.setdefault("spacing", "generous")
    if profile["shopify_header_font"]:
        effective.setdefault("heading_font", "dawn-heading")
    if profile["shopify_body_font"]:
        effective.setdefault("body_font", "dawn-body")
    try:
        pal = resolve_palette(effective, strict_canvas=strict_canvas)
        heading_key, body_key = effective["heading_font"], effective["body_font"]
        heading, body = FONT_STACKS[heading_key], FONT_STACKS[body_key]
        space = {"compact": "clamp(3rem, 5vw, 6.8rem)", "generous": "clamp(4.8rem, 7.6vw, 10.4rem)"}[effective["spacing"]]
        radius = {"square": "0.2rem", "soft": "0.8rem", "pill": "999px"}[effective["button_shape"]]
    except (KeyError, TypeError) as error:
        raise ValueError("请核对品牌颜色、字体、间距和按钮形状") from error

    # Never emit self-referencing CSS custom properties (--font-heading-family: var(--font-heading-family))
    # when inheriting Dawn's configured Shopify fonts, as CSS cycles make the variable guaranteed-invalid.
    root_font_overrides = []
    if heading_key != "dawn-heading":
        root_font_overrides.append(f"  --font-heading-family: {heading};")
    if body_key != "dawn-body":
        root_font_overrides.append(f"  --font-body-family: {body};")
    root_font_override_css = ("\n" + "\n".join(root_font_overrides)) if root_font_overrides else ""

    paper = pal["paper"]
    surface = pal["surface"]
    dark_surface = pal["dark_surface"]
    on_dark = pal["on_dark"]
    ink = pal["ink"]
    accent = pal["accent"]
    on_accent = pal["on_accent"]
    accent2 = pal["accent_secondary"]
    footer_tone = pal["footer_tone"]

    # Footer palette: default luxury dark anchor, or refined tonal/light surface
    if footer_tone == "dark":
        f_bg, f_fg, f_muted, f_border, f_hover = (
            dark_surface,
            on_dark,
            f"color-mix(in srgb, {on_dark} 76%, transparent)",
            f"color-mix(in srgb, {on_dark} 14%, transparent)",
            accent2,
        )
    elif footer_tone == "tinted":
        f_bg, f_fg, f_muted, f_border, f_hover = (
            surface,
            ink,
            f"color-mix(in srgb, {ink} 78%, transparent)",
            f"color-mix(in srgb, {ink} 12%, transparent)",
            accent,
        )
    else:
        f_bg, f_fg, f_muted, f_border, f_hover = (
            paper,
            ink,
            f"color-mix(in srgb, {ink} 78%, transparent)",
            f"color-mix(in srgb, {ink} 12%, transparent)",
            accent,
        )

    # Flagship editorial canvas: clean solid white/porcelain (zero diagonal stripes or muddy color smudges)
    page_bg_css = paper

    input_radius = "0.8rem" if radius == "999px" else radius
    return f"""/* Shopify Store Factory V4 — World-Class Multi-Tone Brand Design System */
:root {{
  --page-width: {page_width / 10:g}rem;
  --sf-brand-paper: {paper};
  --sf-brand-surface: {surface};
  --sf-brand-dark: {dark_surface};
  --sf-brand-on-dark: {on_dark};
  --sf-brand-ink: {ink};
  --sf-brand-accent: {accent};
  --sf-brand-accent-2: {accent2};
  --sf-brand-on-accent: {on_accent};
  --sf-btn-radius: {radius};
  --buttons-radius: {radius};
  --buttons-radius-outset: {radius};
  --inputs-radius: {input_radius};
  --inputs-radius-outset: {input_radius};
  --sf-font-heading: {heading};
  --sf-font-body: {body};{root_font_override_css}
  --grid-desktop-horizontal-spacing: 28px;
  --grid-desktop-vertical-spacing: 36px;
  --grid-mobile-horizontal-spacing: 14px;
  --grid-mobile-vertical-spacing: 22px;
}}

/* Unified Global Canvas & Typography */
body,
body.gradient {{
  font-family: var(--sf-font-body);
  color: {ink};
  background: {page_bg_css};
  letter-spacing: 0.01em;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}}

.product__description,
.rte,
button,
input,
select,
textarea {{
  font-family: var(--sf-font-body);
}}

h1, h2, .h0, .h1, .h2 {{
  font-family: var(--sf-font-heading);
  font-weight: 500;
  letter-spacing: -0.025em;
  color: {ink};
}}

h3, h4, .h3, .h4 {{
  font-family: var(--sf-font-body);
  font-weight: 600;
  letter-spacing: -0.012em;
}}

/* Refined Top Announcement Bar (Rich Brand Contrast Anchor) */
.utility-bar,
.announcement-bar-section .utility-bar {{
  background: {dark_surface} !important;
  color: {on_dark} !important;
  border-bottom: 1px solid color-mix(in srgb, {on_dark} 10%, transparent);
}}

.utility-bar .announcement-bar__message,
.utility-bar .announcement-bar__message span,
.utility-bar a {{
  color: {on_dark} !important;
  font-family: var(--sf-font-body);
  font-size: 1.2rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}}

/* Glassmorphic Elevated Sticky Header */
.section-header .header-wrapper,
.header-wrapper {{
  background-color: color-mix(in srgb, #ffffff 94%, {paper}) !important;
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid color-mix(in srgb, {ink} 9%, transparent);
}}

.header__menu-item {{
  font-family: var(--sf-font-body);
  font-size: 1.42rem;
  font-weight: 500;
  letter-spacing: 0.02em;
  color: {ink};
}}

.header__menu-item:hover,
.header__active-menu-item {{
  color: {accent};
  text-underline-offset: 0.5rem;
}}

/* Flagship Featured Collection & Collection Grid Sections */
.section-featured-collection .collection,
.collection.page-width {{
  padding-block: clamp(5.2rem, 7vw, 8.4rem);
}}

.collection__title .title {{
  font-family: var(--sf-font-heading);
  font-size: clamp(2.8rem, 3.6vw, 4.2rem);
  font-weight: 500;
  letter-spacing: -0.025em;
  margin-bottom: 1.2rem;
}}

/* Luxury Product Cards (Clean Surface, Consistent Framing, Zero Cramped Serif Clutter) */
.product-grid,
.collection .product-grid {{
  column-gap: 2.8rem;
  row-gap: 3.8rem;
}}

.collection .card-wrapper,
.product-grid .card-wrapper {{
  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}}

.product-grid .card-wrapper:hover,
.collection .card-wrapper:hover {{
  transform: translateY(-4px);
}}

.product-grid .card,
.collection .card {{
  background: transparent;
}}

.product-grid .card__inner,
.collection .card__inner {{
  background-color: #ffffff;
  border: 1px solid color-mix(in srgb, {ink} 8%, transparent);
  border-radius: clamp(0.8rem, 1vw, 1.4rem);
  overflow: hidden;
  box-shadow: 0 6px 22px rgba(15, 20, 22, 0.04);
  transition: box-shadow 0.28s ease, border-color 0.28s ease;
}}

.product-grid .card-wrapper:hover .card__inner,
.collection .card-wrapper:hover .card__inner {{
  border-color: color-mix(in srgb, {accent} 26%, transparent);
  box-shadow: 0 18px 40px rgba(15, 20, 22, 0.1);
}}

.product-grid .card__media,
.collection .card__media {{
  background-color: #ffffff;
  border-radius: clamp(0.8rem, 1vw, 1.4rem);
  overflow: hidden;
}}

.product-grid .card__media img,
.collection .card__media img {{
  transition: transform 0.5s cubic-bezier(0.22, 1, 0.36, 1);
}}

.product-grid .card-wrapper:hover .card__media img,
.collection .card-wrapper:hover .card__media img {{
  transform: scale(1.035);
}}

.product-grid .card__information,
.collection .card__information {{
  padding: 1.6rem 0.4rem 0.6rem;
}}

.product-grid .card__heading,
.collection .card__heading {{
  font-family: var(--sf-font-body);
  font-size: 1.54rem;
  line-height: 1.38;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: {ink};
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}}

.product-grid .card__heading a,
.collection .card__heading a {{
  text-decoration: none;
  color: inherit;
}}

.product-grid .card__heading a:hover,
.collection .card__heading a:hover {{
  color: {accent};
}}

.product-grid .price,
.collection .price {{
  margin-top: 0.65rem;
  font-family: var(--sf-font-body);
  font-size: 1.46rem;
  font-weight: 600;
  color: {accent};
}}

/* Refined Collection Filter & Sort Bar (Facets) */
.facets-wrapper {{
  padding-block: 1.8rem 2.4rem;
  margin-bottom: 1.6rem;
  border-bottom: 1px solid color-mix(in srgb, {ink} 10%, transparent);
}}

.facets__heading,
.facet-filters__label,
.product-count__text {{
  font-family: var(--sf-font-body);
  font-size: 1.36rem;
  color: color-mix(in srgb, {ink} 74%, transparent);
}}

.facets__summary,
.facet-filters__sort,
select.facet-filters__sort {{
  font-family: var(--sf-font-body);
  font-size: 1.38rem;
  font-weight: 500;
  color: {ink};
}}

.facet-filters__sort,
select.facet-filters__sort {{
  -webkit-appearance: none;
  appearance: none;
  background-image: none;
}}

.collection__view-all a.button {{
  border-radius: {radius};
  background-color: transparent;
  color: {ink};
  border: 1px solid color-mix(in srgb, {ink} 32%, transparent);
  min-height: 4.8rem;
  padding-inline: 2.8rem;
  font-family: var(--sf-font-body);
  font-weight: 600;
}}

.collection__view-all a.button:hover {{
  background-color: {accent};
  border-color: {accent};
  color: {on_accent};
}}

/* =========================================================
   Clean Luxury Product Page (PDP) Buy-Box & Gallery
   ========================================================= */
.product__media-list .product__media {{
  border-radius: clamp(0.9rem, 1.1vw, 1.4rem);
  overflow: hidden;
  background-color: #ffffff;
  border: 1px solid color-mix(in srgb, {ink} 8%, transparent);
}}

.thumbnail-list .thumbnail {{
  border-radius: 0.7rem;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, {ink} 12%, transparent);
  background-color: #ffffff;
  transition: border-color 0.2s ease, transform 0.2s ease;
}}

.thumbnail-list .thumbnail[aria-current="true"] {{
  border-color: {accent};
  box-shadow: 0 0 0 1.5px {accent};
}}

.product__info-container > * + * {{
  margin: 1.6rem 0;
}}

.product__info-container .product__text.caption-with-letter-spacing {{
  font-family: var(--sf-font-body);
  font-size: 1.15rem;
  font-weight: 600;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: {accent};
  margin-bottom: 0.6rem;
}}

.product__title {{
  margin-bottom: 0.8rem;
}}

.product__title h1 {{
  font-family: var(--sf-font-heading);
  font-size: clamp(2.2rem, 2.3vw, 2.85rem);
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.022em;
  color: {ink};
}}

.product__info-container .price {{
  padding-bottom: 1.6rem;
  border-bottom: 1px solid color-mix(in srgb, {ink} 10%, transparent);
}}

.product__info-container .price .price-item {{
  font-family: var(--sf-font-body);
  font-size: 2rem;
  font-weight: 600;
  color: {ink};
}}

.product-form__input .form__label {{
  font-family: var(--sf-font-body);
  font-size: 1.28rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: color-mix(in srgb, {ink} 72%, transparent);
  margin-bottom: 0.9rem;
}}

main .product-form__input--pill input[type='radio'] + label,
.product-form__input--pill input[type='radio'] + label {{
  font-family: var(--sf-font-body);
  font-size: 1.38rem;
  font-weight: 500;
  padding: 0.9rem 1.8rem;
  border-radius: {radius};
  border: 1px solid color-mix(in srgb, {ink} 20%, transparent);
  background-color: #ffffff;
  color: {ink};
  transition: border-color 0.18s ease, background-color 0.18s ease, color 0.18s ease;
}}

main .product-form__input--pill input[type='radio'] + label:hover,
.product-form__input--pill input[type='radio'] + label:hover {{
  border-color: {accent};
}}

main .product-form__input--pill input[type='radio']:checked + label,
.product-form__input--pill input[type='radio']:checked + label {{
  background-color: {accent} !important;
  color: {on_accent} !important;
  border-color: {accent} !important;
}}

.product-form__quantity .quantity {{
  border-radius: {radius};
  background-color: #ffffff;
  border: 1px solid color-mix(in srgb, {ink} 20%, transparent);
}}

.product-form__quantity .quantity::after,
.product-form__quantity .quantity::before {{
  border-radius: {radius};
  box-shadow: none;
}}

.product-form .product-form__submit {{
  background-color: {accent};
  color: {on_accent};
  border-radius: {radius};
  min-height: 5.2rem;
  font-family: var(--sf-font-body);
  font-size: 1.52rem;
  font-weight: 600;
  letter-spacing: 0.025em;
  border: 0;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.12);
  transition: transform 0.2s ease, box-shadow 0.2s ease, opacity 0.2s ease;
}}

.product-form .product-form__submit:hover {{
  transform: translateY(-1px);
  box-shadow: 0 14px 28px rgba(0, 0, 0, 0.18);
}}

.product-form .product-form__submit::after,
.product-form .product-form__submit::before {{
  border-radius: {radius};
}}

.shopify-payment-button__button {{
  border-radius: {radius};
  overflow: hidden;
}}

/* Flagship Slide-Out Cart Drawer & Related Products Harmony */
.cart-drawer .drawer__inner {{
  background-color: {paper};
  color: {ink};
  border-inline-start: 1px solid color-mix(in srgb, {ink} 10%, transparent);
}}

.cart-drawer .drawer__header {{
  border-bottom: 1px solid color-mix(in srgb, {ink} 10%, transparent);
}}

.cart-drawer .drawer__heading {{
  font-family: var(--sf-font-heading);
  font-size: 2.2rem;
  font-weight: 500;
  color: {ink};
}}

.cart-drawer .cart__checkout-button {{
  background-color: {accent};
  color: {on_accent};
  border-radius: {radius};
  min-height: 5rem;
  font-family: var(--sf-font-body);
  font-weight: 600;
  letter-spacing: 0.02em;
}}

.related-products {{
  padding-block: clamp(4.8rem, 6.5vw, 7.6rem);
}}

.related-products__heading {{
  font-family: var(--sf-font-heading);
  font-size: clamp(2.4rem, 3vw, 3.4rem);
  font-weight: 500;
  letter-spacing: -0.02em;
  margin-bottom: 2.8rem;
}}

/* Cohesive Native Contact Form & Utility Buttons */
.contact .field__input,
.contact .text-area,
.template-search .field__input {{
  border-radius: {input_radius};
  background-color: #ffffff;
  color: {ink};
  border: 1px solid color-mix(in srgb, {ink} 18%, transparent);
}}

.contact .field::after,
.contact .field::before {{
  border-radius: {input_radius};
  box-shadow: none;
}}

.contact .contact__button .button {{
  background-color: {accent};
  color: {on_accent};
  border-radius: {radius};
  min-height: 4.8rem;
  padding-inline: 3.2rem;
  font-family: var(--sf-font-body);
  font-weight: 600;
  letter-spacing: 0.02em;
}}

.contact .contact__button .button::after,
.contact .contact__button .button::before {{
  border-radius: {radius};
}}

/* Editorial Story & Legacy Details */
.sf-story .sf-story__content {{ padding-block: 0; }}
.sf-story {{ padding-block: {space}; }}
.sf-story .sf-story__link {{ border-radius: {radius}; }}
.sf-story:not(.sf-story--tone-dark) .sf-story__link:first-of-type {{
  background-color: {accent};
  color: {on_accent};
  border-color: {accent};
}}

.sf-product-details__layout {{ color: {ink}; background-color: {surface}; }}
.sf-product-details__heading {{ color: inherit; }}

/* =========================================================
   GMC-Compliant 100% Unified 4-Column Luxury Brand Footer
   (High-specificity selectors defeat section-footer.css loaded in <body>)
   ========================================================= */
footer.footer,
footer.footer.gradient {{
  background: {f_bg} !important;
  color: {f_fg} !important;
  border-top: 1px solid {f_border};
}}

footer.footer .footer__content-top {{
  padding-block: clamp(4.8rem, 6.5vw, 7.2rem) clamp(3.6rem, 5vw, 5.2rem);
}}

footer.footer .footer-block__heading,
footer.footer h2.footer-block__heading,
footer.footer nav h2 {{
  font-family: var(--sf-font-body) !important;
  font-size: 1.24rem !important;
  font-weight: 600 !important;
  letter-spacing: 0.14em !important;
  text-transform: uppercase !important;
  line-height: 1.4 !important;
  color: {f_fg} !important;
  margin: 0 0 1.8rem !important;
}}

footer.footer .footer-block__details-content,
footer.footer .footer-block__details-content p,
footer.footer .footer-block__details-content li,
footer.footer .footer-block__details-content a,
footer.footer .footer-block__details-content .list-menu__item--link,
footer.footer nav li a {{
  font-family: var(--sf-font-body) !important;
  font-size: 1.42rem !important;
  font-weight: 400 !important;
  line-height: 1.75 !important;
  letter-spacing: 0.01em !important;
  color: {f_muted} !important;
  text-decoration: none !important;
  opacity: 1 !important;
}}

footer.footer .footer-block__details-content p {{
  margin: 0 0 0.7rem !important;
}}

footer.footer .footer-block__details-content strong {{
  font-weight: 600;
  color: {f_fg};
}}

footer.footer .footer-block__details-content .list-menu__item--link,
footer.footer nav li a {{
  display: inline-block;
  padding-block: 0.35rem;
  min-height: 3.2rem;
  transition: color 0.18s ease;
}}

footer.footer .footer-block__details-content a:hover,
footer.footer .footer-block__details-content .list-menu__item--link:hover,
footer.footer nav li a:hover {{
  color: {f_hover} !important;
  text-decoration: underline !important;
  text-underline-offset: 0.35rem !important;
}}

footer.footer .footer__content-bottom {{
  border-top: 1px solid {f_border} !important;
  padding-block: 2.4rem 3.2rem;
}}

footer.footer .copyright__content,
footer.footer .copyright__content a {{
  font-family: var(--sf-font-body) !important;
  font-size: 1.24rem !important;
  color: {f_muted} !important;
}}

/* Desktop: native footer accordion renders as normal open column (zero visual change) */
footer.footer .sf-footer-acc__trigger {{
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}}

footer.footer .sf-footer-acc__trigger::-webkit-details-marker {{
  display: none;
}}

footer.footer .sf-footer-acc__icon {{
  display: none;
}}

@media screen and (min-width: 750px) {{
  footer.footer .sf-footer-acc__trigger {{
    pointer-events: none;
    cursor: default;
  }}
}}

@media screen and (max-width: 749px) {{
  .sf-story {{ padding-block: 3.6rem; }}
  .announcement-bar__message {{
    font-size: 1.12rem !important;
    letter-spacing: 0.06em !important;
    padding-inline: 1rem !important;
  }}
  .product-grid,
  .collection .product-grid {{
    column-gap: 1.2rem;
    row-gap: 2.2rem;
  }}
  .product__title h1 {{
    font-size: 2.2rem;
    line-height: 1.22;
  }}
  /* 移动端页脚优化：顶部品牌与地址信息常显（GMC 合规），下方各导航菜单自动折叠为 +/- 手风琴 */
  .footer__blocks-wrapper.grid {{
    display: grid !important;
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
  }}
  .footer__blocks-wrapper.grid > .footer-block:first-child {{
    grid-column: 1 / -1;
    padding-bottom: 2.2rem;
    margin-bottom: 0.4rem !important;
    border-bottom: 1px solid {f_border};
  }}
  .footer__blocks-wrapper .footer-block {{
    width: 100% !important;
    max-width: 100% !important;
    margin: 0 !important;
  }}
  .footer__blocks-wrapper .footer-block--menu {{
    border-bottom: 1px solid {f_border};
  }}
  footer.footer .sf-footer-acc__trigger {{
    cursor: pointer;
    padding-block: 1.65rem;
    min-height: 4.8rem;
  }}
  footer.footer .sf-footer-acc__trigger .footer-block__heading {{
    margin: 0 !important;
  }}
  footer.footer .sf-footer-acc__icon {{
    display: inline-block;
    position: relative;
    width: 1.4rem;
    height: 1.4rem;
    flex: 0 0 1.4rem;
    color: {f_muted};
  }}
  footer.footer .sf-footer-acc__icon::before,
  footer.footer .sf-footer-acc__icon::after {{
    content: "";
    position: absolute;
    left: 50%;
    top: 50%;
    width: 1.3rem;
    height: 1.5px;
    background: currentColor;
    transform: translate(-50%, -50%);
    transition: transform 0.2s ease, opacity 0.2s ease;
  }}
  footer.footer .sf-footer-acc__icon::after {{
    transform: translate(-50%, -50%) rotate(90deg);
  }}
  footer.footer details.sf-footer-acc[open] .sf-footer-acc__icon::after {{
    opacity: 0;
    transform: translate(-50%, -50%) rotate(0deg);
  }}
  footer.footer details.sf-footer-acc .footer-block__details-content {{
    padding-bottom: 1.6rem;
    margin: 0 !important;
  }}
  .footer-block__details-content .list-menu__item--link {{
    min-height: 3.8rem;
    display: inline-flex;
    align-items: center;
  }}
  /* 移动端阅读舒适度、表格防撑破与 iOS 输入框 >=16px 防自动放大 */
  .rte, .shopify-policy__body {{
    font-size: 1.52rem;
    line-height: 1.68;
    overflow-wrap: anywhere;
  }}
  .rte table, .shopify-policy__body table {{
    display: block;
    max-width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }}
  input[type="text"],
  input[type="email"],
  input[type="search"],
  input[type="tel"],
  textarea,
  select {{
    font-size: 16px !important;
  }}
}}
""" + (("\n" + _skin_css(profile["card_style"], profile["eyebrow_style"], ink, accent) + "\n") if _skin_css(profile["card_style"], profile["eyebrow_style"], ink, accent) else "")


def _collection_hero_section(options, confirmed, visual_system):
    lang = _primary_language(confirmed)
    home_label = {
        "fr": "Accueil", "de": "Startseite", "pl": "Strona główna",
        "es": "Inicio", "it": "Home", "nl": "Home",
    }.get(lang, "Home")
    cfg = options if isinstance(options, dict) else {}
    pal = resolve_palette(visual_system) if isinstance(visual_system, dict) and {"paper", "ink", "accent", "on_accent"} <= visual_system.keys() else None
    bg = cfg.get("background") or (pal["surface"] if pal else (visual_system or {}).get("paper", "#efe9df"))
    fg = cfg.get("foreground") or (pal["ink"] if pal else (visual_system or {}).get("ink", "#1d2420"))
    if contrast(bg, fg) < 4.5:
        raise ValueError("分类页头图区文字与背景对比度低于 4.5")
    settings = dict(
        home_label=cfg.get("home_label") or home_label,
        eyebrow=cfg.get("eyebrow") or (confirmed.get("brand.display_name") or ""),
        heading_override=cfg.get("heading_override", ""),
        fallback_description=f"<p>{html.escape(cfg['fallback_description'])}</p>" if cfg.get("fallback_description") else "",
        highlights=cfg.get("highlights", ""),
        show_count=bool(cfg.get("show_count", True)),
        background=bg,
        foreground=fg,
    )
    if cfg.get("image"):
        if not SHOP_IMAGE.fullmatch(cfg["image"]):
            raise ValueError("分类页头图须通过 ImageGen 制作并上传至店铺文件")
        settings["image"] = cfg["image"]
    blocks = {}
    for i, pill in enumerate(cfg.get("pills", []) or []):
        if not isinstance(pill, dict) or not str(pill.get("label", "")).strip() or not pill.get("url"):
            raise ValueError("分类页快捷标签 pills 每项需提供 label 和店铺内 url")
        blocks[f"pill{i}"] = dict(type="pill", settings=dict(label=pill["label"].strip(), link=local_link(pill["url"])))
    if len(blocks) > 8:
        raise ValueError("分类页快捷标签 pills 最多 8 项")
    section = dict(type="sf-collection-hero", settings=settings)
    if blocks:
        section["blocks"] = blocks
        section["block_order"] = list(blocks)
    return section


def build_discovery(base, options, confirmed=None, visual_system=None, collection_hero=None, storefront=False):
    """Edit Dawn's collection and search grids into a flagship branded catalog experience."""
    if not isinstance(options, dict) or set(options) != {"columns_desktop", "columns_mobile", "image_ratio"}:
        raise ValueError("请指定分类与搜索页商品列数、缩略图比例")
    if (type(options["columns_desktop"]) is not int or options["columns_desktop"] not in range(2, 7)
            or options["columns_mobile"] not in {"1", "2"} or options["image_ratio"] not in {"adapt", "portrait", "square"}):
        raise ValueError("分类与搜索页需要 Dawn 支持的网格及缩略图比例")
    files = {}
    for name, native in (("collection", "main-collection-product-grid"), ("search", "main-search")):
        path = f"templates/{name}.json"
        page = shopify_json(base / path)
        grid = [page["sections"][key] for key in page["order"] if page["sections"][key]["type"] == native]
        if len(grid) != 1:
            raise ValueError(f"{name} 模板需要一个当前启用的 Dawn 商品网格")
        grid_settings = grid[0].setdefault("settings", {})
        grid_settings.update(options)
        if name == "search":
            grid_settings["show_secondary_image"] = True
            grid_settings["enable_filtering"] = True
            grid_settings["enable_sorting"] = True
            grid_settings.setdefault("padding_top", 44)
            grid_settings.setdefault("padding_bottom", 60)
        if name == "collection":
            grid_settings["show_secondary_image"] = True
            grid_settings.setdefault("padding_top", 44)
            grid_settings.setdefault("padding_bottom", 60)
            if storefront or collection_hero is not None:
                hero_sec = _collection_hero_section(collection_hero, confirmed or {}, visual_system)
                banner_keys = [k for k in list(page["order"]) if page["sections"].get(k, {}).get("type") == "main-collection-banner"]
                if banner_keys:
                    bkey = banner_keys[0]
                    page["sections"][bkey] = hero_sec
                else:
                    page["sections"]["sf_collection_hero"] = hero_sec
                    page["order"].insert(0, "sf_collection_hero")
        files[path] = dump(page)

    if storefront:
        # 补齐 Dawn 辅助原生模板（cart / 404 / blog / article）的洁净白底与舒展排版，消除裸奔默认页
        for aux_name in ("cart", "404", "blog", "article"):
            aux_path = base / f"templates/{aux_name}.json"
            if not aux_path.is_file():
                continue
            aux_page = shopify_json(aux_path)
            changed = False
            for sec in aux_page.get("sections", {}).values():
                sec_type = sec.get("type", "")
                sec_settings = sec.setdefault("settings", {})
                if sec_type in {"main-cart-items", "main-cart-footer", "main-blog", "main-article"}:
                    if "color_scheme" in sec_settings or sec_type in {"main-cart-items", "main-cart-footer"}:
                        sec_settings["color_scheme"] = "scheme-1"
                    sec_settings["padding_top"] = max(int(sec_settings.get("padding_top", 36) or 36), 40)
                    sec_settings["padding_bottom"] = max(int(sec_settings.get("padding_bottom", 36) or 36), 52)
                    if sec_type == "main-blog":
                        sec_settings["layout"] = "grid"
                        sec_settings["show_image"] = True
                        sec_settings["image_height"] = "medium"
                        sec_settings["show_date"] = True
                        sec_settings["show_author"] = False
                    elif sec_type == "main-article":
                        blocks = sec.get("blocks")
                        if isinstance(blocks, dict):
                            for blk in blocks.values():
                                if not isinstance(blk, dict):
                                    continue
                                btype = blk.get("type", "")
                                bset = blk.setdefault("settings", {})
                                if btype == "featured_image":
                                    bset["image_height"] = "medium"
                                elif btype == "title":
                                    bset["blog_show_date"] = True
                                    bset["blog_show_author"] = False
                            order = sec.get("block_order")
                            if isinstance(order, list) and order:
                                by_type = {blocks[k].get("type"): k for k in order if k in blocks and isinstance(blocks[k], dict)}
                                preferred = [by_type[t] for t in ("title", "featured_image", "content", "share") if t in by_type]
                                rest = [k for k in order if k not in preferred]
                                sec["block_order"] = preferred + rest
                    changed = True
            if changed:
                files[f"templates/{aux_name}.json"] = dump(aux_page)
    return files
