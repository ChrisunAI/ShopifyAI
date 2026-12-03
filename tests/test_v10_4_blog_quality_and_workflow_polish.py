import http.server
import json
import os
import pathlib
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared import audit, blog, design, facts, goods, pages, state
from shared.storage import Store, dump


def _make_rich_body(topic_seed, h2_titles, product_path="/products/portable-blackout-shade", extra_cliche="", word_blocks=9):
    """Build a realistic 1,100+ word structured editorial guide HTML for testing."""
    filler_paragraphs = [
        (
            f"When measuring {topic_seed} in an older apartment or hotel bedroom, always record three widths "
            "at the top, middle, and bottom of the glass frame with a steel tape measure accurate to 0.125 inches. "
            "Window casements frequently bow by 0.25 to 0.50 inches near the center latch, which creates vertical "
            "light halos at dawn if you size a portable panel strictly to the narrowest measurement. Adding a "
            "1.5-inch overlap past the clear glass perimeter lets the outer fabric rest cleanly against the frame "
            "or wall trim without pulling tension on corner suction cups or adhesive hooks."
        ),
        (
            f"For {topic_seed} installations where drilling is prohibited by a lease agreement, surface preparation "
            "determines whether the panel holds overnight or slips after 4 hours. Wipe the glass perimeter with "
            "a 70 percent isopropyl alcohol pad or warm soapy water, then buff dry with a lint-free microfiber cloth "
            "for 30 seconds. Residual glass polish, silicone spray, or winter condensation breaks vacuum contact "
            "between silicone cups and double-pane glass, especially when overnight indoor temperatures drop below 62 degrees."
        ),
        (
            f"Testing {topic_seed} during midday sunlight rather than dusk reveals small perimeter leaks around "
            "tilt-and-turn handles, sash locks, and deep plaster sills. Press the center top anchors first so the "
            "panel hangs plumb under gravity, then pull diagonally toward each lower corner with light tension. "
            "Over-stretching coated polyester fabric wrinkles the seam line and lifts the outer edge by 3 to 5 millimeters, "
            "whereas a relaxed vertical drape seals tightly along the mullion."
        ),
    ]
    sections = [
        (
            f'<div class="sf-blog-takeaways"><strong>Key Takeaways</strong><ul>'
            f'<li>Measure {topic_seed} across 3 height points and add 1.5 in overlap on each side.</li>'
            f'<li>Clean smooth glass thoroughly before mounting silicone suction cups or peel-and-stick tabs.</li>'
            f'<li>Compare ready-to-hang panels against cut-to-fit fabrics in our <a href="{product_path}">portable blackout collection</a>.</li>'
            f"</ul></div>"
        )
    ]
    if extra_cliche:
        sections.append(f"<p>{extra_cliche}</p>")
    for idx, heading in enumerate(h2_titles):
        sections.append(f"<h2>{heading}</h2>")
        for b in range(max(1, word_blocks // len(h2_titles) + 1)):
            sections.append(f"<p>{filler_paragraphs[(idx + b) % len(filler_paragraphs)]}</p>")
        if idx == 1:
            sections.append(
                "<table><thead><tr><th>Window Type</th><th>Recommended Overlap</th><th>Mount Option</th></tr></thead>"
                "<tbody>"
                "<tr><td>Standard Glass (36 x 54 in)</td><td>1.5 in per side</td><td>6 silicone suction cups</td></tr>"
                "<tr><td>Nursery Casement (48 x 64 in)</td><td>2.0 in per side</td><td>Hook-and-loop frame strips</td></tr>"
                "<tr><td>Hotel Sliding Door (50 x 78 in)</td><td>2.5 in per side</td><td>Dual-row suction anchors</td></tr>"
                "</tbody></table>"
            )
        if idx == 2:
            sections.append(
                "<ol>"
                "<li>Wipe the glass perimeter clean and allow 60 seconds to dry completely.</li>"
                "<li>Position the top center anchor 1 inch above the daylight opening.</li>"
                "<li>Press each corner cup firmly for 5 seconds and check edge alignment against bright daylight.</li>"
                "</ol>"
            )
    sections.append(
        f'<div class="sf-blog-callout"><strong>Practical Tip</strong>'
        f'<p>Pair your measurements with the <a href="{product_path}">Dozeveil Travel Blackout Shade</a> '
        "and keep the drawstring pouch dry between trips to preserve the triple-weave backing for 3+ years.</p></div>"
    )
    return "".join(sections)


def _sample_articles(blog_handle="blog"):
    specs = [
        (
            "How to Measure Any Window for a Portable Blackout Shade",
            "how-to-measure-window-portable-blackout-shade",
            "Step-by-step glass measurement tolerances, overlap formulas, and frame clearance checks for zero side light leaks.",
            "window measurement tolerances",
            [
                "Why Narrow Glass Measurements Cause Dawn Light Leaks",
                "Overlap Sizing Chart by Window Type",
                "Step-by-Step Three-Point Measurement Checklist",
                "Handling Crank Handles, Tilt Sashes, and Deep Sills",
                "Quick Sizing Troubleshooting FAQ",
            ],
        ),
        (
            "Suction Cup vs Hook-and-Loop Blackout Mounting for Renters",
            "suction-cup-vs-hook-loop-blackout-mounting",
            "Compare vacuum suction cups and removable frame fasteners on glass, wood trim, and textured drywall without drilling.",
            "renter-safe mounting hardware",
            [
                "Where Silicone Suction Cups Hold Strongest and Where They Slip",
                "Hardware Comparison Across Glass, Vinyl, and Painted Wood",
                "Prep and Installation Sequence for Zero Overnight Drops",
                "Removing Adhesive Tabs Cleanly Before Lease Inspection",
                "Renter Mounting Questions Answered",
            ],
        ),
        (
            "Cleaning, Folding, and Packing a Blackout Curtain for Travel",
            "cleaning-folding-packing-travel-blackout-curtain",
            "How to spot-clean coated blackout fabric, restore suction cup grip in warm water, and fold panels without creasing.",
            "travel fabric care and storage",
            [
                "What Damages Triple-Weave Blackout Coatings Fastest",
                "Wash Temperature and Drying Method Comparison",
                "Step-by-Step Spot Cleaning and Suction Cup Reset",
                "Folding Technique to Fit Carry-On Pouches Without Creases",
                "Long-Term Blackout Care FAQ",
            ],
        ),
    ]
    out = []
    for idx, (title, handle, excerpt, seed, h2s) in enumerate(specs, 1):
        out.append({
            "title": title,
            "handle": handle,
            "blog_handle": blog_handle,
            "excerpt": excerpt,
            "seo_title": f"{title} | Dozeveil"[:70],
            "seo_description": f"{excerpt} Detailed measurements, comparison tables, and renter-safe steps for restful dark rooms."[:158],
            "cover_image": f"goods/blog-cover-{idx}.png",
            "visible": True,
            "body_html": _make_rich_body(seed, h2s, word_blocks=14),
        })
    return out


class V104BlogQualityAndWorkflowPolishTest(unittest.TestCase):
    def _make_store(self, tmp):
        store = Store(pathlib.Path(tmp), "test-v104-blog.myshopify.com")
        state.initialize(store, "store.example", "demo")
        store.text("evidence/fact.txt", "confirmed\n")
        facts.update(store, {
            "brand.display_name": {"value": "Dozeveil", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            "company.legal_name": {"value": "Dozeveil Home LLC", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            "company.support_email": {"value": "service@dozeveil.example", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            "company.phone": {"value": "+1 253 201 5854", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
            "market.US.language": {"value": "en", "status": "confirmed", "source": "merchant", "confirmed_by": "staff", "evidence_ref": "evidence/fact.txt"},
        }, 0)
        goods.catalog(store, {
            "shop_domain": store.shop,
            "facts_version": 1,
            "products": [{
                "product_id": "gid://shopify/Product/10401",
                "sku": "DOZ-WND-001",
                "title": "Portable Blackout Shade",
                "category": "window-coverings",
                "source_vendor": "Sun Zero",
                "variant_ids": ["v1"],
                "source_images": [],
            }],
        })
        return store

    def test_blog_validator_passes_high_value_pack_and_cli_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            payload = {
                "blog_handle": "blog",
                "blog_title": "Blog",
                "language": "en",
                "articles": _sample_articles("blog"),
            }
            result = blog.validate_blog_pack(store, payload)
            self.assertTrue(result["passed"])
            self.assertEqual(result["blog_url_path"], "/blogs/blog")
            self.assertEqual(result["article_count"], 3)
            for art in result["articles"]:
                self.assertGreaterEqual(art["length"], 1000)
                self.assertGreaterEqual(art["h2_count"], 5)
                self.assertTrue(art["has_table"])
                self.assertGreaterEqual(art["internal_links_count"], 1)
            self.assertTrue(store.file("pages/blog-check.json").exists())

    def test_blog_validator_blocks_legacy_handle_short_posts_ai_cliches_and_leaks(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)

            # 1) Legacy /blogs/journal or /blogs/news handle blocked
            bad_handle = {"blog_handle": "journal", "blog_title": "Journal", "language": "en", "articles": _sample_articles("journal")}
            with self.assertRaisesRegex(ValueError, "/blogs/blog"):
                blog.validate_blog_pack(store, bad_handle)

            # 2) Short article (< 1000 words) blocked
            short_art = _sample_articles("blog")[0]
            short_art["body_html"] = "<h2>One</h2><p>Short text 10 in.</p><h2>Two</h2><p>Short text 20 in.</p><h2>Three</h2><p>Short text 30 in.</p><h2>Four</h2><ul><li>a</li><li>b</li><li>c</li></ul><ol><li>1</li></ol><a href='/products/x'>Shop</a>"
            with self.assertRaisesRegex(ValueError, "正文过短"):
                blog.validate_blog_pack(store, {"blog_handle": "blog", "blog_title": "Blog", "language": "en", "articles": [short_art]}, allow_single=True)

            # 3) AI cliché blocked
            cliche_art = _sample_articles("blog")[0]
            cliche_art["body_html"] = _make_rich_body("window fit", ["A", "B", "C", "D"], extra_cliche="In today's fast-paced world, sleep matters.", word_blocks=14)
            with self.assertRaisesRegex(ValueError, "AI 八股套话"):
                blog.validate_blog_pack(store, {"blog_handle": "blog", "blog_title": "Blog", "language": "en", "articles": [cliche_art]}, allow_single=True)

            # 4) Competitor brand leak from goods-plan.json blocked automatically
            leak_art = _sample_articles("blog")[0]
            leak_art["body_html"] += "<p>Better than Sun Zero shades.</p>"
            with self.assertRaisesRegex(ValueError, "Sun Zero"):
                blog.validate_blog_pack(store, {"blog_handle": "blog", "blog_title": "Blog", "language": "en", "articles": [leak_art]}, allow_single=True)

            # 5) Duplicate H2 outline across articles blocked
            arts = _sample_articles("blog")
            arts[1]["body_html"] = arts[0]["body_html"].replace("window measurement tolerances", "different topic text")
            with self.assertRaisesRegex(ValueError, "高度雷同"):
                blog.validate_blog_pack(store, {"blog_handle": "blog", "blog_title": "Blog", "language": "en", "articles": arts})

    def test_design_polishes_blog_grid_and_article_title_first_plus_css_fixes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp) / "dawn"
            (base / "templates").mkdir(parents=True)
            (base / "templates/collection.json").write_text(dump({
                "sections": {"banner": {"type": "main-collection-banner", "settings": {}}, "grid": {"type": "main-collection-product-grid", "settings": {}}},
                "order": ["banner", "grid"],
            }), encoding="utf-8")
            (base / "templates/search.json").write_text(dump({
                "sections": {"main": {"type": "main-search", "settings": {}}},
                "order": ["main"],
            }), encoding="utf-8")
            (base / "templates/blog.json").write_text(dump({
                "sections": {"main": {"type": "main-blog", "settings": {"layout": "collage", "padding_top": 24, "padding_bottom": 24}}},
                "order": ["main"],
            }), encoding="utf-8")
            (base / "templates/article.json").write_text(dump({
                "sections": {
                    "main": {
                        "type": "main-article",
                        "blocks": {
                            "featured_image": {"type": "featured_image", "settings": {"image_height": "adapt"}},
                            "title": {"type": "title", "settings": {"blog_show_date": True, "blog_show_author": True}},
                            "share": {"type": "share", "settings": {}},
                            "content": {"type": "content"},
                        },
                        "block_order": ["featured_image", "title", "share", "content"],
                        "settings": {"padding_top": 20, "padding_bottom": 20},
                    }
                },
                "order": ["main"],
            }), encoding="utf-8")

            files = design.build_discovery(base, {"columns_desktop": 4, "columns_mobile": "2", "image_ratio": "square"}, confirmed={"brand.display_name": "Dozeveil"}, storefront=True)
            blog_doc = json.loads(files["templates/blog.json"])
            article_doc = json.loads(files["templates/article.json"])
            self.assertEqual(blog_doc["sections"]["main"]["settings"]["layout"], "grid")
            self.assertEqual(article_doc["sections"]["main"]["block_order"], ["title", "featured_image", "content", "share"])
            self.assertEqual(article_doc["sections"]["main"]["blocks"]["featured_image"]["settings"]["image_height"], "medium")
            self.assertFalse(article_doc["sections"]["main"]["blocks"]["title"]["settings"]["blog_show_author"])

        css = (ROOT / "templates/dawn/assets/sf-policy.css").read_text(encoding="utf-8")
        self.assertIn(".sf-summary-card .sf-summary-label", css)
        self.assertIn(".sf-summary-card .sf-summary-val", css)
        self.assertNotIn(".sf-summary-card dt", css)
        self.assertIn(".article-template__content table", css)
        self.assertIn(".sf-blog-takeaways", css)

    def test_state_appeal_and_skills_cleanup_stale_plugin_wording_and_sync_blog_rules(self):
        state_src = (ROOT / "shared/state.py").read_text(encoding="utf-8")
        appeal_src = (ROOT / "shared/appeal.py").read_text(encoding="utf-8")
        appeal_skill = (ROOT / ".agents/skills/sf-appeal/SKILL.md").read_text(encoding="utf-8")
        pages_skill = (ROOT / ".agents/skills/sf-pages/SKILL.md").read_text(encoding="utf-8")
        qa_skill = (ROOT / ".agents/skills/sf-qa/SKILL.md").read_text(encoding="utf-8")

        self.assertNotIn("Google Shopping Feed 插件", state_src)
        self.assertNotIn("Google Shopping Feed 插件", appeal_src)
        self.assertNotIn("Google Shopping Feed", appeal_skill)
        self.assertIn("GMC_一键复制填写卡.html", state_src)
        self.assertIn("3–5 篇高价值博文", state_src)
        self.assertIn("/blogs/blog", pages_skill)
        self.assertIn("blog-check", pages_skill)
        self.assertIn("1,000–2,000 词", pages_skill)
        self.assertIn("/blogs/blog", qa_skill)

    def test_widescreen_1400px_page_width_full_bleed_hero_and_skeleton_skills(self):
        self.assertEqual(design.resolve_page_width(None), 1400)
        self.assertEqual(design.resolve_page_width({"page_width": 1300}), 1300)
        with self.assertRaisesRegex(ValueError, "page_width"):
            design.resolve_page_width({"page_width": 900})

        css_default = design.brand_styles({
            "paper": "#FFFFFF", "surface": "#F5F5F3", "ink": "#1E2320",
            "accent": "#1F3328", "on_accent": "#FFFFFF",
            "heading_font": "editorial-serif", "body_font": "modern-grotesk",
            "spacing": "generous", "button_shape": "soft",
        })
        self.assertIn("--page-width: 140rem;", css_default)

        css_gallery = design.brand_styles({
            "paper": "#FFFFFF", "surface": "#F6F5F3", "ink": "#1E2320",
            "accent": "#1F3328", "on_accent": "#FFFFFF",
            "heading_font": "luxury-didot", "body_font": "modern-grotesk",
            "spacing": "generous", "button_shape": "square", "page_width": 1300,
        })
        self.assertIn("--page-width: 130rem;", css_gallery)

        with tempfile.TemporaryDirectory() as tmp:
            store = self._make_store(tmp)
            base = pathlib.Path(tmp) / "dawn"
            for d in ("config", "sections", "templates", "layout"):
                (base / d).mkdir(parents=True)
            (base / "config/settings_schema.json").write_text(dump([{"name": "theme_info", "theme_name": "Dawn", "theme_version": "16.2.0"}]), encoding="utf-8")
            (base / "config/settings_data.json").write_text(dump({"current": {"page_width": 1200, "cart_type": "page"}}), encoding="utf-8")
            (base / "sections/main-product.liquid").write_text("<div>product</div>", encoding="utf-8")
            (base / "sections/footer.liquid").write_text("<footer>{{ powered_by_link }}</footer>", encoding="utf-8")
            (base / "sections/footer-group.json").write_text(dump({"type": "footer", "sections": {"footer": {"type": "footer", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["footer"]}), encoding="utf-8")
            (base / "layout/theme.liquid").write_text("<html><head></head><body></body></html>", encoding="utf-8")
            (base / "templates/product.json").write_text(dump({"sections": {"main": {"type": "main-product", "blocks": {}, "block_order": [], "settings": {}}}, "order": ["main"]}), encoding="utf-8")
            (base / "templates/collection.json").write_text(dump({"sections": {"banner": {"type": "main-collection-banner", "settings": {}}, "grid": {"type": "main-collection-product-grid", "settings": {}}}, "order": ["banner", "grid"]}), encoding="utf-8")
            (base / "templates/search.json").write_text(dump({"sections": {"main": {"type": "main-search", "settings": {}}}, "order": ["main"]}), encoding="utf-8")

            design.build(store, base, {
                "shop_domain": store.shop,
                "facts_version": 1,
                "mode": "original",
                "storefront": True,
                "visual_system": {
                    "paper": "#FFFFFF", "surface": "#F5F5F3", "ink": "#1E2320",
                    "accent": "#1F3328", "on_accent": "#FFFFFF",
                    "heading_font": "editorial-serif", "body_font": "modern-grotesk",
                    "spacing": "generous", "button_shape": "soft",
                },
                "discovery": {"columns_desktop": 4, "columns_mobile": "2", "image_ratio": "square"},
                "home": [
                    {
                        "role": "hero", "layout": "full", "background": "#1D2A24", "foreground": "#F8F7F4",
                        "image": "shopify://shop_images/hero-blackout.jpg",
                        "heading": "Calm Light Control", "body": "Tailored shades for restful sleep.",
                        "links": [{"label": "Shop All", "url": "/collections/all"}],
                        "scope_evidence": "evidence/fact.txt",
                    },
                    {"role": "collection", "heading": "Featured", "collection": "all", "columns": 4, "scope_evidence": "evidence/fact.txt"},
                    {
                        "role": "guide", "layout": "split", "background": "#F5F5F3", "foreground": "#1E2320",
                        "heading": "Window Fit Guide", "body": "Measure glass width and height before choosing a panel.",
                        "items": [{"heading": "Step 1", "body": "Measure top, middle, and bottom glass width."}],
                        "scope_evidence": "evidence/fact.txt",
                    },
                ],
                "product_gallery": "thumbnail_slider",
            })
            patched = json.loads(store.file("dawn-patch/config/settings_data.json").read_text(encoding="utf-8"))
            self.assertEqual(patched["current"]["page_width"], 1400)

        sections_css = (ROOT / "templates/dawn/assets/sf-sections.css").read_text(encoding="utf-8")
        self.assertIn("max-width: none;", sections_css)
        self.assertIn(".sf-hero__actions .sf-btn", sections_css)

        brand_skill = (ROOT / ".agents/skills/sf-brand/SKILL.md").read_text(encoding="utf-8")
        design_skill = (ROOT / ".agents/skills/sf-design/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("page_width: 1400", brand_skill)
        self.assertIn("旗舰设计原型", brand_skill)
        self.assertIn("严禁与紧接其下的 `sf-value-bar` 重复", brand_skill)
        self.assertIn("1400px 现代宽屏", design_skill)
        self.assertIn("强制 100% 全宽通栏", design_skill)

    def test_browser_auditor_crawls_blog_articles_flags_legacy_url_short_text_and_passes_rich_blog(self):
        pw_entry = audit.find_playwright_entry()
        if not pw_entry:
            self.skipTest("Playwright Chromium not installed in this environment")

        tiny_png_data = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6eAAAAAASUVORK5CYII="
        rich_articles = _sample_articles("blog")

        def make_shell(title, h1, body_inner, blog_href="/blogs/blog"):
            return (
                f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
                f'<link rel="icon" href="{tiny_png_data}"></head>'
                f'<body style="background:#ffffff;color:#111111">'
                f'<header><img src="{tiny_png_data}" alt="Dozeveil">'
                f'<nav><a href="/">Home</a><a href="/collections/all">Shop All</a>'
                f'<a href="{blog_href}">Blog</a><a href="/pages/about-us">About</a></nav></header>'
                f'<main style="background:#ffffff"><h1>{h1}</h1>{body_inner}</main>'
                f'<footer><div class="footer-block"><a href="mailto:service@dozeveil.example">service@dozeveil.example</a></div>'
                f'<ul class="list-payment"><li><svg id="pi-visa"><title>Visa</title></svg></li></ul></footer>'
                f'</body></html>'
            )

        bad_routes = {
            "/": make_shell("Home", "Dozeveil", '<a href="/products/p1">Shade</a>', blog_href="/blogs/journal"),
            "/blogs/journal": make_shell(
                "Journal", "Journal",
                '<article class="article-card"><a href="/blogs/journal/short-post">Short Post</a><a href="/blogs/journal/short-post">Read</a></article>',
                blog_href="/blogs/journal",
            ),
            "/blogs/journal/short-post": make_shell(
                "Short Post", "Short Post",
                '<article><div class="article-template__content"><h2>Only One</h2>'
                "<p>In today's fast-paced world, this is a very short 20 word post with no value.</p></div></article>",
                blog_href="/blogs/journal",
            ),
            "/pages/shipping-policy": make_shell(
                "Shipping Policy", "Shipping Policy",
                '<p>Dozeveil Home LLC ships orders promptly. Contact service@dozeveil.example for shipping details. ' + ("Orders ship securely. " * 22) + "</p>",
                blog_href="/blogs/journal",
            ),
        }
        good_routes = {
            "/": make_shell("Home", "Dozeveil", '<a href="/products/p1">Shade</a>', blog_href="/blogs/blog"),
            "/blogs/blog": make_shell(
                "Blog", "Blog",
                "".join(
                    f'<article class="article-card"><a href="/blogs/blog/{a["handle"]}">{a["title"]}</a>'
                    f'<a href="/blogs/blog/{a["handle"]}">Read more</a></article>'
                    for a in rich_articles
                ),
                blog_href="/blogs/blog",
            ),
            "/pages/shipping-policy": make_shell(
                "Shipping Policy", "Shipping Policy",
                '<p>Dozeveil Home LLC processes orders in 1–2 business days and delivers in 4–7 business days. Contact service@dozeveil.example. ' + ("Reliable tracked delivery. " * 20) + "</p>",
                blog_href="/blogs/blog",
            ),
            "/policies/shipping-policy": make_shell(
                "Shipping Policy", "Shipping Policy",
                '<p>Dozeveil Home LLC processes orders in 1–2 business days and delivers in 4–7 business days. Contact service@dozeveil.example. ' + ("Reliable tracked delivery. " * 20) + "</p>",
                blog_href="/blogs/blog",
            ),
        }
        for a in rich_articles:
            good_routes[f'/blogs/blog/{a["handle"]}'] = make_shell(
                a["title"], a["title"],
                f'<article><img src="{tiny_png_data}" alt="Cover"><div class="article-template__content">{a["body_html"]}</div></article>',
                blog_href="/blogs/blog",
            )

        def run_fixture(route_map, out_dir):
            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    path = self.path.split("?", 1)[0]
                    html_doc = route_map.get(path)
                    if html_doc is None:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.end_headers()
                        self.wfile.write(make_shell("Page", "Page", "<p>Dozeveil Home LLC service@dozeveil.example +1 253 201 5854 1901 Mallard Dr</p>").encode("utf-8"))
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html_doc.encode("utf-8"))

                def log_message(self, *args):
                    pass

            with socketserver.TCPServer(("127.0.0.1", 0), Handler) as srv:
                port = srv.server_address[1]
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    script = (
                        f"import {{ chromium, auditStorefront }} from '{(ROOT / 'scripts/browser.mjs').as_uri()}';"
                        "const browser = await chromium();"
                        "try {"
                        f"  const res = await auditStorefront(browser, 'http://127.0.0.1:{port}/', {json.dumps(str(out_dir))}, {{"
                        "    pages: ['/pages/shipping-policy', '/policies/shipping-policy'], entityName: 'Dozeveil Home LLC', localFixture: true"
                        "  });"
                        "  console.log(JSON.stringify(res));"
                        "} finally { await browser.close(); }"
                    )
                    env = dict(os.environ, FACTORY_PLAYWRIGHT=pw_entry)
                    proc = subprocess.run(
                        ["node", "--input-type=module", "-e", script],
                        env=env,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        check=True,
                    )
                    return json.loads(proc.stdout)
                finally:
                    srv.shutdown()

        with tempfile.TemporaryDirectory() as tmp:
            bad = run_fixture(bad_routes, pathlib.Path(tmp) / "bad")
            bad_reasons = "\n".join(f"[{i['severity']}] {i['area']}: {i['reason']}" for i in bad["issues"])
            self.assertEqual(len(bad["articles"]), 1)
            self.assertIn("旧路径", bad_reasons)
            self.assertIn("博文正文过短", bad_reasons)
            self.assertIn("<h2> 章节标题", bad_reasons)
            self.assertIn("AI 八股套话", bad_reasons)
            self.assertIn("配送政策未写明具体", bad_reasons)

            good = run_fixture(good_routes, pathlib.Path(tmp) / "good")
            self.assertEqual(len(good["articles"]), 3)
            for art in good["articles"]:
                self.assertGreaterEqual(art["word_count"], 1000)
                self.assertGreaterEqual(art["h2_count"], 5)
            blog_and_shipping_issues = [
                i for i in good["issues"]
                if "/blogs/" in str(i.get("area", "")) or "shipping-policy" in str(i.get("area", ""))
            ]
            self.assertEqual(blog_and_shipping_issues, [])


if __name__ == "__main__":
    unittest.main()
