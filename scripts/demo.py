#!/usr/bin/env python3
"""Synthetic store fixtures and local end-to-end rehearsal. No remote stores are used."""
import argparse
import os
import html
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared import actions, delivery, design, facts, pages, qa, rules, state
from shared.storage import Store, dump, now

STORES = {
    "FR": dict(brand="Atelier Rivage", legal="Atelier Rivage Démonstration SAS", origin="CN", currency="EUR",
               language="fr", registered="FR", title="Bol Sable", category="ceramiques", layout="split",
               colors=("#ece4d8", "#28211b"), domain="atelier-rivage.example", price="28.00"),
    "US": dict(brand="Field Notes Supply", legal="Field Notes Supply Demo LLC", origin="US", currency="USD",
               language="en", registered="US", title="Trail Organizer", category="trail-kits", layout="image-first",
               colors=("#173b34", "#f5f0d9"), domain="field-notes.example", price="36.00"),
}
POLICY_LABELS = {
    "FR": {"shipping": "Livraison", "returns": "Retours", "about": "L’atelier", "contact": "Contact",
           "legal": "Mentions légales", "withdrawal": "Rétractation", "privacy": "Confidentialité",
           "terms": "Conditions de vente", "payment": "Paiement", "faq": "Questions fréquentes"},
    "US": {"shipping": "Shipping", "returns": "Returns", "about": "About", "contact": "Contact",
           "privacy": "Privacy", "terms": "Terms", "payment": "Payment", "faq": "FAQ"},
}
FIXTURE_DIR = Path(os.environ.get("FACTORY_FIXTURE_DIR", ROOT / "output/demo-site"))


def make_shop(path, country):
    return Store(path, f"test-factory-{country.lower()}.myshopify.com")


def install_facts(store, country):
    shop = STORES[country]
    state.initialize(store, shop["domain"], "demo")
    prefix = f"market.{country}."
    proposal = rules.shipping_proposal(shop["origin"], country, shop["currency"])
    store.text("evidence/merchant-fixture.txt", "Fictitious source and employee confirmation fixture.\n")
    store.text("evidence/private-return-address.txt", "Adresse fictive, 1 rue de Démonstration")
    store.text("evidence/private-warehouse.txt", "Fictitious location fixture.")
    values = {
        "company.legal_name": shop["legal"], "company.jurisdiction": "France" if country == "FR" else "US / Oregon",
        "company.registration_country": shop["registered"], "company.entity_type": "SAS" if country == "FR" else "LLC",
        "company.registration_id": "DEMO-0001", "company.registered_address": "1 Demo Row",
        "company.public_contact_address": "1 Demo Row", "company.phone": "+1 202 555 0134" if country == "US" else "+33 1 99 00 00 01",
        "company.support_email": f"hello@{shop['domain']}", "brand.display_name": shop["brand"],
        "payment.enabled_methods": ["Visa", "Mastercard"], "payment.live_enabled": True,
    }
    scoped = {
        "payment_methods": ["Visa", "Mastercard"],
        "language": shop["language"], "currency": shop["currency"], "shipping.origin_country": shop["origin"],
        "shipping.warehouse_ref": "evidence/private-warehouse.txt", "shipping.carriers": proposal["carriers"],
        "shipping.handling_days": proposal["handling_days"], "shipping.transit_days": proposal["transit_days"],
        "shipping.business_days": (["Du lundi au vendredi"] if country == "FR" else ["Monday to Friday"]),
        "shipping.cutoff": {"time": "15:00", "timezone": "Asia/Shanghai" if country == "FR" else "America/Los_Angeles"},
        "shipping.fee": {"amount": proposal["fee_amount"], "currency": shop["currency"]},
        "shipping.duties": "Les taxes et droits applicables sont inclus au paiement. Aucun supplément à la livraison." if country == "FR" else "Applicable sales tax is shown at checkout.",
        "returns.window_days": 30, "returns.starts_from": "la livraison" if country == "FR" else "delivery",
        "returns.method": "contacter le service client" if country == "FR" else "contact support",
        "returns.address_ref": "evidence/private-return-address.txt",
        "returns.shipping_payer": "l’acheteur" if country == "FR" else "buyer",
        "returns.conditions": "état d’origine" if country == "FR" else "original condition",
        "returns.exclusions": "aucune exclusion supplémentaire" if country == "FR" else "no additional exclusions",
        "returns.refund_timeline": "5 jours ouvrés après inspection" if country == "FR" else "5 business days after inspection",
        "returns.refund_method": "le moyen de paiement d’origine" if country == "FR" else "the original payment method",
    }
    values.update({prefix + key: value for key, value in scoped.items()})
    record = lambda val: facts.make_record(val, "merchant", "confirmed", "evidence/merchant-fixture.txt", actor="演练员工")
    if not store.read("store-facts.json")["version"]:
        facts.update(store, {key: record(val) for key, val in values.items()}, 0)
    return store.read("store-facts.json")


