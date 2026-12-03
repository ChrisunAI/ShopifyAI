import copy
import tempfile
import unittest
from pathlib import Path

from scripts import check_dawn
from shared import design, facts, state
from shared.storage import Store, dump


class ProductDesignTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.store = Store(root / 'stores-private', 'test-product.myshopify.com')
        state.initialize(self.store, 'products.example', 'demo')
        self.base = root / 'dawn'
        for folder in ('config', 'sections', 'templates'):
            (self.base / folder).mkdir(parents=True, exist_ok=True)
        (self.base / 'config/settings_schema.json').write_text(
            dump([{'name': 'theme_info', 'theme_name': 'Dawn', 'theme_version': '15.4.1'}]), encoding='utf-8'
        )
        (self.base / 'sections/main-product.liquid').touch()
        self.blocks = {
            'price': {'type': 'price'},
            'variants': {'type': 'variant_picker', 'settings': {'picker_type': 'dropdown'}},
            'buy': {'type': 'buy_buttons', 'settings': {'show_dynamic_checkout': False}},
            'reviews': {'type': 'rating'},
            'app': {'type': 'shopify://apps/review-app/blocks/reviews/1234'},
            'collapsible-row-0': {'type': 'collapsible_tab', 'settings': {
                'heading': 'Materials', 'icon': 'leather', 'content': '', 'page': '',
            }},
            'custom': {'type': 'collapsible_tab', 'settings': {'heading': 'Product sizing', 'content': '', 'page': ''}},
        }
        boilerplate_copy = ('<p>Pair text with an image to focus on your chosen product, collection, or blog post. '
                            'Add details on availability, style, or even provide a review.</p>')
        self.product = {
            'sections': {
                'main': {'type': 'main-product', 'settings': {'hide_variants': False},
                         'blocks': self.blocks, 'block_order': list(self.blocks)},
                'image-with-text': {'type': 'image-with-text',
                                    'settings': {'image': 'shopify://shop_images/workshop.jpg'}, 'blocks': {
                                        'body': {'type': 'text', 'settings': {'text': boilerplate_copy}},
                                    }},
                'multicolumn': {'type': 'multicolumn', 'blocks': {
                    'edited': {'type': 'column', 'settings': {'text': boilerplate_copy, 'title': 'Workshop story'}},
                }},
            },
            'order': ['main', 'image-with-text', 'multicolumn'],
        }
        self.write_template('product', self.product)
        self.blueprint = {
            'shop_domain': self.store.shop,
            'facts_version': 0,
            'mode': 'original',
            'home': [{'role': 'hero', 'layout': 'stack', 'heading': 'Products', 'background': '#ffffff',
                      'foreground': '#191919'},
                     {'role': 'collection', 'heading': 'Collection', 'collection': 'examples'}],
            'product_gallery': 'thumbnail',
        }

    def write_template(self, name, template):
        (self.base / 'templates' / f'{name}.json').write_text(dump(template), encoding='utf-8')

    def build(self):
        return design.build(self.store, self.base, self.blueprint)

    def read_template(self, name='product'):
        return self.store.read(f'dawn-patch/templates/{name}.json')

    def test_keeps_custom_sections_even_when_they_still_contain_dawn_copy(self):
        self.build()
        result = self.read_template()
        for key in ('image-with-text', 'multicolumn'):
            self.assertEqual(self.product['sections'][key], result['sections'][key])
        original_blocks = result['sections']['main']['blocks']
        self.assertIn('custom', original_blocks)
        self.assertNotIn('collapsible-row-0', original_blocks)

    def test_support_uses_native_block_next_to_buy_buttons_without_touching_other_blocks(self):
        manifest = self.build()
        section = self.read_template()['sections']['main']
        original_blocks = section['blocks']
        for block in ('price', 'variants', 'buy', 'reviews', 'app'):
            self.assertEqual(self.blocks[block], original_blocks[block])
        self.assertFalse(section['settings']['hide_variants'])
        self.assertEqual(section['settings']['gallery_layout'], 'thumbnail')
        self.assertEqual(section['block_order'][:5], ['price', 'variants', 'buy', 'sf_support', 'reviews'])
        self.assertEqual(original_blocks.get('sf_support'), {
            'type': 'custom_liquid',
            'settings': {'custom_liquid': "{% render 'sf-product-support' %}"},
        })
        self.assertIn('snippets/sf-product-support.liquid', manifest['files'])

    def test_product_specific_details_and_alternate_templates(self):
        alternate = copy.deepcopy(self.product)
        alternate['sections']['main']['blocks']['buy']['settings']['show_dynamic_checkout'] = True
        alternate['sections']['main']['settings']['gallery_layout'] = 'columns'
        self.write_template('product.ceramique', alternate)
        self.blueprint['product_templates'] = {
            'ceramique': {'product_details': {'heading': 'Détails du produit', 'rows': [
                {'key': 'materiau', 'label': 'Matière'}, {'key': 'entretien', 'label': 'Conseils d’entretien'},
            ]}},
            'trail': {'product_gallery': 'stacked', 'product_details': {'heading': 'Product details', 'rows': [
                {'key': 'dimensions', 'label': 'Dimensions'},
            ]}},
        }
        manifest = self.build()
        self.assertNotIn('sf_product_details', self.read_template()['sections'])
        pottery = self.read_template('product.ceramique')
        self.assertEqual(pottery['order'][1], 'sf_product_details')
        section = pottery['sections']['sf_product_details']
        self.assertEqual(section['type'], 'sf-product-details')
        self.assertEqual(section['settings']['heading'], 'Détails du produit')
        self.assertEqual([section['blocks'][key]['settings'] for key in section['block_order']],
                         self.blueprint['product_templates']['ceramique']['product_details']['rows'])
        self.assertTrue(pottery['sections']['main']['blocks']['buy']['settings']['show_dynamic_checkout'])
        self.assertEqual(pottery['sections']['main']['settings']['gallery_layout'], 'columns')
        trail = self.read_template('product.trail')
        self.assertFalse(trail['sections']['main']['blocks']['buy']['settings']['show_dynamic_checkout'])
        self.assertEqual(trail['sections']['main']['settings']['gallery_layout'], 'stacked')
        self.assertIn('templates/product.trail.json', manifest['files'])
        self.assertIn('sections/sf-product-details.liquid', manifest['files'])

    def test_requires_valid_handles_and_rejects_duplicate_or_non_public_details(self):
        self.blueprint['product_templates'] = {'../inventory': {}}
        with self.assertRaisesRegex(ValueError, '模板'):
            self.build()
        del self.blueprint['product_templates']
        for rows in (
            [{'key': 'private.unit_cost', 'label': 'Internal price'}],
            [{'key': 'size', 'label': 'Size'}, {'key': 'size', 'label': 'Still size'}],
            [{'key': 'care', 'label': 'Care', 'value': 'Unverified product advice'}],
        ):
            self.blueprint['product_details'] = {'heading': 'Product details', 'rows': rows}
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, '详情'):
                self.build()

    def test_contact_requires_a_handle_and_confirmed_support_contact(self):
        self.blueprint['product_contact_page'] = 'contact-us'
        with self.assertRaisesRegex(ValueError, '客服'):
            self.build()
        self.store.text('evidence/support.txt', 'Fictional confirmation')
        self.blueprint['facts_version'] = facts.update(self.store, {
            'company.support_email': facts.make_record(
                'support@products.example', 'merchant', 'confirmed', 'evidence/support.txt', actor='Fixture'
            ),
        }, 0)['version']
        self.build()
        self.assertEqual(self.read_template()['sections']['main']['blocks']['sf_support']['settings']['custom_liquid'],
                         "{% render 'sf-product-support', contact_handle: 'contact-us' %}")
        self.blueprint['product_contact_page'] = "contact' %}{{ shop.name }}"
        with self.assertRaisesRegex(ValueError, '客服'):
            self.build()

    def test_store_wide_live_story_requires_confirmed_scope_evidence(self):
        run = self.store.read('run-state.json')
        self.store.write('run-state.json', dict(run, mode='live'))
        self.blueprint['product_story'] = {'layout': 'stack', 'heading': 'Care', 'body': 'Hand wash',
                                           'background': '#ffffff', 'foreground': '#191919'}
        with self.assertRaisesRegex(ValueError, '证据'):
            self.build()
        self.store.text('evidence/care.txt', 'The fictional merchant confirmed all products use the same care procedure.')
        self.blueprint['product_story']['scope_evidence'] = 'evidence/care.txt'
        self.build()
        self.assertIn('sf_product', self.read_template()['sections'])

    def test_package_overlays_current_manifest_and_skips_obsolete_alternates(self):
        self.blueprint['product_templates'] = {'old': {}}
        self.build()
        del self.blueprint['product_templates']
        current = self.build()
        draft = self.base.parent / 'draft'
        self.assertEqual(check_dawn.overlay_patch(self.store, draft, '15.4.1'), set(current['files']))
        self.assertTrue(check_dawn.product_support_is_referenced(draft, current['files']))
        self.assertTrue((draft / 'templates/product.json').is_file())
        self.assertFalse((draft / 'templates/product.old.json').exists())
        with self.assertRaisesRegex(ValueError, '版本'):
            check_dawn.overlay_patch(self.store, draft, '15.5.0')

    def test_policy_css_is_injected_once_into_native_dawn_layout(self):
        layout = self.base / "layout/theme.liquid"
        layout.parent.mkdir()
        original = "<html><head>{{ content_for_header }}</head><body>{{ content_for_layout }}</body></html>"
        layout.write_text(original, encoding="utf-8")
        first = design.build(self.store, self.base, self.blueprint)
        self.assertIn("assets/sf-policy.css", first["files"])
        patched = self.store.file("dawn-patch/layout/theme.liquid").read_text(encoding="utf-8")
        self.assertIn("{{ content_for_header }}", patched)
        self.assertIn("{{ content_for_layout }}", patched)
        self.assertEqual(patched.count("sf-policy.css"), 1)
        layout.write_text(patched, encoding="utf-8")
        design.build(self.store, self.base, self.blueprint)
        self.assertEqual(self.store.file("dawn-patch/layout/theme.liquid").read_text(encoding="utf-8"), patched)
