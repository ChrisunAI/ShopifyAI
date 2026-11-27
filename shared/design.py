import html
import json
import re
from hashlib import sha256
from pathlib import Path
from . import facts
from .storage import public_url, dump

ROOT = Path(__file__).resolve().parents[1] / "templates/dawn"
REGIONS = {"hero", "value_bar", "collection", "compare", "story", "guide", "faq_guide", "product"}
LAYOUTS = {"split", "stack", "grid", "image-first", "full"}
SHOP_PATH = re.compile(r"/(?:pages|policies|products|collections|blogs)/[a-z0-9][a-z0-9/-]*\Z")
SHOP_IMAGE = re.compile(r"shopify://shop_images/[\w. ()-]+\Z")
HANDLE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
DETAIL_KEY = re.compile(r"[a-z0-9_-]{2,64}\Z")
GALLERIES = {"stacked", "columns", "thumbnail", "thumbnail_slider"}
VALUE_ICONS = {"none", "shipping", "returns", "quality", "support"}
PATCH_ASSETS = (
    "sections/sf-story.liquid", "assets/sf-story.css",
    "sections/sf-hero.liquid", "sections/sf-value-bar.liquid",
    "sections/sf-compare-grid.liquid", "sections/sf-faq-guide.liquid",
    "sections/sf-collection-hero.liquid", "sections/sf-product-tabs.liquid",
    "assets/sf-sections.css",
    "sections/sf-product-details.liquid", "snippets/sf-product-support.liquid",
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


def contrast(one, other):
    def luminance(color):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("颜色使用六位十六进制")
        vals = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        normalized = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
        return sum(v * weight for v, weight in zip(normalized, (0.2126, 0.7152, 0.0722)))
    low, high = sorted([luminance(one), luminance(other)])
    return (high + 0.05) / (low + 0.05)


def propose_designs(store, payload):
    """Validate and save 2–3 structured visual design options (with module breakdown & ImageGen banner plan)
    for employee selection before any Dawn theme code is edited."""
    fact_data = store.read("store-facts.json")
    if payload.get("shop_domain") != store.shop or payload.get("facts_version") != fact_data["version"]:
        raise ValueError("设计提案不属于当前店铺或事实版本")
    options = payload.get("options")
    if not isinstance(options, list) or not 2 <= len(options) <= 3:
        raise ValueError("请提供 2–3 套有明显差异的网站视觉设计方案供员工选择")
    seen_ids = set()
    cleaned = []
    for index, option in enumerate(options, start=1):
        if not isinstance(option, dict):
            raise ValueError("每个设计方案须为结构化对象")
        opt_id = str(option.get("id") or f"option-{index}").strip()
        if not opt_id or opt_id in seen_ids:
            raise ValueError("设计方案编号重复或为空")
        seen_ids.add(opt_id)
        for key in ("name", "style_summary", "typography", "logo_concept"):
            if not isinstance(option.get(key), str) or not option[key].strip():
                raise ValueError(f"设计方案 {opt_id} 缺少 {key}")
        palette = option.get("palette")
        if not isinstance(palette, dict) or not {"paper", "ink", "accent", "on_accent"} <= palette.keys():
            raise ValueError(f"设计方案 {opt_id} 缺少完整品牌配色")
        if contrast(palette["paper"], palette["ink"]) < 4.5 or contrast(palette["accent"], palette["on_accent"]) < 4.5:
            raise ValueError(f"设计方案 {opt_id} 配色对比度低于 4.5")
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
            store.evidence(option["preview_image"])
        cleaned.append(dict(option, id=opt_id))
    record = dict(shop_domain=store.shop, facts_version=fact_data["version"],
                  dawn_detected=bool(payload.get("dawn_detected", True)),
                  options=cleaned)
    store.write("design/proposals.json", record)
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
    settings = dict(
        layout=layout,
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
    if any(k in text for k in ("ship", "deliver", "livraison", "versand", "wysyłk")):
        return "shipping"
    if any(k in text for k in ("return", "refund", "retour", "rückgabe", "zwrot")):
        return "returns"
    if any(k in text for k in ("support", "contact", "help", "service", "kontakt")):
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
    settings = dict(eyebrow=entry.get("eyebrow", ""), heading=entry["heading"], layout=layout,
                    background=bg, foreground=ink,
                    body=f"<p>{html.escape(entry.get('body', ''))}</p>" if entry.get("body") else "",
                    is_hero=entry["role"] == "hero")
    if image:
        settings["image"] = image
    return dict(type="sf-story", settings=settings, blocks=blocks, block_order=list(blocks))


def check_home(store, entries):
    hero = entries[0]
    if not any(entry["role"] in {"guide", "faq_guide"} and entry.get("body", "").strip() for entry in entries[1:]):
        raise ValueError("首页需有解决本类目实际问题的选购指南")
    shopping_paths = {f"/collections/{entry['collection']}" for entry in entries[1:]
                      if entry["role"] == "collection" and entry.get("collection")}
    shopping_paths.update(link["url"] for entry in entries[1:] if entry["role"] == "product"
                          for link in entry.get("links", []) if link["url"].startswith("/products/"))
    shopping_paths.update(card["url"] for entry in entries[1:] if entry["role"] == "compare"
                          for card in entry.get("cards", []) if card.get("url", "").startswith(("/products/", "/collections/")))
    shopping_paths.update(f"/products/{card['product']}" for entry in entries[1:] if entry["role"] == "compare"
                          for card in entry.get("cards", []) if card.get("product"))
    links = hero.get("links", [])
    if not hero.get("image") or not links or links[0]["url"] not in shopping_paths:
        raise ValueError("首屏需要实物或 ImageGen 定制图，主按钮指向首页实际展示的商品或系列")
    if hero.get("image_rights_ref"):
        store.evidence(hero["image_rights_ref"])
    for entry in entries:
        if not entry.get("scope_evidence"):
            raise ValueError("首页各模块需要事实、实际商品或导航依据")
        store.evidence(entry["scope_evidence"])


def _primary_language(confirmed):
    markets = facts.market_countries(confirmed)
    lang = str(confirmed.get("shop.language") or (confirmed.get(f"market.{markets[0]}.language") if markets else "en")).lower()
    return lang.split("-", 1)[0]


def _footer_contact_labels(lang):
    if lang == "fr":
        return "Exploité par", "E-mail", "Téléphone", "Adresse", "Contact & Informations"
    if lang == "de":
        return "Betrieben von", "E-Mail", "Telefon", "Adresse", "Kontakt & Impressum"
    if lang == "pl":
        return "Operatorem sklepu jest", "E-mail", "Telefon", "Adres", "Kontakt i dane firmy"
    return "Operated by", "Email", "Phone", "Address", "Contact & Business Info"


def build_footer(base, confirmed):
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
    # 放在页脚第一列，与 Shop / Customer Care / Company & Legal 并列同排（位于版权栏和支付图标上方）
    block_order = [contact_block_key] + [key for key in block_order if key != contact_block_key]
    footer_sec["block_order"] = block_order

    section = "sections/sf-footer-contact.liquid"
    return {"sections/footer-group.json": dump(group), section: (ROOT / section).read_text(encoding="utf-8")}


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


def _default_product_tabs(confirmed, visual_system=None):
    """Build a flagship full-width PDP tabbed info section grounded strictly in confirmed store facts."""
    from .delivery import format_value
    lang = _primary_language(confirmed)
    markets = facts.market_countries(confirmed)
    m = markets[0] if markets else ""
    handling = format_value(confirmed[f"market.{m}.shipping.handling_days"]) if f"market.{m}.shipping.handling_days" in confirmed else ""
    transit = format_value(confirmed[f"market.{m}.shipping.transit_days"]) if f"market.{m}.shipping.transit_days" in confirmed else ""
    fee = format_value(confirmed[f"market.{m}.shipping.fee"]) if f"market.{m}.shipping.fee" in confirmed else ""
    window = confirmed.get(f"market.{m}.returns.window_days", "")
    payer = confirmed.get(f"market.{m}.returns.shipping_payer", "")
    refund_time = confirmed.get(f"market.{m}.returns.refund_timeline", "")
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
    else:
        t_details, t_specs, t_ship_tab = "Product Details", "Specifications", "Shipping & Returns"
        h_ship, l_ship = "Shipping & Delivery", "Read full Shipping Policy"
        h_ret, l_ret = "Returns & Refunds", "Read full Return & Refund Policy"
        ship_p = f"<p>Order handling takes {html.escape(handling)} business days, with an estimated {html.escape(transit)} business days in transit. Standard shipping fee: {html.escape(fee)}.</p>" if handling and transit else "<p>View full dispatch timelines, carriers, and rates in our Shipping Policy.</p>"
        ret_bits = []
        if window:
            ret_bits.append(f"Request a return within {window} days of delivery.")
        if payer:
            ret_bits.append(str(payer))
        if refund_time:
            ret_bits.append(str(refund_time))
        elif email:
            ret_bits.append(f"Contact {email} with your order number to start a return.")
        ret_p = f"<p>{html.escape(' '.join(ret_bits))}</p>" if ret_bits else "<p>View full return conditions and refund timing in our Return & Refund Policy.</p>"
        brand_label = "Brand"

    bg = (visual_system or {}).get("paper", "#faf8f3")
    fg = (visual_system or {}).get("ink", "#1e2320")
    blocks = {
        "tab_details": dict(type="description", settings=dict(title=t_details, fallback_body="")),
        "tab_specs": dict(type="specs", settings=dict(title=t_specs, spec_lines="", metafield_keys="", show_brand=True, brand_label=brand_label, show_sku=True)),
        "tab_shipping": dict(type="shipping_returns", settings=dict(
            title=t_ship_tab, shipping_heading=h_ship, shipping_body=ship_p, shipping_link_label=l_ship,
            returns_heading=h_ret, returns_body=ret_p, returns_link_label=l_ret,
        )),
    }
    return dict(type="sf-product-tabs", settings=dict(aria_label=t_details, background=bg, foreground=fg),
                blocks=blocks, block_order=list(blocks))


def product_tabs_section(config, confirmed, visual_system=None):
    if config is True or config is None:
        return _default_product_tabs(confirmed, visual_system)
    if not isinstance(config, dict):
        raise ValueError("商品详情 Tab 配置格式无效")
    bg = config.get("background") or (visual_system or {}).get("paper", "#faf8f3")
    fg = config.get("foreground") or (visual_system or {}).get("ink", "#1e2320")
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
            spec_lines = "\n".join(f"{row['label']}: {row['value']}" for row in tab.get("rows", [])
                                   if isinstance(row, dict) and row.get("label") and row.get("value")) if isinstance(tab.get("rows"), list) else str(tab.get("spec_lines", ""))
            mf_lines = "\n".join(f"{row['key']}: {row['label']}" for row in tab.get("metafields", [])
                                 if isinstance(row, dict) and row.get("key") and row.get("label")) if isinstance(tab.get("metafields"), list) else str(tab.get("metafield_keys", ""))
            blocks[f"tab{i}"] = dict(type="specs", settings=dict(
                title=tab["title"], spec_lines=spec_lines, metafield_keys=mf_lines,
                show_brand=bool(tab.get("show_brand", True)), brand_label=tab.get("brand_label", "Brand"),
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

    # 品牌独立站标准产品页：顶部右侧仅保留核心购买信息，把冗长详情移至下方全宽多 Tab 信息区
    use_tabs = options.get("storefront") is True or "product_tabs" in options
    if use_tabs:
        main.setdefault("settings", {}).setdefault("mobile_thumbnails", "show")
        desc_keys = [k for k, blk in list(main["blocks"].items()) if blk.get("type") == "description"]
        for dk in desc_keys:
            del main["blocks"][dk]
            if dk in main["block_order"]:
                main["block_order"].remove(dk)
        tabs_section = product_tabs_section(options.get("product_tabs", True), confirmed, options.get("visual_system"))
        add_product_section(product, "sf_product_tabs", tabs_section, anchor)
        anchor = "sf_product_tabs"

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


def build(store, base, blueprint):
    run = store.read("run-state.json")
    base = Path(base).resolve()
    theme_info = next((item for item in shopify_json(base / "config/settings_schema.json") if item.get("name") == "theme_info"), {})
    if theme_info.get("theme_name") != "Dawn" or not (base / "sections/main-product.liquid").is_file():
        raise ValueError("需要下载并备份的 Dawn 基础主题")
    fact_data = store.read("store-facts.json")
    if blueprint["shop_domain"] != store.shop or blueprint["facts_version"] != fact_data["version"]:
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
        elif role == "compare":
            sections[f"sf{i}"] = compare_section(entry)
        elif role == "faq_guide":
            sections[f"sf{i}"] = faq_guide_section(entry)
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

    confirmed = facts.confirmed(fact_data)
    live = run["mode"] == "live"
    default_template = "templates/product.json"
    default_gallery = blueprint["product_gallery"]
    files = {
        "templates/index.json": dump(dict(sections=sections, order=list(sections))),
        default_template: dump(build_product(store, base / default_template, blueprint, confirmed, live)),
    }
    if storefront:
        files.update(build_footer(base, confirmed))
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
        files["assets/sf-brand.css"] = brand_styles(system)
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
    manifest = dict(shop_domain=store.shop, facts_version=blueprint["facts_version"],
                    base_version=theme_info.get("theme_version"), files=list(files), purpose="unpublished_dawn")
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


# CSS stacks use high-craft editorial / modern grotesk / serif pairings without external CDN fonts.
FONT_STACKS = {
    "dawn-heading": "var(--font-heading-family)",
    "dawn-body": "var(--font-body-family)",
    "editorial-serif": '"Iowan Old Style", "Palatino Linotype", Georgia, "Times New Roman", serif',
    "modern-grotesk": '"Avenir Next", "Helvetica Neue", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    "warm-humanist": '"Optima", "Gill Sans", "Trebuchet MS", system-ui, sans-serif',
    "humanist-sans": '"Trebuchet MS", system-ui, sans-serif',
    "system-sans": '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
}


def brand_styles(system):
    if not isinstance(system, dict):
        raise ValueError("蓝图需要视觉规范")
    try:
        paper, ink, accent, on_accent = [system[key] for key in ("paper", "ink", "accent", "on_accent")]
        heading, body = [FONT_STACKS[system[key]] for key in ("heading_font", "body_font")]
        space = {"compact": "clamp(2.4rem, 4.5vw, 6.4rem)", "generous": "clamp(3.6rem, 7vw, 10rem)"}[system["spacing"]]
        radius = {"square": "0.2rem", "soft": "0.8rem", "pill": "999px"}[system["button_shape"]]
        if contrast(paper, ink) < 4.5 or contrast(accent, on_accent) < 4.5:
            raise ValueError("品牌规范的文字与底色对比度低于 4.5")
    except (KeyError, TypeError) as error:
        raise ValueError("请核对品牌颜色、字体、间距和按钮形状") from error
    return f"""/* Selected storefront typography, flagship brand palette tokens, cards, PDP & compliant footer */
:root {{
  --sf-brand-paper: {paper};
  --sf-brand-ink: {ink};
  --sf-brand-accent: {accent};
  --sf-brand-on-accent: {on_accent};
  --sf-btn-radius: {radius};
}}

body, .product__description, .rte {{
  font-family: {body};
  color: {ink};
}}

h1, h2, h3, .h0, .h1, .h2, .card__heading, .footer-block__heading {{
  font-family: {heading};
  letter-spacing: -0.02em;
}}

/* Refined Header & Navigation */
.header-wrapper {{
  border-bottom: 1px solid rgba(20, 28, 24, 0.08);
  background-color: #ffffff;
}}

.header__menu-item {{
  font-size: 1.45rem;
  font-weight: 500;
  letter-spacing: 0.01em;
}}

/* Flagship Product Cards (Homepage Featured Collection & Collection Grid) */
.collection .card-wrapper,
.product-grid .card-wrapper {{
  transition: transform 0.24s ease;
}}

.product-grid .card-wrapper:hover,
.collection .card-wrapper:hover {{
  transform: translateY(-3px);
}}

.product-grid .card__media,
.collection .card__media {{
  background-color: {paper};
  border-radius: clamp(0.6rem, 0.8vw, 1.2rem);
  overflow: hidden;
}}

.product-grid .card__heading,
.collection .card__heading {{
  font-size: 1.62rem;
  line-height: 1.32;
  font-weight: 600;
}}

.product-grid .card__information,
.collection .card__information {{
  padding-block: 1.6rem 1.2rem;
}}

.product-grid .price,
.collection .price {{
  font-size: 1.52rem;
  font-weight: 600;
  color: {accent};
}}

/* Refined Product Page Top Buy Box */
.product__media-list .product__media {{
  border-radius: clamp(0.6rem, 1vw, 1.2rem);
  overflow: hidden;
  background-color: {paper};
}}

.product__title h1 {{
  font-size: clamp(2.6rem, 3vw, 3.6rem);
  line-height: 1.15;
}}

.product-form .product-form__submit {{
  background-color: {accent};
  color: {on_accent};
  border-radius: {radius};
  min-height: 5.2rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  border: 0;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.1);
}}

.product-form .product-form__submit::after,
.product-form .product-form__submit::before {{
  border-radius: {radius};
}}

.product-form__input--pill input[type='radio']:checked + label {{
  background-color: {accent};
  color: {on_accent};
  border-color: {accent};
}}

/* Editorial Story & Legacy Details */
.sf-story .sf-story__content {{ padding-block: 0; }}
.sf-story {{ padding-block: {space}; }}
.sf-story .sf-story__link {{ border-radius: {radius}; }}
.sf-story .sf-story__link:first-of-type {{
  background-color: {accent};
  color: {on_accent};
  border-color: {accent};
}}

.sf-product-details__layout {{ color: {ink}; background-color: {paper}; }}
.sf-product-details__heading {{ color: inherit; }}

/* GMC-Compliant Cohesive Brand Footer (No Raw Blue Links, Clean 4-Column Alignment) */
.footer {{
  background-color: {paper};
  color: {ink};
  border-top: 1px solid rgba(20, 28, 24, 0.1);
}}

.footer-block__heading {{
  font-size: 1.55rem;
  font-weight: 600;
  color: {ink};
  margin-bottom: 1.6rem;
}}

.footer-block__details-content,
.footer-block__details-content p {{
  font-size: 1.42rem;
  line-height: 1.7;
  color: {ink};
  opacity: 0.88;
  margin: 0 0 0.7rem;
}}

.footer-block__details-content a,
.footer .list-menu__item--link {{
  color: {ink};
  text-decoration: none;
  text-underline-offset: 0.3rem;
}}

.footer-block__details-content a:hover,
.footer .list-menu__item--link:hover {{
  color: {accent};
  text-decoration: underline;
}}

.footer__content-bottom {{
  border-top: 1px solid rgba(20, 28, 24, 0.1);
  padding-top: 2.4rem;
}}

@media screen and (max-width: 749px) {{
  .sf-story {{ padding-block: 3.6rem; }}
}}
"""


def _collection_hero_section(options, confirmed, visual_system):
    lang = _primary_language(confirmed)
    home_label = {"fr": "Accueil", "de": "Startseite", "pl": "Strona główna"}.get(lang, "Home")
    cfg = options if isinstance(options, dict) else {}
    bg = cfg.get("background") or (visual_system or {}).get("paper", "#f5f3ee")
    fg = cfg.get("foreground") or (visual_system or {}).get("ink", "#1d2420")
    if contrast(bg, fg) < 4.5:
        raise ValueError("分类页头图区文字与背景对比度低于 4.5")
    settings = dict(
        home_label=cfg.get("home_label") or home_label,
        eyebrow=cfg.get("eyebrow") or (confirmed.get("brand.display_name") or ""),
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
    return dict(type="sf-collection-hero", settings=settings)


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
    return files