def blueprint(store, country):
    shop = STORES[country]
    fr = country == "FR"
    paint = dict(background=shop["colors"][0], foreground=shop["colors"][1])
    story = lambda role, layout, heading, body, links=[]: dict(role=role, layout=layout, heading=heading,
                                                              body=body, links=links, **paint)
    hero = story("hero", shop["layout"], "La table au naturel" if fr else "Pack lighter. Find it faster.",
                 "Des formes simples pour les repas de tous les jours." if fr else
                 "A place for the small essentials that tend to disappear in your pack.",
                 [dict(label="Voir les céramiques" if fr else "Explore trail kits",
                       url=f"/collections/{shop['category']}")])
    collection = dict(role="collection", collection=shop["category"], heading="Objets pour la table" if fr else
                      "Build your kit", columns=3 if fr else 4)
    feature = story("story" if fr else "guide", "stack" if fr else "grid",
                    "Autour de la table" if fr else "Start with an overnight kit",
                    "Choisissez par forme et par usage." if fr else "Group your small items before packing.")
    detail = story("story", "grid" if fr else "stack", "Conseils d’entretien" if fr else "How it fits in your pack",
                   "Lavez à la main et laissez sécher à l’air libre." if fr else "Use the zip pocket for your small items.")
    return dict(shop_domain=store.shop, facts_version=store.read("store-facts.json")["version"], mode="original",
                home=[hero, collection, feature] if fr else [hero, feature, collection],
                brief=dict(audience="Tableware collectors" if fr else "Overnight hikers",
                    category=shop["category"], art_direction="Natural clay and side light" if fr else "Equipment flat lays",
                    navigation="Shop by vessel" if fr else "Shop by kit",
                    product_focus="Glaze and care" if fr else "Dimensions and pocket access",
                    mobile="Preserve rim details" if fr else "Show the full packed organizer"),
                visual_system=dict(paper=shop["colors"][0], ink=shop["colors"][1],
                    accent="#5f3527" if fr else "#e7eb99", on_accent="#ffffff" if fr else "#173b34",
                    heading_font="editorial-serif" if fr else "humanist-sans", body_font="system-sans",
                    spacing="generous" if fr else "compact", button_shape="soft" if fr else "square"),
                discovery=dict(columns_desktop=3 if fr else 4, columns_mobile="2", image_ratio="adapt" if fr else "square"),
                product_gallery="thumbnail" if fr else "stacked", product_contact_page="contact",
                product_details=dict(heading="Détails du produit" if fr else "Product details", rows=[
                    dict(key="material", label="Matière" if fr else "Material"),
                    dict(key="care", label="Entretien" if fr else "Care"),
                    dict(key="dimensions", label="Dimensions"),
                ]),
                product_story=detail)


