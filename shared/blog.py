"""High-value editorial blog quality validator for Shopify Store Factory.

Enforces:
- Clean canonical blog handle `/blogs/blog` (rejects legacy `/blogs/news` & `/blogs/journal`)
- 3-5 distinct editorial guides per store
- 1,000-2,000 words per article for Western languages (1,500+ chars for CJK)
- Rich buyer-value structure (4+ H2 sections, actionable lists/steps/tables, concrete specs/numbers,
  and 1-3 natural internal links to real store products/collections)
- Zero AI clichés, zero hollow filler, zero placeholders, zero CJK/competitor/backend entity leaks
"""
from html import unescape
import re

from . import audit, facts
from .storage import now

DEFAULT_BLOG_HANDLE = "blog"
LEGACY_BLOG_HANDLES = {"news", "journal"}
MIN_ARTICLE_COUNT = 3
MAX_ARTICLE_COUNT = 5
MIN_WORDS_WESTERN = 1000
RECOMMENDED_MAX_WORDS_WESTERN = 2000
MIN_CHARS_CJK = 1500
MIN_H2_COUNT = 4

HANDLE_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
SCRIPT_STYLE_RE = re.compile(r"<(?:script|style)[^>]*>.*?</(?:script|style)>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
H2_RE = re.compile(r"<h2\b[^>]*>(.*?)</h2>", re.I | re.S)
LI_RE = re.compile(r"<li\b[^>]*>", re.I)
OL_RE = re.compile(r"<ol\b[^>]*>", re.I)
UL_RE = re.compile(r"<ul\b[^>]*>", re.I)
TABLE_RE = re.compile(r"<table\b[^>]*>", re.I)
DEAD_LINK_RE = re.compile(r'href\s*=\s*["\']\s*(?:#|javascript:[^"\']*)?\s*["\']', re.I)
INTERNAL_SHOP_LINK_RE = re.compile(
    r'href\s*=\s*["\'](?:https?://[^"\']+)?/(?:[a-z]{2}(?:-[a-z]{2,4})?/)?(?:products|collections)/[a-z0-9][a-z0-9/_-]*',
    re.I,
)
WORD_RE = re.compile(r"[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+(?:['’-][A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+)*")
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")

PLACEHOLDER_RE = re.compile(
    r"lorem ipsum|talk about your brand|example product title|your store name|"
    r"example@example\.com|123 main st|555-555-5555|\{\{[^}]{1,60}\}\}|\{%[^%]{1,60}%\}|"
    r"\[(?:insert|your|add|company|store|product|link)[^\]]*\]|\b(?:TODO|TBD)\b",
    re.I,
)
BANNED_CLAIM_RE = re.compile(
    r"\b(?:miracle cure|100%\s+guaranteed\s+cure|clinically proven to cure|fda[- ]approved cure)\b",
    re.I,
)
AI_CLICHE_RE = re.compile(
    r"\b(?:"
    # English AI filler / clichés
    r"in today'?s fast-paced world|"
    r"in today'?s busy world|"
    r"in a world where|"
    r"unlock the power of|"
    r"elevate your [a-z0-9 -]{1,28} (?:experience|space|routine|lifestyle|home|style)|"
    r"look no further|"
    r"delve into|"
    r"game-?changer|"
    r"revolutionize your|"
    r"in conclusion,|"
    r"to sum up,|"
    r"ultimately,\s+choosing the right|"
    r"seamlessly blends?|"
    r"testament to|"
    r"tapestry of|"
    r"navigate the world of|"
    r"let'?s dive (?:right )?in|"
    r"without further ado|"
    r"it is important to note that|"
    r"it'?s worth noting that|"
    r"stands out as a|"
    r"whether you'?re a [a-z0-9 -]{2,32} or a [a-z0-9 -]{2,32}|"
    # French
    r"dans le monde (?:d'aujourd'hui|effr[ée]n[ée])|"
    r"ne cherchez plus|"
    r"en conclusion,|"
    r"plongeons dans|"
    r"il est important de noter que|"
    # German
    r"in der heutigen schnelllebigen welt|"
    r"suchen sie nicht weiter|"
    r"zusammenfassend l[äa]sst sich sagen|"
    r"tauchen wir ein|"
    r"es ist wichtig zu beachten|"
    # Polish
    r"w dzisiejszym szybkim [śs]wiecie|"
    r"nie szukaj dalej|"
    r"podsumowuj[ąa]c,|"
    # Spanish
    r"en el mundo acelerado de hoy|"
    r"no busques m[áa]s|"
    r"en conclusi[óo]n,|"
    # Italian
    r"nel mondo frenetico di oggi|"
    r"non cercare oltre|"
    r"in conclusione,|"
    # Dutch
    r"in de snelle wereld van vandaag|"
    r"zoek niet verder|"
    r"concluderend,"
    r")\b",
    re.I,
)


def strip_html(body_html):
    cleaned = SCRIPT_STYLE_RE.sub(" ", str(body_html or ""))
    cleaned = TAG_RE.sub(" ", cleaned)
    cleaned = unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def is_cjk_language(language):
    lang = str(language or "en").lower().split("-", 1)[0]
    return lang in {"zh", "ja", "ko"}


def count_length(text, language="en"):
    if is_cjk_language(language):
        chars = len(re.sub(r"\s+", "", text))
        return chars, "chars", MIN_CHARS_CJK
    words = len(WORD_RE.findall(text))
    return words, "words", MIN_WORDS_WESTERN


def _norm_heading(raw_html):
    return re.sub(r"\s+", " ", strip_html(raw_html)).strip().casefold()


def validate_article(article, *, language="en", blog_handle=DEFAULT_BLOG_HANDLE, forbidden_terms=(), index=1):
    """Validate one blog article against high-value editorial standards and return metrics/errors/warnings."""
    errors = []
    warnings = []
    label = f"第 {index} 篇博文"
    if not isinstance(article, dict):
        return {"index": index, "passed": False, "errors": [f"{label} 格式必须为对象"], "warnings": []}

    art_blog_handle = str(article.get("blog_handle") or blog_handle or "").strip().lower()
    if art_blog_handle in LEGACY_BLOG_HANDLES or art_blog_handle != DEFAULT_BLOG_HANDLE:
        errors.append(
            f"{label} 的 blog_handle 为 '{art_blog_handle}'，必须统一设为 'blog'（最终路径 /blogs/blog，禁止沿用 /blogs/news 或 /blogs/journal）"
        )

    title = str(article.get("title") or "").strip()
    handle = str(article.get("handle") or "").strip()
    excerpt = str(article.get("excerpt") or "").strip()
    seo_title = str(article.get("seo_title") or "").strip()
    seo_description = str(article.get("seo_description") or "").strip()
    body_html = str(article.get("body_html") or "").strip()
    cjk_lang = is_cjk_language(language)

    if not title or len(title) < 12:
        errors.append(f"{label} 缺少有效标题（至少 12 字符）")
    elif len(title) > 120:
        warnings.append(f"{label} 标题偏长（{len(title)} 字符），建议控制在 80 字符以内")

    if not handle or not HANDLE_RE.fullmatch(handle):
        errors.append(f"{label} 的 handle '{handle}' 无效，需使用英文小写连字符 slug（如 how-to-measure-window-for-blackout-shades）")

    if not excerpt or len(excerpt) < 40:
        errors.append(f"{label} 缺少有效的 Excerpt 摘要（至少 40 字符）")
    elif len(excerpt) > 340:
        warnings.append(f"{label} 的 Excerpt 偏长（{len(excerpt)} 字符），建议控制在 120–240 字符")

    if not seo_title:
        errors.append(f"{label} 缺少 SEO Title")
    elif len(seo_title) > 75:
        warnings.append(f"{label} 的 SEO Title 偏长（{len(seo_title)} 字符），建议 ≤ 70 字符")

    if not seo_description or len(seo_description) < 60:
        errors.append(f"{label} 缺少充实的 SEO Meta Description（至少 60 字符）")
    elif len(seo_description) > 175:
        warnings.append(f"{label} 的 SEO Meta Description 偏长（{len(seo_description)} 字符），建议 120–160 字符")

    if article.get("visible") is False or article.get("published") is False:
        errors.append(f"{label} 当前标记为隐藏/未发布（Hidden），必须显式设为 Visible 公开发布")

    if not str(article.get("cover_image") or "").strip():
        warnings.append(f"{label} 未登记封面图路径（cover_image），发布前请确认已配 1 张 ImageGen 原创无字场景封面图")

    plain_body = strip_html(body_html)
    count, unit, minimum = count_length(plain_body, language)
    if count < minimum:
        unit_zh = "字" if unit == "chars" else "词"
        errors.append(
            f"{label}（{title or handle}）正文过短：当前仅 {count} {unit_zh}，未达到高质量长文最低标准（至少 {minimum} {unit_zh}，推荐 1,000–2,000 词）"
        )
    elif unit == "words" and count > 2600:
        warnings.append(f"{label} 正文达到 {count} 词，略超 1,000–2,000 词推荐区间，可确认阅读节奏是否紧凑")

    h2_raw = H2_RE.findall(body_html)
    h2_headings = [_norm_heading(h) for h in h2_raw if _norm_heading(h)]
    if len(h2_headings) < MIN_H2_COUNT:
        errors.append(
            f"{label} 仅包含 {len(h2_headings)} 个 <h2> 章节标题，高质量实用指南至少需要 {MIN_H2_COUNT} 个清晰 <h2> 章节（推荐 5–7 个）"
        )
    elif len(set(h2_headings)) != len(h2_headings):
        errors.append(f"{label} 内部存在重复的 <h2> 章节标题")

    list_items = len(LI_RE.findall(body_html))
    has_list = bool(UL_RE.search(body_html) or OL_RE.search(body_html))
    has_table = bool(TABLE_RE.search(body_html))
    has_ordered_steps = bool(OL_RE.search(body_html))
    if not has_list or list_items < 3:
        errors.append(f"{label} 缺少结构化实操清单（<ul>/<ol> 至少 3 条要点），不利于买家快速扫读")
    if not has_table and not has_ordered_steps:
        errors.append(f"{label} 缺少对比/规格表（<table>）或分步实操步骤（<ol>），请补充可落地的选购对照或操作指南")
    elif not has_table:
        warnings.append(f"{label} 建议补充 1 个选购/规格对比表（<table>），进一步提升阅读价值")

    concrete_numbers = len(NUMBER_RE.findall(plain_body))
    if concrete_numbers < 4:
        errors.append(f"{label} 缺少具体尺寸、数值、时间或参数细节（全文仅检测到 {concrete_numbers} 处数字），疑似空泛泛谈")

    if DEAD_LINK_RE.search(body_html):
        errors.append(f"{label} 正文包含无效空链接（href=\"#\" 或空 href）")
    internal_links = INTERNAL_SHOP_LINK_RE.findall(body_html)
    if not internal_links:
        errors.append(f"{label} 正文未自然内链任何本店真实在售商品或系列（/products/... 或 /collections/...）")

    combined_text = "\n".join([title, excerpt, seo_title, seo_description, plain_body])
    if not cjk_lang and CJK_RE.search(combined_text):
        errors.append(f"{label} 为非中文市场博文，检测到中文残留字符")

    ph_match = PLACEHOLDER_RE.search(combined_text)
    if ph_match:
        errors.append(f"{label} 残留模板占位词或未解析标签：'{ph_match.group(0)}'")

    claim_match = BANNED_CLAIM_RE.search(combined_text)
    if claim_match:
        errors.append(f"{label} 存在易触发 GMC 拒审的夸大医疗或绝对承诺话术：'{claim_match.group(0)}'")

    cliche_match = AI_CLICHE_RE.search(combined_text)
    if cliche_match:
        errors.append(
            f"{label} 检测到典型 AI 八股套话（'{cliche_match.group(0)}'），请改写为具体痛点切入的杂志编辑口吻"
        )

    low_combined = combined_text.casefold()
    for term in forbidden_terms or ():
        t = str(term or "").strip()
        if t and t.casefold() in low_combined:
            errors.append(f"{label} 意外泄露禁用词/后台主体或竞品品牌名：'{t}'")

    opening_words = " ".join(WORD_RE.findall(plain_body)[:12]).casefold() if not cjk_lang else plain_body[:36]
    return {
        "index": index,
        "title": title,
        "handle": handle,
        "blog_handle": art_blog_handle,
        "url_path": f"/blogs/{art_blog_handle}/{handle}" if art_blog_handle and handle else "",
        "length": count,
        "length_unit": unit,
        "h2_count": len(h2_headings),
        "h2_headings": h2_headings,
        "list_items": list_items,
        "has_table": has_table,
        "has_ordered_steps": has_ordered_steps,
        "internal_links_count": len(internal_links),
        "concrete_numbers_count": concrete_numbers,
        "opening_signature": opening_words,
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def validate_blog_pack(store, payload, *, allow_single=False):
    """Validate a complete batch of 3-5 store blog articles before writing to Shopify Admin."""
    if not isinstance(payload, dict):
        raise ValueError("博客校验文件必须为 JSON 对象")

    blog_handle = str(payload.get("blog_handle") or DEFAULT_BLOG_HANDLE).strip().lower()
    blog_title = str(payload.get("blog_title") or "").strip()
    language = str(payload.get("language") or "en").strip().lower()
    articles = payload.get("articles")

    errors = []
    warnings = []
    if blog_handle in LEGACY_BLOG_HANDLES or blog_handle != DEFAULT_BLOG_HANDLE:
        errors.append(
            f"博客 URL handle 当前为 '{blog_handle}'，必须统一设为 'blog'（最终路径 /blogs/blog，禁止沿用 /blogs/news 或 /blogs/journal）"
        )
    if blog_title.lower() in {"news", "journal"}:
        errors.append(f"博客标题不可使用旧名称 '{blog_title}'，英文市场统一使用 'Blog'，小语种使用对应本地化名称")

    if not isinstance(articles, list) or not articles:
        raise ValueError("博客校验文件缺少 articles 文章数组")

    if not allow_single:
        if len(articles) < MIN_ARTICLE_COUNT:
            errors.append(f"每店需交付 {MIN_ARTICLE_COUNT}–{MAX_ARTICLE_COUNT} 篇高质量博文，当前仅 {len(articles)} 篇")
        elif len(articles) > MAX_ARTICLE_COUNT:
            warnings.append(f"当前共 {len(articles)} 篇博文，常规交付推荐 {MIN_ARTICLE_COUNT}–{MAX_ARTICLE_COUNT} 篇精选长文")

    forbidden = list(payload.get("forbidden_terms") or [])
    if store is not None and store.file("store-facts.json").exists():
        confirmed = facts.confirmed(store.read("store-facts.json"))
        entity_name = str(confirmed.get("company.legal_name") or "").strip()
        forbidden = audit._auto_forbidden_terms(store, entity_name, forbidden)

    results = []
    seen_handles = set()
    seen_titles = set()
    seen_openings = set()
    heading_sets = []

    for idx, art in enumerate(articles, 1):
        res = validate_article(
            art, language=language, blog_handle=blog_handle, forbidden_terms=forbidden, index=idx
        )
        results.append(res)
        errors.extend(res["errors"])
        warnings.extend(res["warnings"])

        h = res.get("handle", "")
        if h:
            if h in seen_handles:
                errors.append(f"多篇博文使用了重复的 URL handle：'{h}'")
            seen_handles.add(h)
        t = res.get("title", "").casefold()
        if t:
            if t in seen_titles:
                errors.append(f"多篇博文使用了重复标题：'{res['title']}'")
            seen_titles.add(t)
        sig = res.get("opening_signature", "")
        if sig and len(sig) >= 20:
            if sig in seen_openings:
                errors.append(f"第 {idx} 篇博文与其他博文开头雷同，请确保每篇从独立痛点场景切入")
            seen_openings.add(sig)
        hset = set(res.get("h2_headings") or [])
        for prev_idx, prev_set in heading_sets:
            if hset and prev_set:
                overlap = len(hset & prev_set) / min(len(hset), len(prev_set))
                if overlap >= 0.5:
                    errors.append(
                        f"第 {prev_idx} 篇与第 {idx} 篇博文的 <h2> 章节高度雷同（重合度 {int(overlap * 100)}%），请改为互异选题结构"
                    )
        heading_sets.append((idx, hset))

    summary = {
        "shop_domain": store.shop if store is not None else "",
        "checked_at": now(),
        "blog_handle": blog_handle,
        "blog_title": blog_title or "Blog",
        "blog_url_path": f"/blogs/{blog_handle}",
        "language": language,
        "article_count": len(articles),
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "articles": [
            {k: v for k, v in item.items() if k not in {"h2_headings", "opening_signature"}}
            for item in results
        ],
    }
    if store is not None:
        store.write("pages/blog-check.json", summary)
    if errors:
        raise ValueError("博客质量校验未通过：\n- " + "\n- ".join(errors))
    return summary
