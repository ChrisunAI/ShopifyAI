import tempfile
import unittest
from pathlib import Path

from shared import actions, state
from shared.storage import Store, now


class ProductDraftImportTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name), 'test-catalog.myshopify.com')
        state.initialize(self.store, 'catalog.example', 'demo')
        self.store.text('evidence/catalog.md', 'No matching products in Shopify.')
        self.product = dict(title='Travel Shade', sku='DV-01', price='24.99',
                            status='draft', published=False, inventory_quantity=0)

    def prepare(self, products, before=None):
        return actions.prepare(self.store, 'product_draft_import', 'new catalog items',
                               {'products': before or {}}, {'products': products},
                               'Products / Import', 'evidence/catalog.md')

    def test_import_can_prepare_and_verify_a_new_draft(self):
        products = {'travel-shade': self.product}
        action = self.prepare(products)
        record = actions.verify(self.store, action['id'], {'products': products},
                                'evidence/catalog.md', now())
        self.assertEqual(record['status'], 'verified')

    def test_import_rejects_items_that_can_be_sold(self):
        for field, value in [('status', 'active'), ('published', True), ('inventory_quantity', 1)]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, '仅可创建'):
                self.prepare({'travel-shade': dict(self.product, **{field: value})})

    def test_import_rejects_an_existing_handle(self):
        with self.assertRaisesRegex(ValueError, '已存在'):
            self.prepare({'travel-shade': self.product}, before={'travel-shade': self.product})
    def change_availability(self, **changes):
        original = dict(sku='DV-01', inventory_quantity=0, tracks_inventory=True,
                        continue_selling=False, status='draft', channels=[])
        proposed = dict(original, status='active', channels=['Online Store'])
        proposed.update(changes)
        return actions.prepare(self.store, 'product_availability', 'preview products',
                               {'products': {'123': original}}, {'products': {'123': proposed}},
                               'Products / Bulk edit', 'evidence/catalog.md')

    def test_prepare_zero_stock_online_store_availability(self):
        self.assertEqual(self.change_availability()['status'], 'prepared')

    def test_prepare_rejects_other_channels_or_purchasable_stock(self):
        for change in [{'channels': ['Shop']}, {'inventory_quantity': 1},
                       {'continue_selling': True}, {'tracks_inventory': False}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.change_availability(**change)