def local_page_inputs(store, country):
    fr = country == "FR"
    labels = POLICY_LABELS[country]
    def section(fr_title, en_title, fr_copy, en_copy):
        return dict(heading=fr_title if fr else en_title,
                    paragraphs=[fr_copy if fr else en_copy])

    content = {
        "about": {
            "merchant": section("Notre atelier", "The shop",
                "{{brand.display_name}} est exploité par {{company.legal_name}}.",
                "{{brand.display_name}} is operated by {{company.legal_name}}."),
            "assortment": section("Notre collection", "What we carry",
                "Découvrez des bols et objets pour les repas de tous les jours.",
                "Explore organizers and small storage items for trail kits."),
        },
        "contact": {"support": section("Service client", "Customer support",
            "Écrivez à {{company.support_email}} ou appelez le {{company.phone}}. Pour nous écrire par courrier : {{company.public_contact_address}}.",
            "Email {{company.support_email}} or call {{company.phone}}. Our mailing address is {{company.public_contact_address}}.")},
        "shipping": {
            "route": section("Origine et transporteur", "Where orders ship from",
                "Expédition depuis {{market.shipping.origin_country}}. Transporteur : {{market.shipping.carriers}}.",
                "Ships from {{market.shipping.origin_country}} with {{market.shipping.carriers}}."),
            "timing": section("Préparation et transport", "Handling and transit",
                "Préparation : {{market.shipping.handling_days}} jours ouvrés. Transport : {{market.shipping.transit_days}} jours ouvrés. {{market.shipping.business_days}}. Heure limite : {{market.shipping.cutoff}}.",
                "Handling: {{market.shipping.handling_days}} business days. Transit: {{market.shipping.transit_days}} business days. {{market.shipping.business_days}}. Cutoff: {{market.shipping.cutoff}}."),
            "charges": section("Frais de livraison", "Shipping costs",
                "Livraison standard : {{market.shipping.fee}}. Taxes et droits : {{market.shipping.duties}}.",
                "Standard shipping: {{market.shipping.fee}}. Taxes and duties: {{market.shipping.duties}}."),
        },
        "returns": {
            "eligibility": section("Articles admissibles", "Eligibility",
                "Pour un retour commercial, vous avez {{market.returns.window_days}} jours à compter de {{market.returns.starts_from}}. Condition : {{market.returns.conditions}}. Exclusions : {{market.returns.exclusions}}.",
                "You have {{market.returns.window_days}} days from {{market.returns.starts_from}}. Condition: {{market.returns.conditions}}. Exclusions: {{market.returns.exclusions}}."),
            "request": section("Demander un retour", "Start a return",
                "Pour demander un retour : {{market.returns.method}} à {{company.support_email}}. Frais de renvoi à la charge de {{market.returns.shipping_payer}}.",
                "To start a return, {{market.returns.method}} at {{company.support_email}}. Return shipping is paid by the {{market.returns.shipping_payer}}."),
            "refund": section("Remboursement", "Refunds",
                "Le remboursement prend {{market.returns.refund_timeline}} et revient sur {{market.returns.refund_method}}.",
                "Refunds take {{market.returns.refund_timeline}} and go to {{market.returns.refund_method}}."),
        },
        "privacy": {
            "controller": section("Responsable", "Who handles your data",
                "{{company.legal_name}} répond aux questions à {{company.support_email}}.",
                "{{company.legal_name}} answers privacy questions at {{company.support_email}}."),
            "collection": section("Données recueillies", "Data we collect",
                "La commande utilise les coordonnées, l’adresse de livraison et les articles sélectionnés.",
                "The order uses your contact information, delivery address and selected items."),
            "purposes": section("Utilisation", "How we use data",
                "Nous utilisons les informations de commande pour traiter l’achat et fournir une assistance.",
                "We use order information to fulfill purchases and provide customer support."),
            "sharing": section("Destinataires", "Service providers",
                "Le transporteur reçoit les coordonnées nécessaires à la livraison.",
                "The carrier receives the contact details needed for delivery."),
            "cookies": section("Cookies", "Cookies",
                "Le panier et le paiement utilisent des cookies de session nécessaires.",
                "Cart and checkout use essential session cookies."),
            "retention": section("Conservation", "Retention",
                "Les informations de transaction sont conservées selon les obligations de comptabilité applicables.",
                "Transaction information is kept according to applicable accounting requirements."),
            "rights": section("Vos demandes", "Privacy requests",
                "Contactez le service client pour demander l’accès ou la correction de vos informations.",
                "Contact support to request access to or correction of your information."),
        },
        "terms": {
            "seller": section("Le vendeur", "Seller",
                "{{company.legal_name}} est le vendeur. Pour nous joindre : {{company.support_email}}.",
                "{{company.legal_name}} is the seller. Questions can be sent to {{company.support_email}}."),
            "orders": section("Commande", "Orders",
                "Vérifiez l’article, la quantité et l’adresse avant de confirmer la commande.",
                "Check the item, quantity, and address before confirming your order."),
            "prices": section("Prix et paiement", "Prices and payment",
                "Le récapitulatif affiche le prix, les frais applicables et le total avant paiement.",
                "Your order summary shows the price, applicable charges and total before payment."),
            "delivery": section("Livraison", "Delivery",
                "Consultez la politique de livraison pour vérifier les délais et les frais.",
                "If we cannot ship within the promised time, we will notify you and give you the option of a delay or cancellation with a refund."),
            "returns": section("Retours", "Returns",
                "La politique de retour décrit les démarches et le remboursement.",
                "The return policy explains how to request a return and how refunds are handled."),
            "rights": section("Droits des clients", "Customer rights",
                "Si votre bol présente un défaut de conformité, contactez le vendeur pour demander sa mise en conformité au titre de la garantie légale. Les conditions de notre offre de retour commercial ne limitent pas ce droit.",
                "Mandatory consumer protections continue to apply."),
        },
        "payment": {
            "methods": section("Moyens acceptés", "Accepted methods",
                "Pour ce marché, les moyens acceptés sont {{market.payment_methods}}.",
                "We accept {{market.payment_methods}} for this market."),
            "checkout": section("Avant paiement", "Before you pay",
                "Vous pouvez vérifier votre panier et le montant total avant de payer.",
                "You can review your cart and the full order total before payment."),
        },
        "faq": {
            "delivery": section("Quand recevrai-je mon colis ?", "When should my order arrive?",
                "La préparation prend {{market.shipping.handling_days}} jours ouvrés, puis le transport prend {{market.shipping.transit_days}} jours ouvrés.",
                "Handling takes {{market.shipping.handling_days}} business days, followed by {{market.shipping.transit_days}} business days in transit."),
            "returns": section("Comment faire un retour ?", "How do I return my order?",
                "Pour demander le retour : {{market.returns.method}} dans les {{market.returns.window_days}} jours suivant {{market.returns.starts_from}}.",
                "To request a return, {{market.returns.method}} within {{market.returns.window_days}} days of {{market.returns.starts_from}}."),
            "payment": section("Comment puis-je payer ?", "How can I pay?",
                "Les modes disponibles dans ce marché sont {{market.payment_methods}}.",
                "The available methods in this market are {{market.payment_methods}}."),
            "support": section("Comment nous contacter ?", "How do I reach support?",
                "Envoyez vos questions à {{company.support_email}} en indiquant votre numéro de commande si utile.",
                "Email {{company.support_email}} and include your order number when relevant."),
        },
        "legal": {
            "identity": section("Éditeur du site", "Site operator",
                "{{company.legal_name}} est immatriculée dans la juridiction {{company.jurisdiction}} sous le numéro {{company.registration_id}}.",
                "{{company.legal_name}} is registered in {{company.jurisdiction}} under {{company.registration_id}}."),
            "contact": section("Nous joindre", "Business contact",
                "Courriel : {{company.support_email}}. Adresse de contact : {{company.public_contact_address}}.",
                "Email: {{company.support_email}}. Contact address: {{company.public_contact_address}}."),
        },
        "withdrawal": {
            "scope": section("Champ d’application", "", "Ce droit concerne les clients consommateurs et les contrats auxquels il s’applique.", ""),
            "deadline": section("Délai légal", "", "Pour les commandes concernées, vous disposez de quatorze jours à compter de la réception du bien pour nous informer de votre décision.", ""),
            "procedure": section("Comment exercer le droit", "", "Envoyez une déclaration de votre décision à {{company.support_email}}.", ""),
            "effects": section("Après votre déclaration", "", "Le service client transmet les étapes de renvoi et les modalités de remboursement.", ""),
        },
    }
    sample = {key: dict(title=label, handle="about-us" if key == "about" else key, sections=content[key])
              for key, label in labels.items()}
    applicability = {key: dict(status="required" if fr else "not_applicable",
        source_url="https://rules.example/fixture", checked_at=now(), rationale="Marché fictif pour l’exercice.")
        for key in ("legal", "withdrawal")}
    return dict(shop_domain=store.shop, facts_version=store.read("store-facts.json")["version"],
            country=country, language=STORES[country]["language"], market_path="", market_applicability=applicability,
            pages=sample, display_labels={"market.shipping.origin_country": {"text": "Chine" if fr else "United States"}})


