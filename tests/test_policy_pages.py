import tempfile
import unittest

from scripts.demo import install_facts, local_page_inputs, make_shop
from shared import facts, pages
from shared.storage import now


def section(heading, *paragraphs):
    return dict(heading=heading, paragraphs=list(paragraphs))


def policy_input(store):
    definitions = {
        "about": {
            "merchant": section("Our store", "{{brand.display_name}} is operated by {{company.legal_name}}."),
            "assortment": section("What we sell", "We sell organizers for trail equipment."),
        },
        "contact": {
            "support": section("Customer service", "Email {{company.support_email}} or call {{company.phone}}.",
                               "Our public contact address is {{company.public_contact_address}}."),
        },
        "shipping": {
            "route": section("Where we ship from", "Orders leave {{market.shipping.origin_country}} via {{market.shipping.carriers}}."),
            "timing": section("Delivery estimates", "Preparation takes {{market.shipping.handling_days}} business days.",
                              "Transit takes {{market.shipping.transit_days}} business days.",
                              "We ship {{market.shipping.business_days}}, with cutoff at {{market.shipping.cutoff}}."),
            "charges": section("Shipping costs", "Shipping costs {{market.shipping.fee}}.",
                               "Taxes and duties: {{market.shipping.duties}}."),
        },
        "returns": {
            "eligibility": section("Eligibility", "Request a return within {{market.returns.window_days}} days of {{market.returns.starts_from}}.",
                                   "We accept goods in {{market.returns.conditions}}; {{market.returns.exclusions}}."),
            "request": section("Request a return", "To {{market.returns.method}}, email {{company.support_email}} with your order number.",
                               "Return shipping is paid by the {{market.returns.shipping_payer}}."),
            "refund": section("How we refund", "Refund processing takes {{market.returns.refund_timeline}}.",
                              "We issue refunds to {{market.returns.refund_method}}."),
        },
        "privacy": {
            "controller": section("Who handles your data", "{{company.legal_name}} manages this store. Contact {{company.support_email}}."),
            "collection": section("What we collect", "We collect the name and delivery address you provide at checkout."),
            "purposes": section("Why we use it", "We use order details to fulfill purchases and answer customer requests."),
            "sharing": section("Who receives it", "We share delivery details with our shipping carriers."),
            "cookies": section("Cookies and preferences", "Cart cookies preserve your selections until checkout."),
            "retention": section("Retention", "We retain accounting records for the applicable retention period."),
            "rights": section("Your choices", "Contact customer service to request access to your order details."),
        },
        "terms": {
            "seller": section("Seller", "The seller is {{company.legal_name}}, reachable at {{company.support_email}}."),
            "orders": section("Order confirmation", "We confirm submitted orders by email after checkout."),
            "prices": section("Prices and charges", "Review the order total and currency before submitting payment."),
            "delivery": section("Delivery", "Check the shipping policy for preparation and transit times."),
            "returns": section("Returns", "Use the returns policy to check eligibility and request a return."),
            "rights": section("Consumer rights", "These purchase terms preserve any mandatory consumer rights."),
        },
        "payment": {
            "methods": section("Accepted methods", "This store accepts {{market.payment_methods}}."),
            "checkout": section("Paying for your order", "Review your payment and order summary before placing your order."),
        },
        "faq": {
            "delivery": section("How long does shipping take?", "Orders take {{market.shipping.handling_days}} business days to prepare and {{market.shipping.transit_days}} to deliver."),
            "returns": section("Can I return an item?", "There are {{market.returns.window_days}} days from {{market.returns.starts_from}} to ask for a return using {{market.returns.method}}."),
            "payment": section("How do I pay?", "Available payment methods are {{market.payment_methods}}."),
            "support": section("How can I reach you?", "Write to {{company.support_email}} with your order number."),
        },
    }
    applicability = dict(status="not_applicable", source_url="https://authority.example/consumer-rights",
                         checked_at=now(), rationale="Scenario has no separate-page obligation in this demo.")
    return dict(shop_domain=store.shop, facts_version=store.read("store-facts.json")["version"],
                country="US", language="en", market_path="/en-us",
                market_applicability={key: dict(applicability) for key in ("legal", "withdrawal")},
                pages={name: dict(title=name.capitalize(), handle=name, sections=sections)
                       for name, sections in definitions.items()})


