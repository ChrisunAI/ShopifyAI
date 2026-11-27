import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium, captureReference } from './browser.mjs';

const fixture = path.resolve(process.env.FACTORY_FIXTURE_DIR || 'output/demo-site');
const evidence = path.resolve(process.env.FACTORY_EVIDENCE_DIR || 'output/evidence');
const origin = 'http://store-factory-fixture.test';
const browser = await chromium();
const reports = {};
let useBeforeFixture = false;
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.jpg': 'image/jpeg', '.png': 'image/png' };
await mkdir(evidence, { recursive: true });

async function routeFixture(route) {
  const url = new URL(route.request().url());
  const name = useBeforeFixture && ['/fr/product.html', '/fr/shipping.html'].includes(url.pathname)
    ? url.pathname.replace('.html', '-before.html') : url.pathname;
  const file = path.resolve(fixture, '.' + name);
  if (url.origin !== origin || !file.startsWith(fixture + path.sep)) return route.abort();
  try {
    const body = await readFile(file);
    return route.fulfill({ status: 200, body, contentType: types[path.extname(file)] });
  } catch {
    return route.fulfill({ status: 404, body: 'Fixture not available' });
  }
}

async function open(page, filename) {
  const response = await page.goto(origin + '/' + filename);
  assert(response.ok(), filename);
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(evidence, name + '.png'), fullPage: true });
}
async function boxIsVisible(buy, width) {
  const box = await buy.boundingBox();
  return box.x >= 0 && (box.x + box.width) <= width && box.height >= 44;
}

try {
  const context = await browser.newContext();
  await context.route('**/*', routeFixture);
  const page = await context.newPage();
  const widths = [1440, 390];
  for (const market of ['fr', 'us']) {
    for (const width of widths) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 940 });
      await open(page, market + '/index.html');
      assert((await page.locator('h1').count()) === 1);
      if (width === 390) {
        const menu = page.getByLabel('Menu', { exact: true }).first();
        await menu.click();
        assert(await page.locator('.menu[open] nav a').first().isVisible());
        await menu.click();
      }
      await shot(page, `${market}-home-${width}`);
      await open(page, market + '/collection.html');
      const card = page.locator('[data-sf-region="collection"] a');
      const title = await card.innerText();
      await card.click();
      assert.equal(await page.locator('h1').innerText(), title);
      await open(page, market + '/search.html');
      for (const query of ['no-match-000', title]) {
        await page.getByRole('searchbox').fill(query);
        await page.getByRole('searchbox').press('Enter');
        if (query !== title) {
          assert(await page.locator('[data-empty]').isVisible());
        } else {
          await page.locator('[data-match]').click();
          assert.equal(await page.locator('h1').innerText(), title);
        }
      }
      reports[market + '_discovery_' + width] = { collection: title, search: title, empty_state: true };

      const buy = page.locator('.buy');
      assert(await boxIsVisible(buy, width));
      await page.locator('select').selectOption('sold-out');
      assert(await buy.isDisabled());
      await page.locator('select').selectOption('alternate');
      assert(await buy.isEnabled());
      if (process.env.FACTORY_REQUIRE_LIQUID === '1') {
        const support = page.locator('.sf-product-support a');
        assert.equal(await support.count(), 3);
        for (const name of ['shipping', 'returns', 'contact']) {
          const href = await page.locator(`.sf-product-support a[href="${name}.html"]`).getAttribute('href');
          assert.equal(href, name + '.html');
        }
        const detail = page.locator('.sf-product-details__row').first();
        assert(await detail.isVisible());
        await detail.locator('summary').click();
        assert(await detail.locator('.sf-product-details__copy').isVisible());
        if (market === 'fr') {
          const img = page.locator('[data-product-image]');
          await page.locator('[data-image]').nth(1).click();
          assert((await img.getAttribute('src')).endsWith('bol-background.png'));
          await img.evaluate(el => el.decode());
          assert((await img.evaluate(el => el.naturalWidth)) >= 500);
        }
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      }
      await shot(page, `${market}-product-${width}`);
      await buy.click();
      assert(page.url().includes('/cart.html'));
      assert.equal(await page.locator('[data-cart-variant]').innerText(), 'alternate');
      await page.getByRole('link', { name: 'Checkout' }).click();
      assert(page.url().endsWith('/checkout.html'));
      assert(await page.getByText('Visa · Mastercard').isVisible());
    }
  }
  for (const market of ['fr', 'us']) {
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 844 });
      for (const type of ['shipping', 'returns', 'privacy', 'terms', 'payment', 'faq', 'contact', 'about',
        ...(market === 'fr' ? ['legal', 'withdrawal'] : [])]) {
        await open(page, `${market}/${type}.html`);
        const pageContent = page.locator('article.policy');
        assert((await pageContent.locator('h2').count()) >= 1, `${market}/${type} without headings`);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
        for (const href of await pageContent.locator('a[href$=".html"]').evaluateAll(links => links.map(link => link.href))) {
          const linkPage = await context.newPage();
          assert((await linkPage.goto(href)).ok(), href);
          await linkPage.close();
        }
        if (['shipping', 'returns', 'privacy', 'terms', 'faq'].includes(type)) {
          await shot(page, `${market}-policy-${type}-${width}`);
        }
      }
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  for (const before of [true, false]) {
    const label = before ? 'before' : 'after';
    useBeforeFixture = before;
    await open(page, 'fr/product.html');
    reports['mobile_buy_' + label + '_pass'] = await boxIsVisible(page.locator('.buy'), 390);
    const box = await page.locator('.buy').boundingBox();
    reports['mobile_buy_' + label + '_raw'] = `390px 购买按钮：左边界 ${box.x}，右边界 ${box.x + box.width}`;
    await shot(page, 'fr-mobile-buy-' + label);
    await open(page, 'fr/shipping.html');
    reports['shipping_' + label] = await page.locator('article p').first().innerText();
    reports['claims_' + label + '_raw'] = await page.locator('footer strong').innerText();
    reports['claims_' + label + '_pass'] = reports['claims_' + label + '_raw'] === 'Atelier Rivage';
    await shot(page, 'fr-shipping-' + label);
  }
  assert.equal(reports.mobile_buy_before_pass, false);
  assert.equal(reports.mobile_buy_after_pass, true);
  assert.match(reports.shipping_before, /^Expédition depuis USA\./);
  assert.match(reports.shipping_after, /^Expédition depuis Chine\./);
  assert.equal(reports.claims_before_raw, 'Old Demo Merchant');
  assert.equal(reports.claims_after_raw, 'Atelier Rivage');
  await open(page, 'fr/login.html');
  assert(await page.getByRole('heading', { name: 'Sign in to the demo admin' }).isVisible());
  const refBrowser = { newContext: async (opts) => {
    const referenceContext = await browser.newContext(opts);
    await referenceContext.route('**/*', routeFixture);
    return referenceContext;
  } };
  const capture = await captureReference(refBrowser, origin + '/fr/index.html', path.join(evidence, 'reference'), { localFixture: true });
  assert.deepEqual(capture.regions.map((entry) => entry.role), ['hero', 'collection', 'story']);
  const safeCapture = { ...capture, url: 'https://reference.example/' };
  await writeFile(path.join(evidence, 'reference/blueprint-input.json'), JSON.stringify(safeCapture, null, 2));
  await writeFile(path.join(evidence, 'browser-readback.json'), JSON.stringify({ mode: 'synthetic_store_in_chromium', ...reports }, null, 2));
  console.log(JSON.stringify(reports, null, 2));
} finally {
  await browser.close();
}