def local_pages(store, country):
    return pages.render(store, local_page_inputs(store, country), country)


def html_doc(shop, body, country, old=False, product=False):
    fr = country == "FR"
    nav = "".join(f'<a href="{key}.html">{title}</a>' for key, title in POLICY_LABELS[country].items())
    brand = "Old Demo Merchant" if old else shop["brand"]
    return f'''<!doctype html>
<html lang="{shop["language"]}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{shop["brand"]} • fixture</title><link rel="stylesheet" href="../fixture.css"></head>
<body><div class="fixture">{"Boutique fictive · démonstration" if fr else "Fictional store · rehearsal"}</div>
<header><a class="wordmark" href="index.html">{shop["brand"]}</a>
<details class="menu"><summary aria-label="Menu">Menu</summary><nav aria-label="Menu">{nav}</nav></details>
<nav class="desktop">{nav}</nav></header><main>{body}</main>
<footer><strong>{brand}</strong><div>{nav}</div></footer>
</body></html>'''


def html_story(block):
    bg, fg = block["background"], block["foreground"]
    link = block.get("links", [])
    tag = "h1" if block["role"] == "hero" else "h2"
    inf = f'<{tag}>{html.escape(block["heading"])}</{tag}><p>{html.escape(block["body"])}</p>'
    if link:
        inf += f'<a class="sf-story__link" href="collection.html">{html.escape(link[0]["label"])}</a>'
    logo = '<div class="sf-story__media"><img src="../imagegen-ceramics-logo.jpg" alt=""></div>' if block["role"] == "hero" and block["layout"] == "split" else ""
    return f'<section data-sf-region="{block["role"]}" class="sf-story sf-story--{block["layout"]}" style="--sf-bg:{bg};--sf-ink:{fg}"><div class="sf-story__content">{inf}</div>{logo}</section>'


