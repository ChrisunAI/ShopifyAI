import json
import os
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scripts.demo import install_facts, make_shop
from shared import audit, facts, pages, qa
from shared.storage import now

ROOT = Path(__file__).resolve().parents[1]
BROWSER_MJS = ROOT / "scripts/browser.mjs"


def find_playwright_entry():
    return audit.find_playwright_entry()


def _html_doc(*, lang, title, h1, body_html, header_links, footer_links, extra_head="", body_bg="#FFFFFF"):
    nav_html = "".join(f'<a href="{href}">{label}</a>' for label, href in header_links)
    foot_html = "".join(f'<li><a href="{href}">{label}</a></li>' for label, href in footer_links)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
  <link rel="icon" href="/favicon.ico" />
  {extra_head}
  <style>
    body {{ margin: 0; font-family: sans-serif; background: {body_bg}; color: #222; }}
    main {{ background: {body_bg}; padding: 24px; }}
  </style>
</head>
<body>
  <header><nav>{nav_html}</nav></header>
  <main>
    <h1>{h1}</h1>
    {body_html}
  </main>
  <footer>
    <div class="footer-block">
      <h2 class="footer-block__heading">Contact</h2>
      <div class="footer-block__details-content">
        <p><a href="mailto:support@maisonlumiere.example">support@maisonlumiere.example</a></p>
        <p><a href="tel:+33142685300">+33 1 42 68 53 00</a></p>
      </div>
    </div>
    <nav><h2>Policies</h2><ul>{foot_html}</ul></nav>
    <ul class="list-payment">
      <li><svg aria-labelledby="pi-visa"><title>Visa</title></svg></li>
      <li><svg aria-labelledby="pi-master"><title>Mastercard</title></svg></li>
      <li><svg aria-labelledby="pi-paypal"><title>PayPal</title></svg></li>
    </ul>
  </footer>
</body>
</html>"""


class MockMultiMarketStore:
    """Mock storefront with distinct default (US/EN) and French (/fr-fr) pages, plus configurable fallback redirects."""

    def __init__(self, redirects=None, advertise_fr_hreflang=False):
        self.redirects = dict(redirects or {})
        self.advertise_fr_hreflang = advertise_fr_hreflang
        self.requests = []
        self.server = None
        self.thread = None

    def build_routes(self, base_origin=""):
        us_header = [("Shop All", "/collections/all"), ("Curtains", "/collections/curtains")]
        us_footer = [
            ("About Us", "/pages/about-us"),
            ("Contact", "/pages/contact"),
            ("FAQ", "/pages/faq"),
            ("Payment Policy", "/pages/payment-policy"),
            ("Shipping Policy", "/pages/shipping-policy"),
            ("Return Policy", "/pages/return-refund-policy"),
            ("Privacy Policy", "/pages/privacy-policy"),
            ("Terms of Service", "/pages/terms-of-service"),
            ("Refund Policy", "/policies/refund-policy"),
        ]
        fr_header = [
            ("Tous les produits", "/fr-fr/collections/all"),
            ("Rideaux Occultants", "/fr-fr/collections/rideaux"),
        ]
        fr_footer = [
            ("À propos", "/fr-fr/pages/about-us"),
            ("Contact", "/fr-fr/pages/contact"),
            ("FAQ", "/fr-fr/pages/faq"),
            ("Paiement", "/fr-fr/pages/payment-policy"),
            ("Livraison", "/fr-fr/pages/shipping-policy"),
            ("Retours", "/fr-fr/pages/return-refund-policy"),
            ("Confidentialité", "/fr-fr/pages/privacy-policy"),
            ("CGV", "/fr-fr/pages/terms-of-service"),
            ("Mentions légales", "/fr-fr/pages/legal-notice"),
            ("Remboursement", "/fr-fr/policies/refund-policy"),
        ]

        entity_us = (
            '<div class="sf-entity-box">Maison Lumiere SAS · 10 Rue de Rivoli, 75004 Paris, France · '
            'support@maisonlumiere.example · +33 1 42 68 53 00</div>'
        )
        long_us_copy = (
            "<p>Maison Lumiere SAS operates this default US storefront with transparent pricing, verified "
            "fulfillment timelines, and clear buyer protection terms for every order placed online. "
            "Customers can reach our dedicated service desk via support@maisonlumiere.example or +33 1 42 68 53 00 "
            "during business hours for sizing advice, shipment tracking, warranty support, and returns handling. "
            "All product listings include full material details, care instructions, and exact delivery estimates.</p>"
        )
        long_fr_copy = (
            "<p>Maison Lumiere SAS exploite cette boutique française avec une transparence complète sur les prix "
            "TTC, les délais de préparation et de livraison, ainsi que les droits légaux des consommateurs en France. "
            "Notre service client répond à support@maisonlumiere.example et au +33 1 42 68 53 00 du lundi au vendredi "
            "pour toute question sur les dimensions, le suivi de colis, la garantie légale de conformité et les retours. "
            "Chaque fiche produit indique les matériaux, l'entretien et les délais réels d'expédition.</p>"
        )
        pdp_json_ld = (
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Product","name":"Rideau Lin Naturel",'
            '"image":"https://example.com/rideau.jpg","offers":{"@type":"Offer","price":"79.00",'
            '"priceCurrency":"EUR","availability":"https://schema.org/InStock"}}'
            "</script>"
        )

        us_home_extra = (
            f'<link rel="alternate" hreflang="fr-FR" href="{base_origin}/fr-fr" />'
            if self.advertise_fr_hreflang and base_origin
            else ""
        )
        routes = {
            "/": _html_doc(
                lang="en",
                title="Default US Store",
                h1="Default US Home",
                body_html='<p>US Storefront</p><a href="/products/linen-shade">Linen Shade</a>',
                header_links=us_header,
                footer_links=us_footer,
                extra_head=us_home_extra,
            ),
            "/collections/all": _html_doc(
                lang="en",
                title="All US Products",
                h1="Default US All Collection",
                body_html='<a href="/products/linen-shade">Linen Shade</a>',
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/collections/curtains": _html_doc(
                lang="en",
                title="US Curtains",
                h1="Default US Curtains Collection",
                body_html='<a href="/products/linen-shade">Linen Shade</a>',
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/products/linen-shade": _html_doc(
                lang="en",
                title="Linen Shade",
                h1="Linen Shade",
                body_html='<div class="sf-pdp-tabs">Specs</div><button name="add">Add</button>',
                header_links=us_header,
                footer_links=us_footer,
                extra_head=pdp_json_ld,
            ),
            "/pages/about-us": _html_doc(
                lang="en",
                title="About Us",
                h1="About Maison Lumiere",
                body_html=f"{long_us_copy}{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/pages/contact": _html_doc(
                lang="en",
                title="Contact Us",
                h1="Contact Us",
                body_html=f'<form action="/contact"><input name="email" /></form>{long_us_copy}{entity_us}',
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/pages/faq": _html_doc(
                lang="en",
                title="FAQ",
                h1="Frequently Asked Questions",
                body_html=f"<details><summary>Shipping?</summary><p>4–7 business days.</p></details>{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/pages/payment-policy": _html_doc(
                lang="en",
                title="Payment Policy",
                h1="Payment Policy",
                body_html=f"<p>We accept Visa, Mastercard, and PayPal in USD.</p>{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/pages/return-refund-policy": _html_doc(
                lang="en",
                title="Return & Refund Policy",
                h1="US Return & Refund Policy",
                body_html=f"<p>DEFAULT_US_RETURN_PAGE_MARKER: 30-day return policy. Approved refunds are processed within 5 business days with no restocking fee ($0).</p>{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/policies/refund-policy": _html_doc(
                lang="en",
                title="US Refund Policy",
                h1="Default US English Refund Policy",
                body_html=f"<p>DEFAULT_US_REFUND_MARKER: 30-day US domestic return policy. Approved refunds are processed within 5 business days with no restocking fee ($0).</p>{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            ),
            "/fr-fr": _html_doc(
                lang="fr",
                title="Boutique France",
                h1="Accueil France",
                body_html=(
                    '<p>Boutique officielle France</p>'
                    '<a href="/fr-fr/collections/voilages">Voilages France</a>'
                    '<a href="/fr-fr/products/rideau-lin">Rideau Lin Naturel</a>'
                ),
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/collections/all": _html_doc(
                lang="fr",
                title="Tous les produits France",
                h1="Tous les produits France",
                body_html='<a href="/fr-fr/products/rideau-lin">Rideau Lin Naturel</a>',
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/collections/rideaux": _html_doc(
                lang="fr",
                title="Rideaux Occultants France",
                h1="Rideaux Occultants France",
                body_html='<p>FR_COLLECTION_RIDEAUX_MARKER</p><a href="/fr-fr/products/rideau-lin">Rideau Lin Naturel</a>',
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/collections/voilages": _html_doc(
                lang="fr",
                title="Voilages France",
                h1="Voilages France",
                body_html='<p>FR_COLLECTION_VOILAGES_MARKER</p><a href="/fr-fr/products/rideau-lin">Rideau Lin Naturel</a>',
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/products/rideau-lin": _html_doc(
                lang="fr",
                title="Rideau Lin Naturel",
                h1="Rideau Lin Naturel",
                body_html='<div class="sf-pdp-tabs">Caractéristiques</div><button name="add">Ajouter</button>',
                header_links=fr_header,
                footer_links=fr_footer,
                extra_head=pdp_json_ld,
            ),
            "/fr-fr/policies/refund-policy": _html_doc(
                lang="fr",
                title="Politique de remboursement France",
                h1="Politique de remboursement France",
                body_html=(
                    "<p>FR_REFUND_MARKER: Retour sous 30 jours et droit de rétractation légal de 14 jours en France. Remboursement sous 5 jours ouvrés. Frais de restockage : 0 €.</p>"
                    f"{long_fr_copy}{entity_us}"
                ),
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/pages/return-refund-policy": _html_doc(
                lang="fr",
                title="Politique de retour France",
                h1="Politique de retour France",
                body_html=(
                    "<p>FR_RETURN_PAGE_MARKER: Retours sans motif et articles défectueux en France. Remboursement sous 5 jours ouvrés. Frais de restockage : 0 €.</p>"
                    f"{long_fr_copy}{entity_us}"
                ),
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/pages/about-us": _html_doc(
                lang="fr",
                title="À propos France",
                h1="À propos de Maison Lumiere",
                body_html=f"{long_fr_copy}{long_fr_copy}{entity_us}",
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/pages/contact": _html_doc(
                lang="fr",
                title="Contact France",
                h1="Nous contacter",
                body_html=f'<form action="/contact"><input name="email" /></form>{long_fr_copy}{entity_us}',
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/pages/faq": _html_doc(
                lang="fr",
                title="FAQ France",
                h1="Questions fréquentes",
                body_html=f"<details><summary>Livraison ?</summary><p>4 à 7 jours ouvrés.</p></details>{long_fr_copy}{entity_us}",
                header_links=fr_header,
                footer_links=fr_footer,
            ),
            "/fr-fr/pages/payment-policy": _html_doc(
                lang="fr",
                title="Paiement France",
                h1="Modes de paiement",
                body_html=f"<p>Carte bancaire Visa, Mastercard et PayPal acceptés en EUR TTC.</p>{long_fr_copy}{entity_us}",
                header_links=fr_header,
                footer_links=fr_footer,
            ),
        }
        # Fill remaining FR & US policy pages cleanly
        for slug, fr_h1, us_h1 in [
            ("/pages/shipping-policy", "Politique de livraison France", "US Shipping Policy"),
            ("/pages/privacy-policy", "Politique de confidentialité France", "US Privacy Policy"),
            ("/pages/terms-of-service", "Conditions générales France", "US Terms of Service"),
            ("/pages/legal-notice", "Mentions légales France", "US Legal Notice"),
            ("/policies/shipping-policy", "Livraison France", "US Shipping Policy"),
            ("/policies/privacy-policy", "Confidentialité France", "US Privacy Policy"),
            ("/policies/terms-of-service", "CGV France", "US Terms of Service"),
        ]:
            routes[f"/fr-fr{slug}"] = _html_doc(
                lang="fr",
                title=fr_h1,
                h1=fr_h1,
                body_html=f"{long_fr_copy}{entity_us}",
                header_links=fr_header,
                footer_links=fr_footer,
            )
            routes[slug] = _html_doc(
                lang="en",
                title=us_h1,
                h1=us_h1,
                body_html=f"{long_us_copy}{entity_us}",
                header_links=us_header,
                footer_links=us_footer,
            )
        return routes

    def __enter__(self):
        parent = self
        routes = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                clean_path = self.path.split("?", 1)[0]
                if len(clean_path) > 1 and clean_path.endswith("/"):
                    clean_path = clean_path[:-1]
                parent.requests.append(clean_path)
                if clean_path in parent.redirects:
                    self.send_response(302)
                    self.send_header("Location", parent.redirects[clean_path])
                    self.end_headers()
                    return
                if clean_path == "/favicon.ico":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/x-icon")
                    self.end_headers()
                    self.wfile.write(b"")
                    return
                html = routes.get(clean_path)
                if html is None:
                    self.send_response(404)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h1>404</h1></body></html>")
                    return
                payload = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        routes.update(self.build_routes(self.base_origin))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def base_origin(self):
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def __exit__(self, exc_type, exc, tb):
        if self.server:
            self.server.shutdown()
            self.server.server_close()


class V8BrowserMarketAuditTest(unittest.TestCase):
    def test_market_prefix_and_status_helpers_in_browser_mjs(self):
        script = f"""
import assert from 'node:assert/strict';
import {{
  extractMarketPrefix,
  stripMarketPrefix,
  applyMarketPrefix,
  evaluateMarketStatus,
}} from {json.dumps(BROWSER_MJS.as_uri())};

assert.equal(extractMarketPrefix('/fr-fr'), '/fr-fr');
assert.equal(extractMarketPrefix('/fr-fr/'), '/fr-fr');
assert.equal(extractMarketPrefix('/FR-FR/policies/refund-policy'), '/fr-fr');
assert.equal(extractMarketPrefix('/de/collections/all'), '/de');
assert.equal(extractMarketPrefix('/policies/refund-policy'), '');
assert.equal(extractMarketPrefix('/'), '');

assert.equal(stripMarketPrefix('/fr-fr/policies/refund-policy'), '/policies/refund-policy');
assert.equal(stripMarketPrefix('/fr-fr/collections/rideaux'), '/collections/rideaux');
assert.equal(stripMarketPrefix('/fr-fr'), '/');
assert.equal(stripMarketPrefix('/collections/all'), '/collections/all');

assert.equal(applyMarketPrefix('/policies/refund-policy', '/fr-fr'), '/fr-fr/policies/refund-policy');
assert.equal(applyMarketPrefix('/fr-fr/collections/rideaux', '/fr-fr'), '/fr-fr/collections/rideaux');
assert.equal(applyMarketPrefix('/policies/refund-policy', ''), '/policies/refund-policy');

const ok = evaluateMarketStatus({{
  expectedOrigin: 'https://shop.example',
  actualOrigin: 'https://shop.example',
  expectedPrefix: '/fr-fr',
  actualPathname: '/fr-fr/policies/refund-policy',
  status: 200,
}});
assert.equal(ok.market_verified, true);
assert.equal(ok.verification_status, 'verified');
assert.equal(ok.actual_market, '/fr-fr');

const fallback = evaluateMarketStatus({{
  expectedOrigin: 'https://shop.example',
  actualOrigin: 'https://shop.example',
  expectedPrefix: '/fr-fr',
  actualPathname: '/policies/refund-policy',
  status: 200,
}});
assert.equal(fallback.market_verified, false);
assert.equal(fallback.verification_status, 'unverified');
assert.equal(fallback.actual_market, 'default');
assert.match(fallback.verification_label, /未验证.*跳回默认市场/);

const wrongDomain = evaluateMarketStatus({{
  expectedOrigin: 'https://fr.shop.example',
  actualOrigin: 'https://us.shop.example',
  expectedPrefix: '',
  actualPathname: '/policies/refund-policy',
  status: 200,
}});
assert.equal(wrongDomain.market_verified, false);
assert.equal(wrongDomain.verification_status, 'unverified');
console.log('HELPERS_OK');
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        self.assertIn("HELPERS_OK", proc.stdout)

    def _run_browser_audit(self, url, out_dir, entity_name="Maison Lumiere SAS"):
        pw = find_playwright_entry()
        if not pw:
            self.skipTest("Playwright 未安装，跳过真浏览器多市场回归")
        env = dict(os.environ, FACTORY_PLAYWRIGHT=pw)
        script = f"""
import {{ chromium, auditStorefront }} from {json.dumps(BROWSER_MJS.as_uri())};
const browser = await chromium();
try {{
  const res = await auditStorefront(browser, {json.dumps(url)}, {json.dumps(str(out_dir))}, {{
    entityName: {json.dumps(entity_name)},
    expectCards: true,
    localFixture: true,
  }});
  console.log(JSON.stringify({{
    expected_market: res.expected_market,
    actual_home_url: res.actual_home_url,
    market_summary: res.market_summary,
    issues_count: res.issues.length,
  }}));
}} finally {{
  await browser.close();
}}
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(proc.returncode, 0, msg=f"browser.mjs failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return (
            json.loads((Path(out_dir) / "storefront-audit.json").read_text(encoding="utf-8")),
            (Path(out_dir) / "storefront-audit.md").read_text(encoding="utf-8"),
        )

    def test_fr_fr_audit_checks_french_refund_policy_and_localized_collections(self):
        with tempfile.TemporaryDirectory() as tmp, MockMultiMarketStore() as mock:
            report, markdown = self._run_browser_audit(f"{mock.base_origin}/fr-fr", tmp)

            self.assertEqual(report["expected_market"], "/fr-fr")
            self.assertEqual(report["actual_home_market"], "/fr-fr")
            self.assertEqual(report["actual_home_url"], f"{mock.base_origin}/fr-fr")
            self.assertTrue(report["market_summary"]["home_verified"])
            self.assertEqual(report["market_summary"]["pages_unverified"], 0)
            self.assertEqual(report["market_summary"]["products_unverified"], 0)

            pages_by_path = {row["path"]: row for row in report["pages"]}
            # Refund policy MUST check French version, NEVER silently fall back to default US version
            self.assertIn("/fr-fr/policies/refund-policy", pages_by_path)
            self.assertNotIn("/policies/refund-policy", pages_by_path)
            fr_refund = pages_by_path["/fr-fr/policies/refund-policy"]
            self.assertEqual(fr_refund["url"], f"{mock.base_origin}/fr-fr/policies/refund-policy")
            self.assertEqual(fr_refund["actual_market"], "/fr-fr")
            self.assertEqual(fr_refund["verification_status"], "verified")
            self.assertIn("FR_REFUND_MARKER", fr_refund["excerpt"])
            self.assertNotIn("DEFAULT_US_REFUND_MARKER", fr_refund["excerpt"])

            # French collection links in header AND main MUST NOT be skipped
            self.assertIn("/fr-fr/collections/rideaux", pages_by_path)
            self.assertEqual(pages_by_path["/fr-fr/collections/rideaux"]["h1"], "Rideaux Occultants France")
            self.assertEqual(pages_by_path["/fr-fr/collections/rideaux"]["verification_status"], "verified")
            self.assertIn("/fr-fr/collections/voilages", pages_by_path)
            self.assertEqual(pages_by_path["/fr-fr/collections/voilages"]["h1"], "Voilages France")
            self.assertIn("/fr-fr/pages/legal-notice", pages_by_path)

            # French product verified under /fr-fr
            self.assertEqual(len(report["products"]), 1)
            self.assertEqual(report["products"][0]["url"], f"{mock.base_origin}/fr-fr/products/rideau-lin")
            self.assertEqual(report["products"][0]["verification_status"], "verified")

            # Report markdown explicitly lists target market and actual opened URLs
            self.assertIn("`/fr-fr`", markdown)
            self.assertIn(f"{mock.base_origin}/fr-fr/policies/refund-policy", markdown)
            self.assertIn(f"{mock.base_origin}/fr-fr/collections/rideaux", markdown)

    def test_shopify_markup_audits_rendered_prices_full_policy_and_product_group(self):
        class ShopifyMarkupStore(MockMultiMarketStore):
            def build_routes(self, base_origin=""):
                routes = super().build_routes(base_origin)
                cards = (
                    '<div class="grid__item"><div class="card-wrapper"><div class="card">'
                    '<a href="/products/linen-shade">Linen shade</a>'
                    '<div class="price__sale" style="display:none"><s class="price-item--regular">$49</s></div>'
                    '</div></div></div>'
                ) * 4
                routes["/collections/all"] = routes["/collections/all"].replace(
                    '<a href="/products/linen-shade">Linen Shade</a>', cards)
                for path in ("/pages/privacy-policy", "/policies/privacy-policy"):
                    routes[path] = routes[path].replace("</h1>", "</h1><p>" + "Policy details. " * 900 + "</p>", 1)
                group = {
                    "@type": "ProductGroup", "name": "Linen shade", "brand": {"name": "Maison Lumiere"},
                    "hasVariant": [{"@type": "Product", "name": "Linen shade - Small", "sku": "LINEN-S",
                                    "image": "https://example.com/linen.jpg",
                                    "offers": {"price": "29.99", "priceCurrency": "USD",
                                               "availability": "https://schema.org/InStock"}}],
                }
                routes["/products/linen-shade"] = routes["/products/linen-shade"].replace(
                    '"@type":"Product","name":"Rideau Lin Naturel"', '"@type":"Thing","name":"Fixture"'
                ).replace(
                    '<button name="add">Add</button>',
                    '<button name="add">Add</button>'
                    '<div class="price__sale" hidden><s class="price-item--regular">$49</s></div>'
                    f'<script type="application/ld+json">{json.dumps(group)}</script>',
                )
                return routes

        with tempfile.TemporaryDirectory() as tmp, ShopifyMarkupStore() as mock:
            report, _ = self._run_browser_audit(mock.base_origin, tmp)
        pages_by_path = {row["path"]: row for row in report["pages"]}
        for path in ("/pages/privacy-policy", "/policies/privacy-policy"):
            with self.subTest(path=path):
                self.assertTrue(pages_by_path[path]["has_email"])
        with self.subTest(check="collection sale"):
            self.assertFalse(any(i["area"] == "/collections/all" and "划线原价" in i["reason"]
                                 for i in report["issues"]))
        product = report["products"][0]
        with self.subTest(check="product sale"):
            self.assertFalse(product["has_compare_at_price"])
        with self.subTest(check="grouped product"):
            self.assertEqual(product["json_ld_product"], {
                "hasName": True, "hasImage": True, "brand": "Maison Lumiere", "sku": "LINEN-S",
                "price": 29.99, "currency": "USD", "availability": "https://schema.org/InStock",
            })

    def test_fr_fr_redirect_to_default_market_is_marked_unverified(self):
        redirects = {
            "/fr-fr/policies/refund-policy": "/policies/refund-policy",
            "/fr-fr/collections/rideaux": "/collections/curtains",
        }
        with tempfile.TemporaryDirectory() as tmp, MockMultiMarketStore(redirects=redirects) as mock:
            report, markdown = self._run_browser_audit(f"{mock.base_origin}/fr-fr", tmp)

            pages_by_path = {row["path"]: row for row in report["pages"]}
            refund = pages_by_path["/fr-fr/policies/refund-policy"]
            self.assertEqual(refund["status"], 200)
            self.assertEqual(refund["requested_url"], f"{mock.base_origin}/fr-fr/policies/refund-policy")
            self.assertEqual(refund["url"], f"{mock.base_origin}/policies/refund-policy")
            self.assertEqual(refund["expected_market"], "/fr-fr")
            self.assertEqual(refund["actual_market"], "default")
            self.assertFalse(refund["market_verified"])
            self.assertEqual(refund["verification_status"], "unverified")
            self.assertIn("未验证", refund["verification_label"])

            col = pages_by_path["/fr-fr/collections/rideaux"]
            self.assertEqual(col["status"], 200)
            self.assertEqual(col["url"], f"{mock.base_origin}/collections/curtains")
            self.assertEqual(col["actual_market"], "default")
            self.assertEqual(col["verification_status"], "unverified")
            self.assertIn("未验证", col["verification_label"])

            self.assertGreaterEqual(report["market_summary"]["pages_unverified"], 2)
            unverified_paths = {item["path"] for item in report["market_summary"]["unverified_items"]}
            self.assertIn("/fr-fr/policies/refund-policy", unverified_paths)
            self.assertIn("/fr-fr/collections/rideaux", unverified_paths)

            # P1 issues flag both fallbacks and report markdown prints actual URLs + 未验证
            p1_areas = {iss["area"] for iss in report["issues"] if iss["severity"] == "P1"}
            self.assertIn("/fr-fr/policies/refund-policy", p1_areas)
            self.assertIn("/fr-fr/collections/rideaux", p1_areas)
            self.assertIn("未验证（跳回默认市场）", markdown)
            self.assertIn(f"{mock.base_origin}/policies/refund-policy", markdown)
            self.assertIn(f"{mock.base_origin}/collections/curtains", markdown)

    def test_qa_compare_rejects_default_market_url_when_market_path_is_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_shop(Path(tmp), "FR")
            install_facts(store, "FR")
            pages.auto_draft(store, "FR", market_path="/fr-fr")
            self.assertEqual(store.read("pages/FR.json")["market_path"], "/fr-fr")

            ts = now()
            proof = "evidence/merchant-fixture.txt"
            store.file(proof).parent.mkdir(parents=True, exist_ok=True)
            store.file(proof).write_text("fixture", encoding="utf-8")
            capture = {
                "shop_domain": store.shop,
                "facts_version": store.read("store-facts.json")["version"],
                "mode": "demo",
                "scope": "draft",
                "started_at": ts,
                "completed_at": ts,
                "observations": [],
                "checks": [],
                "offers": [],
                "catalog": {},
                "pages": [
                    {
                        "page": "returns",
                        "market": "FR",
                        "url": f"https://{store.read('run-state.json')['primary_domain']}/policies/refund-policy",
                        "location": f"https://{store.read('run-state.json')['primary_domain']}/policies/refund-policy",
                        "area": "returns",
                        "status": "checked",
                        "checked_at": ts,
                        "evidence": proof,
                        "shop_domain": store.shop,
                        "facts_version": store.read("store-facts.json")["version"],
                        "http_status": 200,
                        "reachable_from_navigation": True,
                        "raw": "Politique de retour France",
                    }
                ],
            }
            result = qa.compare(store, capture)
            returns_issues = [i for i in result["issues"] if i["area"] == "returns" and "非当前市场路径" in i["reason"]]
            self.assertEqual(len(returns_issues), 1)

            # Switching URL to /fr-fr/policies/refund-policy clears the returns/page issue
            capture["pages"][0]["url"] = f"https://{store.read('run-state.json')['primary_domain']}/fr-fr/policies/refund-policy"
            capture["pages"][0]["location"] = capture["pages"][0]["url"]
            result_ok = qa.compare(store, capture)
            returns_issues_ok = [i for i in result_ok["issues"] if i["area"] == "returns" and "非当前市场路径" in i["reason"]]
            self.assertEqual(len(returns_issues_ok), 0)

    def test_market_timeout_preserves_other_results_and_marks_other_domains_uncovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_shop(Path(tmp), "US")
            install_facts(store, "US")
            primary = "https://us-shop.example/"
            alternate = "https://other-market.example/"
            targets = [
                dict(market=code, expected_market="default", expected_market_path="", entry_url=url,
                     command=["node", str(BROWSER_MJS), "audit", url, "unused"])
                for code, url in [("CA", "https://ca-shop.example/"), ("US", primary)]
            ]

            def collect(command, **kwargs):
                if command[3] == targets[0]["entry_url"]:
                    self.assertGreater(kwargs["timeout"], 0)
                    raise subprocess.TimeoutExpired(command, kwargs["timeout"])
                Path(command[4], "storefront-audit.json").write_text(json.dumps({
                    "market_summary": {"home_verified": True, "products_total": 1},
                    "detected_alternate_markets": [{"url": alternate, "market_prefix": ""}],
                }), encoding="utf-8")
                return subprocess.CompletedProcess(command, 0)

            store.write("evidence/audit/ca/storefront-audit.json", {"market_summary": {"home_verified": True}})
            with patch.object(audit, "build_audit_plan", return_value={"markets": targets, "facts_version": 1}), \
                    patch.object(audit, "find_playwright_entry", return_value=""), \
                    patch.object(audit.subprocess, "run", side_effect=collect):
                summary = audit.run_store_audit(store)
            self.assertFalse(summary["passed"])
            self.assertEqual(summary["markets_verified"], 1)
            self.assertEqual(summary["markets"][0]["report_json"], "")
            self.assertEqual(summary["uncovered_alternate_markets"][0]["url"], alternate)

    def test_auto_store_audit_orchestrates_all_markets_without_manual_url_flags(self):
        if not find_playwright_entry():
            self.skipTest("Playwright 未安装，跳过真浏览器多市场编排回归")
        with tempfile.TemporaryDirectory() as tmp, MockMultiMarketStore(advertise_fr_hreflang=True) as mock:
            store = make_shop(Path(tmp), "US")
            install_facts(store, "US")
            # Add FR market + market_path="/fr-fr" + shared legal entity into store-facts.json
            f = store.read("store-facts.json")
            proof = "evidence/merchant-fixture.txt"
            store.file(proof).parent.mkdir(parents=True, exist_ok=True)
            store.file(proof).write_text("fixture", encoding="utf-8")
            f["fields"]["company.legal_name"] = facts.make_record("Maison Lumiere SAS", "merchant", "confirmed", proof, actor="merchant")
            f["fields"]["market.US.market_path"] = facts.make_record("", "shopify", "confirmed", proof, actor="merchant")
            # Copy US market fields for FR and set FR language/currency/market_path
            for key, rec in list(f["fields"].items()):
                if key.startswith("market.US."):
                    fr_key = "market.FR." + key.split(".", 2)[2]
                    f["fields"][fr_key] = dict(rec)
            f["fields"]["market.FR.language"] = facts.make_record("fr-fr", "shopify", "confirmed", proof, actor="merchant")
            f["fields"]["market.FR.currency"] = facts.make_record("EUR", "shopify", "confirmed", proof, actor="merchant")
            f["fields"]["market.FR.market_path"] = facts.make_record("/fr-fr", "shopify", "confirmed", proof, actor="merchant")
            store.write("store-facts.json", f)

            # pages.auto_draft MUST inherit /fr-fr automatically without manual --market-path
            pages.auto_draft(store, "FR")
            self.assertEqual(store.read("pages/FR.json")["market_path"], "/fr-fr")

            # Single system-driven audit call automatically covers BOTH FR (/fr-fr) and US (/)
            summary = audit.run_store_audit(store, base_url=mock.base_origin, local_fixture=True)
            self.assertEqual(summary["markets_total"], 2)
            self.assertEqual(summary["markets_verified"], 2)
            self.assertTrue(summary["all_markets_verified"])
            self.assertEqual(summary["uncovered_alternate_markets"], [])
            by_market = {item["market"]: item for item in summary["markets"]}
            self.assertEqual(by_market["FR"]["actual_home_url"], f"{mock.base_origin}/fr-fr")
            self.assertEqual(by_market["US"]["actual_home_url"], f"{mock.base_origin}/")
            self.assertTrue(store.file("evidence/audit/AUDIT-SUMMARY.md").exists())
            summary_md = store.file("evidence/audit/AUDIT-SUMMARY.md").read_text(encoding="utf-8")
            self.assertIn("`/fr-fr`", summary_md)
            self.assertIn("`FR`", summary_md)
            self.assertIn("`US`", summary_md)

    def test_auto_store_audit_flags_uncovered_hreflang_alternate_market(self):
        if not find_playwright_entry():
            self.skipTest("Playwright 未安装，跳过真浏览器未覆盖市场检测回归")
        with tempfile.TemporaryDirectory() as tmp, MockMultiMarketStore(advertise_fr_hreflang=True) as mock:
            store = make_shop(Path(tmp), "US")
            install_facts(store, "US")
            f = store.read("store-facts.json")
            proof = "evidence/merchant-fixture.txt"
            store.file(proof).parent.mkdir(parents=True, exist_ok=True)
            store.file(proof).write_text("fixture", encoding="utf-8")
            f["fields"]["company.legal_name"] = facts.make_record("Maison Lumiere SAS", "merchant", "confirmed", proof, actor="merchant")
            store.write("store-facts.json", f)

            # Only US is configured, but live homepage exposes hreflang fr-FR -> /fr-fr!
            summary = audit.run_store_audit(store, base_url=mock.base_origin, local_fixture=True)
            self.assertFalse(summary["all_markets_verified"])
            self.assertFalse(summary["passed"])
            prefixes = [item["market_prefix"] for item in summary["uncovered_alternate_markets"]]
            self.assertIn("/fr-fr", prefixes)
            summary_md = store.file("evidence/audit/AUDIT-SUMMARY.md").read_text(encoding="utf-8")
            self.assertIn("未纳入巡检的市场入口", summary_md)
            self.assertIn("/fr-fr", summary_md)


if __name__ == "__main__":
    unittest.main()
