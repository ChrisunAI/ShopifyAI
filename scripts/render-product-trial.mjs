// Renders the generated Shopify Liquid support and detail sections with local test objects.
// Shopify's hosted product form and CDN are exercised separately on the authorized Shopify trial.
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const storeRoot = process.argv[2] || 'output/audit-trial';
const moduleFile = process.env.FACTORY_LIQUIDJS;
const { Liquid } = await import(moduleFile ? pathToFileURL(moduleFile).href : 'liquidjs');
const temp = path.resolve('output/audit-render');

function adaptShopifyTags(source) {
  return source.replace(/{%-?\s*(schema|doc)\s*-?%}[\s\S]*?{%-?\s*end\1\s*-?%}/g, '')
    .replace(/{%-?\s*style\s*-?%}/g, '<style>')
    .replace(/{%-?\s*endstyle\s*-?%}/g, '</style>');
}

const options = {
  FR: { material: 'Céramique émaillée ivoire avec un liseré orange.', care: 'Nettoyer à la main et laisser sécher à l’air libre.' },
  US: { material: 'Woven nylon with a full-length zipper.', dimensions: '20 × 12 × 5 cm' },
};

for (const country of ['FR', 'US']) {
  const market = country.toLowerCase();
  const shopDir = path.join(storeRoot, `test-factory-${market}.myshopify.com`);
  const patch = path.join(shopDir, 'dawn-patch');
  const sections = JSON.parse(await readFile(path.join(patch, 'templates/product.json'), 'utf8'));
  const pages = JSON.parse(await readFile(path.join(shopDir, `pages/${country}.json`), 'utf8')).pages;
  const main = Object.values(sections.sections).find(section => section.type === 'main-product');
  assert(main.block_order.indexOf('sf_support') > 0);
  assert.equal(main.blocks[main.block_order[main.block_order.indexOf('sf_support') - 1]].type, 'buy_buttons');
  assert(main.block_order.some(key => main.blocks[key].type === 'variant_picker'));
  const dir = path.join(temp, market);
  await mkdir(dir, { recursive: true });
  const snippet = await readFile(path.join(patch, 'snippets/sf-product-support.liquid'), 'utf8');
  await writeFile(path.join(dir, 'sf-product-support.liquid'), adaptShopifyTags(snippet));
  const engine = new Liquid({ root: dir, extname: '.liquid' });
  engine.registerFilter('metafield_tag', (field) => field.value);
  engine.registerFilter('inline_asset_content', () => '⌄');
  const sourceObject = (key) => ({ title: pages[key].title, body: pages[key].body_html, url: key + '.html' });
  const ctx = { shop: { shipping_policy: sourceObject('shipping'), refund_policy: sourceObject('returns') },
    pages: { contact: { ...sourceObject('contact'), published_at: '2026-01-01T00:00:00Z' } },
    product: { metafields: { factory_details: Object.fromEntries(Object.entries(options[country])
      .map(([key, value]) => [key, { value, type: 'single_line_text_field' }])) } } };
  const support = await engine.parseAndRender(main.blocks.sf_support.settings.custom_liquid, ctx, { globals: ctx });
  assert.equal((support.match(/<li>/g) || []).length, 3);
  assert.equal((await engine.parseAndRender(main.blocks.sf_support.settings.custom_liquid,
    { shop: {}, pages: {} })).trim(), '');
  const section = sections.sections.sf_product_details;
  const detailTemplate = adaptShopifyTags(await readFile(path.join(patch, 'sections/sf-product-details.liquid'), 'utf8'));
  const detail = await engine.parseAndRender(detailTemplate, {
    ...ctx, section: { settings: section.settings, blocks: section.block_order.map(key => section.blocks[key]) },
  });
  assert.equal((detail.match(/<details class="sf-product-details__row"/g) || []).length, 2);
  assert(!detail.includes(country === 'FR' ? '<span>Dimensions</span>' : '<span>Care</span>'));
  for (const name of ['product.html', 'product-before.html']) {
    const pagePath = path.join('output/demo-site', market, name);
    const original = await readFile(pagePath, 'utf8');
    assert(original.includes('<!-- sf-support -->') && original.includes('<!-- sf-detail -->'), 'Run demo.py prepare first');
    await writeFile(pagePath, original.replace('<!-- sf-support -->', support).replace('<!-- sf-detail -->', detail));
  }
  console.log(`${country}: Dawn variant picker & purchase block kept, 3 support links and 2 data-backed detail rows.`);
}