def site(store, country, output):
    shop = STORES[country]
    base = output / country.lower()
    base.mkdir(parents=True, exist_ok=True)
    settings = blueprint(store, country)
    fr = country == "FR"
    data = local_pages(store, country)
    for key, page in data.items():
        body_html = page["body_html"]
        for related, target in data.items():
            body_html = body_html.replace(f'href="{target["path"]}"', f'href="{related}.html"')
        native = key in pages.POLICY_HANDLES
        css = "policy shopify-policy__container" if native else "policy information"
        visible_body = f'<div class="shopify-policy__body"><div class="rte">{body_html}</div></div>' if native else body_html
        body = f'<article class="{css}"><div class="shopify-policy__title"><h1>{html.escape(page["title"])}</h1></div>{visible_body}</article>' 
        (base / f"{key}.html").write_text(html_doc(shop, body, country), encoding="utf-8")
        if key == "shipping" and fr:
            wrong = body.replace("Expédition depuis Chine", "Expédition depuis USA")
            (base / "shipping-before.html").write_text(html_doc(shop, wrong, country, old=True), encoding="utf-8")
    collection = f'<section class="information" data-sf-region="collection"><h2>{"Nos céramiques" if fr else "Trail kits"}</h2><a href="product.html">{shop["title"]}</a></section>'
    home = "".join(collection if block["role"] == "collection" else html_story(block) for block in settings["home"])
    (base / "index.html").write_text(html_doc(shop, home, country), encoding="utf-8")
    (base / "collection.html").write_text(html_doc(shop, collection, country), encoding="utf-8")
    search_label = "Rechercher" if fr else "Search"
    empty_label = "Aucun résultat" if fr else "No results"
    search = f"""<article class="information"><h1>{search_label}</h1>
<form><label>{search_label} <input type="search" name="q"></label><button>{search_label}</button></form>
<a data-match hidden href="product.html">{html.escape(shop["title"])}</a>
<p data-empty hidden>{empty_label}</p></article>
<script>
const term = new URLSearchParams(location.search).get('q') || '';
const link = document.querySelector('[data-match]');
link.hidden = !term || !link.textContent.toLowerCase().includes(term.trim().toLowerCase());
document.querySelector('[data-empty]').hidden = !term || !link.hidden;
document.querySelector('[type=search]').value = term;
</script>"""
    (base / "search.html").write_text(html_doc(shop, search, country), encoding="utf-8")
    has_bowl = fr and (output / "bol-reference.png").exists()
    gallery = ""
    if has_bowl:
        gallery = """<figure class="pdp-media"><img data-product-image src="../bol-reference.png" alt="Bol ivoire avec un liseré orange" width="1254" height="1254">
          <div class="gallery-controls"><button type="button" data-image="../bol-reference.png" aria-pressed="true">Studio</button>
          <button type="button" data-image="../bol-background.png" aria-pressed="false">Fond sable</button></div></figure>"""
    for old in (True, False):
        body = f'''<section class="pdp information" data-sf-region="product">
{gallery}
<div class="pdp-buybox"><p class="breadcrumbs"><a href="collection.html">{"Céramiques" if fr else "Trail kits"}</a></p>
<h1>{shop["title"]}</h1><p class="pdp-price">{shop["price"]} {shop["currency"]}</p>
<p>{"Bol en céramique ivoire au bord peint. Une pièce par commande." if fr else "A zip pouch to keep small essentials together in your trail kit."}</p>
<label>{"Format" if fr else "Color"} <select data-variant>
<option value="standard">{"Un bol" if fr else "Olive"}</option><option value="alternate">{"Série limitée" if fr else "Ink"}</option>
<option value="sold-out">{"En rupture" if fr else "Out of stock"}</option></select></label>
<button type="button" data-buy class="buy{' broken-buy' if old else ''}">{"Ajouter au panier" if fr else "Add to cart"}</button>
<!-- sf-support --></div></section><!-- sf-detail -->
<script>
document.querySelector('[data-variant]').addEventListener('change', event => {{
  document.querySelector('[data-buy]').disabled = event.target.value === 'sold-out';
}});
document.querySelector('[data-buy]').addEventListener('click', () => {{
  const variant = document.querySelector('[data-variant]').value;
  window.location.href = 'cart.html?variant=' + encodeURIComponent(variant);
}});
document.querySelectorAll('[data-image]').forEach(button => button.addEventListener('click', () => {{
  document.querySelector('[data-product-image]').src = button.dataset.image;
  document.querySelectorAll('[data-image]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
}}));
</script>''' + html_story(settings["product_story"])
        (base / ("product-before.html" if old else "product.html")).write_text(html_doc(shop, body, country, old=old), encoding="utf-8")
    (base / "cart.html").write_text(html_doc(shop, '<article class="information"><h1>Cart · rehearsal</h1>'
        '<p data-cart-variant></p><a href="checkout.html">Checkout</a></article><script>'
        "document.querySelector('[data-cart-variant]').textContent = new URLSearchParams(location.search).get('variant') || '';</script>", country), encoding="utf-8")
    (base / "checkout.html").write_text(html_doc(shop, '<article class="information"><h1>Checkout · rehearsal</h1><p>Visa · Mastercard</p></article>', country), encoding="utf-8")
    (base / "login.html").write_text(html_doc(shop, '<article class="information"><h1>Sign in to the demo admin</h1></article>', country), encoding="utf-8")
    return base