def review_entry(target=None):
    row = dict(status="covered" if target else "not_applicable", checked_at=now(),
               source_url="https://authority.example/fixture", evidence="evidence/merchant-fixture.txt",
               rationale="Fixture records a scoped decision about this merchant and contract.")
    if target:
        row["section"] = target
    return row


def us_review():
    return {key: review_entry(target) for key, target in {
        "return_route": "returns.request", "defective_goods": "terms.rights", "privacy_choices": "privacy.rights",
        "shipment_delay": "shipping.timing", "state_disclosures": None,
    }.items()}


def install_live_policies(store, country="FR"):
    draft = local_page_inputs(store, country)
    proof = "evidence/merchant-fixture.txt"
    draft["market_path_evidence"] = proof
    for entry in draft["market_applicability"].values():
        entry["evidence"] = proof
    for key in ("privacy", "terms", "legal", "withdrawal"):
        if key in draft["pages"]:
            draft["pages"][key]["evidence"] = proof
    if country == "US":
        draft["market_review"] = us_review()
    else:
        draft["market_review"] = {key: review_entry(target) for key, target in {
            "return_route": "returns.request", "defective_goods": "terms.rights", "privacy_choices": "privacy.rights",
            "consumer_mediation": "terms.rights", "conformity_guarantee": "terms.rights",
            "import_charges": "shipping.charges",
        }.items()}
    return pages.render(store, draft, country)


class PolicyPagesTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.store = make_shop(directory, "US")
        install_facts(self.store, "US")
        self.draft = policy_input(self.store)

    def test_renders_semantic_sections_and_locale_aware_policy_links(self):
        self.draft["display_labels"] = {"market.shipping.origin_country": {"text": "United States"}}
        self.draft["pages"]["about"]["sections"]["assortment"]["paragraphs"] = [
            "We pack <trail> & range gear.",
        ]
        result = pages.render(self.store, self.draft, "US")
        self.assertIn("<h2>Delivery estimates</h2>", result["shipping"]["body_html"])
        self.assertIn("Orders leave United States via FedEx, USPS.", result["shipping"]["body_html"])
        self.assertIn("1–2 business days", result["shipping"]["body_html"])
        self.assertIn("<h2>How long does shipping take?</h2>", result["faq"]["body_html"])
        self.assertIn('href="/en-us/policies/shipping-policy"', result["faq"]["body_html"])
        self.assertIn('href="/en-us/pages/contact"', result["returns"]["body_html"])
        self.assertIn("We pack &lt;trail&gt; &amp; range gear.", result["about"]["body_html"])
        self.assertEqual(self.store.read("pages/US.json")["pages"], result)

    def test_blocks_privacy_or_terms_with_missing_topics(self):
        for page, section_id in (("privacy", "retention"), ("terms", "rights")):
            with self.subTest(page=page):
                draft = policy_input(self.store)
                del draft["pages"][page]["sections"][section_id]
                with self.assertRaisesRegex(ValueError, f"{page}.*{section_id}"):
                    pages.render(self.store, draft, "US")
        self.assertFalse(self.store.file("pages/US.json").exists())

    def test_blocks_generic_privacy_topic_placeholders(self):
        self.draft["pages"]["privacy"]["sections"]["sharing"]["paragraphs"] = ["TBD"]
        with self.assertRaisesRegex(ValueError, "privacy.*sharing"):
            pages.render(self.store, self.draft, "US")

    def test_rejects_business_fact_override_or_wrong_country_label(self):
        for field, text in (("market.returns.shipping_payer", "merchant"),
                            ("market.shipping.origin_country", "China")):
            with self.subTest(field=field):
                self.draft["display_labels"] = {field: dict(text=text, evidence="evidence/merchant-fixture.txt")}
                with self.assertRaisesRegex(ValueError, "译文"):
                    pages.render(self.store, self.draft, "US")

    def test_blocks_empty_confirmed_payment_methods(self):
        version = self.draft["facts_version"]
        record = facts.make_record([], "merchant", "confirmed", "evidence/merchant-fixture.txt", actor="测试")
        self.draft["facts_version"] = facts.update(self.store, {"market.US.payment_methods": record}, version)["version"]
        with self.assertRaisesRegex(ValueError, "market.payment_methods"):
            pages.render(self.store, self.draft, "US")

    def test_rejects_unsafe_or_colliding_page_handles(self):
        for handle in ("../terms", "contact", "CONTACT", "faq?redirect=external"):
            with self.subTest(handle=handle):
                self.draft["pages"]["about"]["handle"] = handle
                with self.assertRaisesRegex(ValueError, "handle"):
                    pages.render(self.store, self.draft, "US")

    def test_rejects_link_to_missing_page_or_an_external_url(self):
        for target in ("withdrawal", "https://url.example"):
            with self.subTest(target=target):
                self.draft["pages"]["returns"]["related_pages"] = [target]
                with self.assertRaisesRegex(ValueError, "链接"):
                    pages.render(self.store, self.draft, "US")

    def test_rejects_country_or_language_mismatch_and_unsafe_market_path(self):
        for name, invalid in (("country", "CA"), ("language", "fr"), ("market_path", "//somewhere.example"),
                              ("market_path", "/fr-ca")):
            with self.subTest(field=name):
                draft = dict(self.draft, **{name: invalid})
                with self.assertRaisesRegex(ValueError, "市场|语言|路径"):
                    pages.render(self.store, draft, "US")

    def test_blocks_unresolved_or_absent_required_page(self):
        for status in ("unknown", "required"):
            with self.subTest(status=status):
                self.draft["market_applicability"]["withdrawal"]["status"] = status
                with self.assertRaisesRegex(ValueError, "withdrawal"):
                    pages.render(self.store, self.draft, "US")

    def test_links_returns_policy_to_required_withdrawal_page(self):
        self.draft["market_applicability"]["withdrawal"]["status"] = "required"
        self.draft["pages"]["withdrawal"] = dict(title="Withdrawal", handle="withdrawal", sections={
            "scope": section("Scope", "This process applies to the orders identified in our consumer disclosure."),
            "deadline": section("Deadline", "Review the deadline in the notice that accompanied your order."),
            "procedure": section("How to notify us", "Send your decision to {{company.support_email}}."),
            "effects": section("What happens after notice", "We will explain how to return the items and receive your refund."),
        })
        result = pages.render(self.store, self.draft, "US")
        self.assertIn('href="/en-us/pages/withdrawal"', result["returns"]["body_html"])
        self.assertIn("withdrawal", self.store.read("pages/US.json")["required_pages"])

    def test_live_streamlined_pages_and_navigation_plan(self):
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        self.store.text("evidence/market-route.txt", "Recorded market path and language for this test.")
        self.draft["market_path_evidence"] = "evidence/market-route.txt"
        for item in self.draft["market_applicability"].values():
            item["evidence"] = "evidence/merchant-fixture.txt"
        self.draft["market_review"] = us_review()
        result = pages.render(self.store, self.draft, "US")
        self.assertNotIn("evidence/merchant-fixture.txt", result["privacy"]["body_html"])
        saved = self.store.read("pages/US.json")
        nav = saved["navigation_plan"]
        self.assertIn("about", {p["key"] for p in nav["online_store_pages"]})
        self.assertIn("contact", {p["key"] for p in nav["online_store_pages"]})
        self.assertIn("payment", {p["key"] for p in nav["online_store_pages"]})
        self.assertIn("faq", {p["key"] for p in nav["online_store_pages"]})
        self.assertTrue(nav["header_menu"])
        self.assertTrue(nav["footer_menus"]["customer_care"])
        self.assertTrue(nav["footer_menus"]["company_and_legal"])

    def test_fact_references_are_section_specific_and_cannot_expose_private_paths(self):
        timing = self.draft["pages"]["shipping"]["sections"]["timing"]["paragraphs"]
        timing[0] = timing[0].replace("{{market.shipping.handling_days}}", "45")
        self.draft["pages"]["shipping"]["sections"]["route"]["paragraphs"].append("{{market.shipping.handling_days}}")
        with self.assertRaisesRegex(ValueError, "shipping.*timing.*handling_days"):
            pages.render(self.store, self.draft, "US")
        draft = policy_input(self.store)
        draft["pages"]["contact"]["sections"]["support"]["paragraphs"].append("{{market.returns.address_ref}}")
        with self.assertRaisesRegex(ValueError, "不可公开"):
            pages.render(self.store, draft, "US")

    def test_optional_privacy_link_uses_the_shopify_consumer_policy(self):
        self.draft["pages"]["privacy"]["shopify_privacy_link"] = "Shopify’s privacy policy for consumers"
        output = pages.render(self.store, self.draft, "US")
        self.assertIn('<a href="https://www.shopify.com/legal/privacy/consumers">Shopify’s privacy policy for consumers</a>',
                      output["privacy"]["body_html"])

    def test_market_research_varies_by_destination_and_route(self):
        for country, local in {
            "FR": {"consumer_mediation": "terms.rights", "conformity_guarantee": "returns.eligibility"},
            "DE": {"provider_identification": "contact.support", "withdrawal_notice": "terms.returns"},
            "PL": {"complaint_procedure": "returns.request", "withdrawal_notice": "terms.returns"},
            "CA": {},
        }.items():
            with self.subTest(country=country):
                review = {key: us_review()[key] for key in pages.COMMON_TOPICS}
                review.update({key: review_entry(value) for key, value in local.items()})
                values = {"market.shipping.origin_country": "Chiny"}
                def validate():
                    return pages.validate_market_review(self.store, {"market_review": review}, self.draft["pages"],
                                                        country, values, False)
                with self.assertRaisesRegex(ValueError, "import_charges"):
                    validate()
                review["import_charges"] = review_entry("returns.request")
                with self.assertRaisesRegex(ValueError, "import_charges"):
                    validate()
                review["import_charges"] = review_entry("shipping.charges")
                self.assertEqual(validate(), review)
                if local:
                    topic = next(iter(local))
                    del review[topic]
                    with self.assertRaisesRegex(ValueError, topic):
                        validate()

    def test_return_route_uses_separate_confirmed_return_destination(self):
        self.draft["market_review"] = us_review()
        field = "market.US.returns.destination_country"
        record = facts.make_record("PL", "merchant", "confirmed", "evidence/merchant-fixture.txt", actor="测试")
        self.draft["facts_version"] = facts.update(self.store, {field: record}, self.draft["facts_version"])["version"]
        with self.assertRaisesRegex(ValueError, "destination_country"):
            pages.render(self.store, self.draft, "US")
        self.draft["pages"]["returns"]["sections"]["request"]["paragraphs"].append(
            "Send approved returns to {{market.returns.destination_country}} using the address supplied.")
        self.draft["display_labels"] = {"market.returns.destination_country": {"text": "Poland"}}
        output = pages.render(self.store, self.draft, "US")
        self.assertIn("returns to Poland", output["returns"]["body_html"])
        self.assertEqual(self.store.read("pages/US.json")["market_review"], self.draft["market_review"])

    def test_release_recompiles_all_market_policies_and_verifies_evidence(self):
        data = self.store.read("store-facts.json")
        with self.assertRaisesRegex(ValueError, "pages/US"):
            pages.require_market_policies(self.store, data)
        pages.render(self.store, self.draft, "US")
        with self.assertRaisesRegex(ValueError, "真实市场"):
            pages.require_market_policies(self.store, data)
        self.store.write("run-state.json", dict(self.store.read("run-state.json"), mode="live"))
        install_live_policies(self.store, "US")
        hashes = pages.require_market_policies(self.store, data)
        self.assertEqual(len(hashes["US"]), 64)
        with self.assertRaisesRegex(ValueError, "过期"):
            pages.require_market_policies(self.store, dict(data, version=data["version"] + 1))
        saved = self.store.read("pages/US.json")
        self.store.write("pages/US.json", dict(saved, required_pages=[]))
        with self.assertRaisesRegex(ValueError, "必备页面"):
            pages.require_market_policies(self.store, data)
        self.store.write("pages/US.json", saved)
        data["fields"]["market.PL.language"] = dict(data["fields"]["market.US.language"], value="pl")
        with self.assertRaisesRegex(ValueError, "pages/PL"):
            pages.require_market_policies(self.store, data)
        del data["fields"]["market.PL.language"]
        self.store.text("evidence/merchant-fixture.txt", "Replacement source material")
        with self.assertRaisesRegex(ValueError, "证据"):
            pages.require_market_policies(self.store, data)

    def test_blog_uses_the_actual_article_path(self):
        self.draft["pages"]["blog"] = dict(title="Trail tips", handle="organize-a-pack", blog_handle="guides",
                                           sections={"story": section("Pack layout", "Group your repair kit for easy access.")})
        self.draft["pages"]["about"]["related_pages"] = ["blog"]
        output = pages.render(self.store, self.draft, "US")
        self.assertIn('href="/en-us/blogs/guides/organize-a-pack"', output["about"]["body_html"])


if __name__ == "__main__":
    unittest.main()
