import unittest
from unittest.mock import Mock

from shared import actions


class TestProductTestListing(unittest.TestCase):
    def test_protected_theme_activation_preserves_storefront_password(self):
        previous = {"active_theme_id": "123", "target_role": "unpublished",
                    "password_protected": True, "theme_snapshot": "a" * 64}
        activated = dict(previous, active_theme_id="456", target_role="live")
        actions.check_protected_theme_activation("456", previous, activated)
        with self.assertRaises(ValueError):
            actions.check_protected_theme_activation("456", previous, dict(activated, password_protected=False))
        with self.assertRaises(ValueError):
            actions.check_protected_theme_activation("456", previous, dict(activated, theme_snapshot="b" * 64))

    def test_variant_inventory_uses_product_and_variant_identity(self):
        record = {"product_id": "123", "sku": "WHITE", "available": 0}
        before = {"location": "Shop location", "variants": {"456": record}}
        desired = {"location": "Shop location", "variants": {"456": dict(record, available=100)}}
        actions.check_product_inventory(before, desired)
        desired["variants"]["456"]["product_id"] = "789"
        with self.assertRaises(ValueError):
            actions.check_product_inventory(before, desired)

    def test_product_fit_details_only_appends_plain_text_paragraph(self):
        before = {"description_html": "<p>Existing description.</p>"}
        after = {"description_html": "<p>Existing description.</p><p>Cut to fit.</p>"}
        actions.check_product_fit_details("123", before, after)
        after["description_html"] = "<p>Existing description.</p><script>invalid</script>"
        with self.assertRaises(ValueError):
            actions.check_product_fit_details("123", before, after)

    def test_only_zero_stock_drafts_can_enter_test_listing(self):
        store = Mock()
        before = {"status": "draft", "channels": [], "variants": [
            {"sku": "OLD", "price": "0.00", "quantity": 0, "tracks": True, "oversell": False}
        ]}
        desired = {"status": "active", "channels": ["Online Store"], "variants": [
            {"sku": "NEW", "price": "14.99", "quantity": 0, "tracks": True, "oversell": False,
             "options": ["Black"], "image": "https://cdn.shopify.com/s/files/image.jpg"}
        ]}
        actions.check_product_test_listing(store, "123", before, desired)
        with self.assertRaises(ValueError):
            actions.check_product_test_listing(store, "123", dict(before, status="active"), desired)
        desired["variants"][0]["quantity"] = 1
        with self.assertRaises(ValueError):
            actions.check_product_test_listing(store, "123", before, desired)