def fixture_browser_audit(store, capture):
    """Provide browser readbacks for local tests simulating the live workflow."""
    state_data = store.read("run-state.json")
    version = store.read("store-facts.json")
    assert store.shop.startswith("test-") and state_data["primary_domain"].endswith(".example")
    ref_base = f"evidence/audit/fixture-{capture['scope']}"
    markets = []
    for market in capture["enabled_markets"]:
        report = f"{ref_base}/{market.lower()}.json"
        values = facts.confirmed(version)
        prefix = str(values.get(f"market.{market}.market_path") or "").rstrip("/")
        if store.file(f"pages/{market}.json").is_file():
            prefix = store.read(f"pages/{market}.json").get("market_path") or prefix
        refund = values.get(f"market.{market}.returns.refund_timeline", "")
        receipt = values.get(f"market.{market}.returns.refund_receipt_timeline", "")
        entries = []
        for row in capture["pages"]:
            if row["market"] == market and row["page"] in {"shipping", "returns"}:
                if row["page"] == "returns":
                    body = f"{row['raw']}. Refund processing: {refund}. {receipt}"
                    native = "refund-policy"
                else:
                    h_min, h_max = values[f"market.{market}.shipping.handling_days"]
                    t_min, t_max = values[f"market.{market}.shipping.transit_days"]
                    body = f"{row['raw']}. Handling {h_min}–{h_max} days. Transit {t_min}–{t_max} days."
                    native = "shipping-policy"
                source = {"url": row["url"], "status": 200, "market_verified": True, "policy_text": body}
                entries.extend([source, dict(source, url=f"https://{state_data['primary_domain']}{prefix}/policies/{native}")])
        store.write(report, {"pages": entries})
        markets.append({"market": market, "report_json": report})
    ref = f"{ref_base}/audit-summary.json"
    store.write(ref, dict(shop_domain=store.shop, primary_domain=state_data["primary_domain"],
                          facts_version=version["version"], content_generation=state_data.get("content_generation", 0),
                          scope="public" if capture["scope"] == "public" else "preview",
                          checked_at=capture["completed_at"], markets=markets,
                          passed=True, all_markets_verified=True, blocking_issues=[]))
    capture["browser_audit"] = ref


