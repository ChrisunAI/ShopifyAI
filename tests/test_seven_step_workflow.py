import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import demo, release
from shared import actions, approvals, audit, design, facts, goods, rules, state
from shared.storage import Store
from test_media_quality import write_png

ROOT = Path(__file__).resolve().parents[1]


class SevenStepWorkflowTest(unittest.TestCase):
    def test_step_one_starts_and_resumes_before_admin_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory, "example-one.myshopify.com")
            state.initialize(store, "example-one.example", "live", "new_store")
            self.assertEqual(state.route(store, menu="１")["next_phase"], "check")
            self.assertTrue(state.route(store, command="暂停")["paused"])
            self.assertEqual(state.route(store, command="１")["next_phase"], "check")
            self.assertEqual(state.route(store, menu="２", command="继续")["next_phase"], "check")
            self.assertEqual(state.route(store, menu="资料审核")["next_phase"], "check")
            queries = rules.research_queries("US", "CO", "LLC", ["US"], "CN", "home",
                                             primary_domain="example-one.example")
            report = rules.source_report(queries, [], identity={"primary_domain": "example-one.example"})
            self.assertEqual(report["gmc_history_status"], "not_publicly_verifiable")
            self.assertNotIn("gmc_history", report["unresolved"])
            self.assertIsNone(report["other_sites"]["confirmed_count"])
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("no address")):
            with patch("urllib.request.urlopen", side_effect=OSError("offline")):
                self.assertEqual(rules.domain_probe("example-one.example")["dns_status"], "unresolved")

    def test_step_two_rejects_duplicate_or_paid_rates_and_checks_contacts_after_save(self):
        with tempfile.TemporaryDirectory() as directory:
            store = demo.make_shop(Path(directory), "US")
            demo.install_facts(store, "US")
            data = store.read("store-facts.json")
            values = facts.confirmed(data)
            rates = actions.standard_shipping(values)
            contact = {field: values[key] for field, key in actions.CONTACT_FIELDS.items()}
            proof = "evidence/settings.txt"
            store.text(proof, "Synthetic readback")
            free = rates["US"]["rates"][0]
            wrong = dict(rates["US"], rates=[free, dict(free, amount="8.00")])
            snapshot = dict(shop_domain=store.shop, evidence=proof, contacts=dict(contact, phone=""),
                            markets={"US": wrong})
            first = actions.setup_plan(store, snapshot, None)
            self.assertEqual(first["contacts"]["phone"]["status"], "fill")
            self.assertFalse(first["shipping"]["US"]["matches"])
            with self.assertRaisesRegex(ValueError, "Standard Shipping"):
                actions.require_setup_readback(store, data)
            snapshot["markets"] = {"US": dict(rates["US"], rates=[dict(free, amount="0.00")])}
            actions.setup_plan(store, snapshot, None)
            with self.assertRaisesRegex(ValueError, "电话"):
                actions.require_setup_readback(store, data)
            snapshot["contacts"] = contact
            actions.setup_plan(store, snapshot, None)
            actions.require_setup_readback(store, data)

    def test_step_three_counts_visual_groups_from_options_and_reuses_front_photo(self):
        options = {str(index): {"颜色": color, "尺码": size}
                   for index, (color, size) in enumerate([
                       ("Blue", "S"), ("Blue", "M"), ("Blue", "L"),
                       ("Red", "S"), ("Red", "M"), ("Red", "L"),
                   ], 1)}
        product = dict(sku="TEST-1", title="Shade", variant_ids=list(options), variant_options=options,
                       source_images=[dict(file="media/front.png", view="front", variant_id="2")])
        plan = goods.plan(product)
        self.assertEqual(plan["visual_groups"], [
            {"representative": "2", "variant_ids": ["1", "2", "3"]},
            {"representative": "4", "variant_ids": ["4", "5", "6"]},
        ])
        self.assertEqual(plan["missing_variant_photos"], ["4"])
        self.assertEqual(plan["image_budget"]["recommended_total_range"], [6, 8])
        self.assertEqual(plan["image_budget"]["shared_gallery_range"], [4, 6])
        self.assertEqual(plan["image_budget"]["extra_visual_variant_main_shots"], 1)
        product["variant_options"]["4"]["Finish"] = "Glossy"
        with self.assertRaisesRegex(ValueError, "相同"):
            goods.plan(product)

    def test_step_four_rejects_unconfirmed_or_substituted_visual_option(self):
        with tempfile.TemporaryDirectory() as directory:
            store = demo.make_shop(Path(directory), "US")
            demo.install_facts(store, "US")
            data = store.read("store-facts.json")
            option = {"id": "B2", "archetype": "quiet_luxury"}
            store.write("design/proposals.json", dict(shop_domain=store.shop, facts_version=data["version"],
                                                     options=[option], needs_employee_choice=True))
            blueprint = {"mode": "original", "visual_system": {"archetype": "warm_craft"}}
            with self.assertRaisesRegex(ValueError, "先保存"):
                approvals.chosen_design(store, data, blueprint)
            store.text("evidence/B2.md", "Employee selected B2")
            design.choose_design(store, {"option_id": " ｂ２ ", "evidence": "evidence/B2.md"})
            with self.assertRaisesRegex(ValueError, "不一致"):
                approvals.chosen_design(store, data, blueprint)
            blueprint["visual_system"]["archetype"] = "quiet_luxury"
            self.assertEqual(approvals.chosen_design(store, data, blueprint)["option_id"], "B2")

    def test_brand_choice_precedes_website_previews_and_dawn_uses_uploaded_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            store = demo.make_shop(Path(directory), "US")
            demo.install_facts(store, "US")
            run = store.read("run-state.json")
            store.write("run-state.json", dict(run, mode="live", shop_use="new_store",
                                               phases={"design": {"status": "needs_approval", "next_action": "选标识"}}))
            data = store.read("store-facts.json")
            store.text("evidence/brand.md", "Selected the second brand and website drafts show it.")
            binding = state.bind(store, dict(shop_domain=store.shop, checked_at=state.now(), evidence="evidence/brand.md"))
            option_assets = []
            for index in (1, 2):
                logo, favicon = f"design/logo-{index}.png", f"design/favicon-{index}.png"
                write_png(store.file(logo), 80, 40, (index * 30, 15, 95))
                write_png(store.file(favicon), 40, 40, (45, 12, index * 60))
                option_assets.append(dict(name=f"Identity {index}", logo=logo, favicon=favicon))
            scope = dict(shop_domain=store.shop, facts_version=data["version"])
            design.propose_brand_assets(store, dict(scope, options=option_assets))
            palette = {"paper": "#ffffff", "ink": "#111111", "accent": "#243b32", "on_accent": "#ffffff"}
            modules = [dict(role=role, title=role, purpose="Content", image_plan="Studio")
                       for role in ("hero", "compare", "story", "footer")]
            website = []
            for index, archetype in enumerate(("quiet_luxury", "warm_craft"), 1):
                preview = f"design/site-{index}.html"
                store.text(preview, f"<h1>Design {index}</h1>")
                website.append(dict(id=f"B{index}", name=archetype, archetype=archetype, style_summary=archetype,
                                    typography="Sans", palette=palette, modules=modules, preview_image=preview,
                                    logo=option_assets[1]["logo"], favicon=option_assets[1]["favicon"]))
            with self.assertRaisesRegex(ValueError, "先让员工"):
                design.propose_designs(store, dict(scope, options=website))
            selection = dict(option_id="L2", evidence="evidence/brand.md", binding_id=binding["id"])
            design.choose_brand_assets(store, selection)
            self.assertEqual(store.read("run-state.json")["phases"]["design"]["status"], "running")
            with self.assertRaisesRegex(ValueError, "已选"):
                design.propose_designs(store, dict(scope, options=[dict(website[0], logo=option_assets[0]["logo"]), website[1]]))
            design.propose_designs(store, dict(scope, options=website))
            design.choose_design(store, dict(selection, option_id="B2"))
            assets = {"logo": "shopify://shop_images/logo-2.png", "favicon": "shopify://shop_images/favicon-2.png"}
            blueprint = {"mode": "original", "visual_system": {"archetype": "warm_craft"}, "brand_assets": assets}
            with self.assertRaisesRegex(ValueError, "上传读回"):
                approvals.chosen_design(store, data, blueprint)
            design.choose_brand_assets(store, dict(selection, shopify_assets=assets, upload_evidence="evidence/brand.md"))
            self.assertEqual(approvals.chosen_design(store, data, blueprint)["brand"]["option_id"], "L2")
            with self.assertRaisesRegex(ValueError, "已选"):
                approvals.chosen_design(store, data, dict(blueprint, logo="shopify://shop_images/logo-1.png"))

    def test_auth_recovery_preserves_other_stores_and_reuses_scoped_cli(self):
        self.assertIn(ROOT / "scripts/shopify-cli-profile.cjs", set(release.sources()))
        with tempfile.TemporaryDirectory() as directory:
            environment = dict(os.environ, SHOPIFYAI_THEME_PROFILE_DIR=directory)
            probe = """
import assert from 'node:assert/strict';
import path from 'node:path';
const root = process.env.SHOPIFYAI_THEME_PROFILE_DIR;
for (const parts of [
  ['/machine', 'Library', 'Preferences', 'shopify-cli-kit-nodejs'],
  ['/machine', 'AppData', 'shopify-cli-kit-nodejs', 'Config'],
  ['/machine', '.config', 'shopify-cli-kit-nodejs'],
]) assert.equal(path.dirname(path.join(...parts)), root);
assert.equal(path.join('unrelated', 'config.json'), 'unrelated' + path.sep + 'config.json');
"""
            subprocess.run(["node", "--require", str(ROOT / "scripts/shopify-cli-profile.cjs"),
                            "--input-type=module", "-e", probe], cwd=ROOT, env=environment, check=True, timeout=5)
        script = """
import assert from 'node:assert/strict';
import {mkdtemp, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {runShopifyWithAuthRecovery} from './scripts/theme-cli.mjs';
import {withAdminStartupLock, isAdminLoggedInUrl} from './scripts/admin-session.mjs';
const root = await mkdtemp(path.join(os.tmpdir(), 'shopify-workflow-'));
const a = 'alpha.myshopify.com';
const b = 'beta.myshopify.com';
const results = [];
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
try {
  await Promise.all([
    withAdminStartupLock(a, root, 3500, async () => {
      results.push('alpha begins');
      await delay(100);
      results.push('alpha ends');
    }),
    withAdminStartupLock(a, root, 3500, () => {
      if (results.at(-1) === 'alpha begins') assert.fail('Two tasks opened the same store');
    }),
    withAdminStartupLock(b, root, 3500, () => { results.push('beta'); }),
  ]);
  assert.ok(results.indexOf('beta') < results.indexOf('alpha ends'));
  assert.equal(isAdminLoggedInUrl('https://admin.shopify.com/store/alpha-old', a), false);
  const calls = [];
  const run = (args, opts) => {
    calls.push({args, profileDir: opts.profileDir});
    return opts.profileDir || args.includes(b)
      ? {status: 0} : {status: 1, stderr: 'No authenticated account found for alias'};
  };
  const runTheme = shop => runShopifyWithAuthRecovery(['theme', 'list', '--store', shop],
    {shop, privateRoot: root, privateEntry: 'test-cli'}, run);
  assert.equal(runTheme(a).auth_recovered, true);
  assert.ok(calls.at(-1).profileDir.includes(a));
  assert.equal(runTheme(b).auth_recovered, false);
  assert.equal(calls.at(-1).profileDir, undefined);
  assert.equal(runTheme(a).auth_recovered, false);
  assert.ok(calls.at(-1).args.includes('--no-input'));
  assert.ok(calls.every(call => !call.args.includes('logout')));
} finally {
  await rm(root, {recursive: true, force: true});
}
"""
        subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True, timeout=10)

    def test_local_browser_covers_color_size_combinations_and_nested_policy_boxes(self):
        playwright = audit.find_playwright_entry()
        if not playwright:
            self.skipTest("Playwright is unavailable")
        script = """
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdtemp, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {chromium, inspectContentLayout, verifyProductVariants} from './scripts/browser.mjs';
const options = ['Blue / S', 'Blue / M', 'Red / S', 'Red / M'];
let skipId = '';
const server = createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname.endsWith('.js')) {
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({variants: options.map((title, index) => ({
      id: 101 + index, title, available: index !== 3,
    }))}));
    return;
  }
  const requested = url.searchParams.get('variant') || '101';
  const id = requested === skipId ? '101' : requested;
  const icon = encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="red"/></svg>');
  res.setHeader('Content-Type', 'text/html');
  res.end('<main><h1>Shade</h1><span class="price-item--regular">$19.00</span>'
    + '<section class="product__media"><img src="data:image/svg+xml,' + icon + '"></section>'
    + '<form action="/cart/add"><input name="id" value="' + id + '">'
    + '<button name="add" ' + (id === '104' ? 'disabled' : '') + '>Buy</button></form></main>');
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const root = await mkdtemp(path.join(os.tmpdir(), 'shopify-browser-'));
const browser = await chromium(null);
try {
  const url = 'http://127.0.0.1:' + server.address().port + '/fr-ca/products/shade';
  const expectedVariantIds = ['101', '102', '103', '104'];
  const report = await verifyProductVariants(browser, url, root, {expectedVariantIds});
  assert.deepEqual(report.variants.map(item => item.variant_id), expectedVariantIds);
  assert.equal(report.coverage_verified && report.all_images_ok && report.availability_consistent, true);
  skipId = '104';
  const retry = await verifyProductVariants(browser, url, root, {expectedVariantIds});
  assert.deepEqual(retry.missing_variant_ids, ['104']);
  assert.equal(retry.coverage_verified, false);

  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const text = '<p>Orders typically arrive in four to seven business days.</p>';
  await page.setContent('<main><div class="shopify-policy__container"><div class="shopify-policy__body"><div class="rte"><article class="sf-doc">'
    + text + '</article></div></div></div></main>');
  assert.equal((await page.evaluate(inspectContentLayout)).nested, false);
  await page.setContent('<style>.box {border:1px solid gray;padding:10px}</style><main><div class="box"><div class="box"><div class="box">'
    + text + '</div></div></div></main>');
  assert.equal((await page.evaluate(inspectContentLayout)).nested, true);
  await page.close();
} finally {
  await browser.close();
  server.close();
  await rm(root, {recursive: true, force: true});
}
"""
        env = dict(os.environ, FACTORY_PLAYWRIGHT=str(playwright))
        channel = audit.detect_system_browser_channel()
        if channel:
            env["FACTORY_CHROME_CHANNEL"] = channel
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, env=env,
                                capture_output=True, text=True, timeout=35)
        self.assertEqual(result.returncode, 0, result.stderr)