def capture(store, country, scope, browser=None, corrupt=False):
    shop = STORES[country]
    host = shop["domain"]
    version = store.read("store-facts.json")["version"]
    stamp = now()
    proof_file = "evidence/merchant-fixture.txt"
    primary = f"https://{host}"
    if browser:
        store.write("evidence/browser-readback.json", browser)
        proof_file = "evidence/browser-readback.json"
    def proof(surface, value, area=None, **extra):
        location = "Shopify 后台 / 演练控件" if surface in {"admin", "email_preview"} else f"{primary}/{surface}"
        return dict(shop_domain=store.shop, facts_version=version, checked_at=stamp, status="checked",
                    evidence=proof_file, area=area or surface, raw=value, location=location, **extra)
    observations = []
    for key, val in facts.confirmed(store.read("store-facts.json")).items():
        for surface in facts.spec(key)[1].split():
            market = None if surface in {"admin", "email_preview"} else country
            wrong = corrupt and key.endswith("shipping.origin_country") and surface == "shipping"
            observed = ("USA" if wrong else val)
            raw = browser["shipping_before" if corrupt else "shipping_after"] if browser and surface == "shipping" and key.endswith("shipping.origin_country") else str(observed)
            observation = dict(proof(surface, raw), field=key, surface=surface, market=market, value=observed)
            if surface == "shipping" and key.endswith("shipping.origin_country"):
                observation.update(location=f"{primary}/policies/shipping-policy", area="配送政策 / 发货地")
            observations.append(observation)
    checks = [dict(proof("home", "演练断言"), check=key, market=country, passed=key != "seo")
              for key in qa.FUNCTIONAL]
    checks.extend([
        dict(proof("home", "演练首页", "homepage"), check="homepage", market=country, passed=True,
             viewports=[1440, 390], shopping_url=f"{primary}/collections/demo-collection", destination_status=200,
             product_opened=True, result_variant_id="variant-demo-1", hero_text=shop["brand"], shopping_label=shop["title"],
             buying_guide_text="Fictional buying guide"),
        dict(proof("home", "演练页脚", "footer"), check="footer", market=country, passed=True,
             viewports=[1440, 390], email_link_ok=True, phone_link_ok=True,
             opened_links=["about", "contact", "shipping", "returns", "privacy", "terms"]),
    ])
    for row in checks:
        if row["check"] == "checkout":
            row.update(area="checkout", payment_step_reached=True, blocking_errors=[],
                       checkout_logo_ok=True, checkout_policies_verified=True)
        if row["check"] in {"collection", "search"}:
            row.update(result_variant_id="variant-demo-1", opened_product=True)
            if row["check"] == "search":
                row.update(query=shop["title"], empty_state_checked=True)
            else:
                row.update(collection_handle="demo-collection")
    if browser and country == "FR":
        for row in checks:
            if row["check"] in {"mobile_buy", "claims"}:
                before, sample = ("before" if corrupt else "after"), row["check"]
                row["passed"] = browser[f"{sample}_{before}_pass"]
                row["raw"] = browser[f"{sample}_{before}_raw"]
                row["location"] = f"{primary}/{'products/sample' if sample == 'mobile_buy' else 'policies/shipping-policy'}"
                row["area"] = "390px 商品购买按钮" if sample == "mobile_buy" else "页脚商家品牌"
                row["desired"] = "购买按钮完整位于 390px 视口内" if sample == "mobile_buy" else shop["brand"]
    pages_seen = []
    for key in POLICY_LABELS[country]:
        row = proof(f"policies/{key}", f"Demo page content: {key}")
        pages_seen.append(dict(row, page=key, market=country, url=row["location"], http_status=200,
                               reachable_from_navigation=True))
    variant = "variant-demo-1"
    surfaces = ("admin", "product", "collection", "cart", "checkout")
    offers = [dict(proof(surface, shop["price"]), market=country, variant_id=variant, surface=surface,
                   price={"amount": shop["price"], "currency": shop["currency"]}, availability="in stock")
              for surface in surfaces]
    result = dict(shop_domain=store.shop, facts_version=version, mode="demo", scope=scope, theme_id=f"demo-{country}",
                enabled_markets=[country], started_at=stamp, completed_at=stamp, observations=observations, checks=checks, pages=pages_seen,
                offers=offers, catalog={country: dict(proof("admin", variant), variants=[variant], total=1)},
                required_pages_by_market={country: ["legal", "withdrawal"] if country == "FR" else []})
    if store.read("run-state.json")["mode"] == "live":
        fixture_browser_audit(store, result)
    return result


def rehearsal(store, country, browser=None):
    shop = STORES[country]
    install_facts(store, country)
    evidence = ["evidence/merchant-fixture.txt"]
    run = store.read("run-state.json")
    if state.route(store)["next_phase"] is None and store.file("evidence/flow.json").is_file():
        return store.read("evidence/flow.json")["phases"]
    version = store.read("store-facts.json")["version"]
    flow = []
    for key, title in state.PHASES:
        route = state.route(store)
        if route["next_phase"] is None:
            break
        if key != route["next_phase"]:
            continue
        if key == "connect":
            state.phase(store, key, "blocked", "Codex", next_action="演练会话失效，重新登录同一个店铺")
            state.route(store, command="暂停")
            assert state.route(store)["next_phase"] is None
            assert state.route(store, menu="2", command="继续")["next_phase"] == "connect"
        if key in state.GATES:
            state.phase(store, key, "needs_approval", "Codex", evidence=evidence)
            state.approve(store, state.GATES[key], "演练员工", evidence[0], version, f"demo-{country}")
        if key == "setup":
            previous = {"shipping_origin": "unknown"}
            desired = {"shipping_origin": shop["origin"]}
            task = actions.prepare(store, "shipping", country, previous, desired, "演练后台 / 运费", evidence[0])
            actions.verify(store, task["id"], desired, evidence[0], now())
            assert actions.prepare(store, "shipping", country, desired, desired, "演练后台 / 运费", evidence[0])["status"] == "verified"
        if key == "qa":
            if country == "FR":
                before = qa.scan_and_save(store, capture(store, country, "draft", browser=browser, corrupt=True))
                store.write("evidence/qa-before.json", before)
                assert before["counts"]["P1"] >= 1
                after = capture(store, country, "draft", browser=browser)
                after["repairs"] = {row["issue_id"]: ["模拟修正页面内容并刷新复验"] for row in before["issues"]
                                    if row["severity"] == "P1"}
            else:
                after = capture(store, country, "draft")
            report = qa.scan_and_save(store, after)
            assert report["passed"]
        if key == "public":
            public = qa.scan_and_save(store, capture(store, country, "public", browser=browser))
            assert public["passed"]
        if key == "gmc":
            delivery.export(store)
        state.phase(store, key, "done_verified", "Codex", evidence=evidence)
        flow.append({"phase": title, "after": state.route(store)["next_phase"]})
    store.write("evidence/flow.json", dict(mode=run["mode"], country=country, phases=flow))
    return flow


def main():
    p = argparse.ArgumentParser()
    p.add_argument("job", choices=["prepare", "rehearse"])
    p.add_argument("--dawn", type=Path)
    p.add_argument("--browser-evidence", type=Path)
    p.add_argument("--store-root", type=Path, default=ROOT / "stores-private")
    args = p.parse_args()
    private = args.store_root
    if args.job == "prepare":
        assets = ROOT / "templates/dawn/assets"
        css = (assets / "sf-story.css").read_text(encoding="utf-8") + (assets / "sf-policy.css").read_text(encoding="utf-8")
        css += """
*{box-sizing:border-box}
html{font-size:10px}body{margin:0;font:1.6rem/1.6 system-ui;color:#242521;background:#fbfaf7}
.fixture{padding:.4rem;text-align:center;background:#273a32;color:#fff;font-size:1.2rem}
header,footer{padding:1.5rem clamp(1.2rem,4vw,6rem);border-bottom:1px solid #d7d4ca}
header{display:flex;gap:2rem;justify-content:space-between;align-items:baseline}
a{color:inherit}nav a,footer a{margin-right:1rem;display:inline-block;min-height:44px;padding:.5rem}
.wordmark{font-size:2rem;font-weight:700;text-decoration:none}
.menu{display:none}.information{max-width:76rem;margin:0 auto;padding:4rem 2rem;min-height:30rem}
.information h1{font-size:clamp(3rem,6vw,5rem);line-height:1.1}.buy{display:block;width:max-content;padding:1.4rem 2rem;background:#273a32;color:white;margin-block:1rem}
@media(max-width:850px){.desktop{display:none}.menu{display:block}.menu nav a{display:block}}

.policy.information{max-width:65rem}.policy.information h2{font-size:2rem;margin-top:2.8rem}.policy ul{padding-inline-start:2rem}.policy li a{display:inline-block;padding-block:.7rem}
.pdp{max-width:120rem;display:grid;gap:clamp(2rem,4vw,6rem);align-items:start}.pdp h1{margin:.3em 0}
.pdp-price{font-size:2rem;font-weight:600}.breadcrumbs{font-size:1.4rem}
.pdp-media{margin:0}.pdp-media img{width:100%;height:auto;display:block;background:#ece4d8}
.gallery-controls{display:flex;gap:.8rem;margin-top:1rem}.gallery-controls button,.pdp select{min-height:44px;padding:.6rem 1.2rem;font:inherit}
.gallery-controls button[aria-pressed=true]{background:#273a32;color:#fff}.pdp .buybox{max-width:48rem}
.pdp .buy{border:0;font:inherit;cursor:pointer}.pdp .buy:disabled{opacity:.55;cursor:default}
.sf-product-details__layout.page-width{max-width:116rem;margin:auto;padding-inline:2rem}
@media(min-width:750px){.pdp:has(.pdp-media){grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
@media(max-width:450px){.broken-buy{margin-left:31rem;white-space:nowrap}}
"""
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        (FIXTURE_DIR / "fixture.css").write_text(css, encoding="utf-8")
        # This file is generated by ImageGen for the synthetic ceramic fixture only.
        logo = ROOT / "output/evidence/imagegen-ceramics-logo.jpg"
        if logo.exists():
            shutil.copy(logo, FIXTURE_DIR / logo.name)
        for asset in ("bol-reference.png", "bol-background.png"):
            image = ROOT / "output/audit-evidence" / asset
            if image.exists():
                shutil.copyfile(image, FIXTURE_DIR / asset)
        for country in STORES:
            store = make_shop(private, country)
            install_facts(store, country)
            site(store, country, FIXTURE_DIR)
            if args.dawn:
                print(json.dumps(design.build(store, args.dawn, blueprint(store, country)), ensure_ascii=False))
    else:
        report = json.loads(args.browser_evidence.read_text(encoding="utf-8")) if args.browser_evidence else None
        for country in STORES:
            print(dump(rehearsal(make_shop(private, country), country, report if country == "FR" else None)))


if __name__ == "__main__":
    main()
