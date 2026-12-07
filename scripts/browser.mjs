import { existsSync, readdirSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { lookup, Resolver } from 'node:dns/promises';
import os from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..');
const viewports = [[1440, 1000], [768, 1024], [390, 844]];

function moduleSpecifier(entry) {
  if (!entry) return 'playwright';
  return /^file:\/\//i.test(entry) ? entry : pathToFileURL(path.resolve(entry)).href;
}

function findNpxPlaywrightEntry() {
  const roots = [
    path.join(os.homedir(), '.npm', '_npx'),
    path.join(os.homedir(), 'AppData', 'Local', 'npm-cache', '_npx'),
  ];
  if (process.env.LOCALAPPDATA) {
    roots.push(path.join(process.env.LOCALAPPDATA, 'npm-cache', '_npx'));
  }
  for (const npxRoot of roots) {
    if (!existsSync(npxRoot)) continue;
    try {
      for (const entry of readdirSync(npxRoot).sort()) {
        for (const pkg of ['playwright', 'playwright-core']) {
          const candidate = path.join(npxRoot, entry, 'node_modules', pkg, 'index.mjs');
          if (existsSync(candidate)) return candidate;
        }
      }
    } catch { /* ignore unreadable cache */ }
  }
  return '';
}

async function resolvePlaywright() {
  const explicit = (process.env.FACTORY_PLAYWRIGHT || '').trim();
  if (explicit) return import(moduleSpecifier(explicit));
  const localPw = path.join(ROOT, 'node_modules', 'playwright', 'index.mjs');
  if (existsSync(localPw)) return import(pathToFileURL(localPw).href);
  const localCore = path.join(ROOT, 'node_modules', 'playwright-core', 'index.mjs');
  if (existsSync(localCore)) return import(pathToFileURL(localCore).href);
  const npxEntry = findNpxPlaywrightEntry();
  if (npxEntry) return import(pathToFileURL(npxEntry).href);
  return import('playwright');
}

export async function chromium(dnsPin) {
  const playwright = await resolvePlaywright();
  const baseArgs = ['--disable-blink-features=AutomationControlled'];
  const pinArgs = dnsPin && !dnsPin.viaProxy
    ? [`--host-resolver-rules=MAP ${dnsPin.hostname} ${dnsPin.address}, MAP * ~NOTFOUND`, '--no-proxy-server']
    : [];
  const explicitChannel = (process.env.FACTORY_CHROME_CHANNEL || '').trim();
  if (explicitChannel) {
    const chArgs = ['chrome', 'msedge'].includes(explicitChannel)
      ? ['--headless=new', ...baseArgs, ...pinArgs]
      : [...baseArgs, ...pinArgs];
    try {
      return await playwright.chromium.launch({ channel: explicitChannel, ignoreDefaultArgs: ['--enable-automation'], args: chArgs });
    } catch {
      // Fall through to auto-detected browser channels if configured channel is unavailable.
    }
  }
  // Prefer locally installed real Chrome/Edge on macOS/Windows with --headless=new before falling back to Chromium
  for (const fallbackChannel of ['chrome', 'msedge']) {
    try {
      return await playwright.chromium.launch({
        channel: fallbackChannel,
        ignoreDefaultArgs: ['--enable-automation'],
        args: ['--headless=new', ...baseArgs, ...pinArgs],
      });
    } catch {
      // Try next channel.
    }
  }
  return playwright.chromium.launch({ ignoreDefaultArgs: ['--enable-automation'], args: [...baseArgs, ...pinArgs] });
}

export function isFakeIpProxyAddress(address) {
  const octets = String(address || '').split('.').map(Number);
  return octets.length === 4 && octets[0] === 198 && (octets[1] === 18 || octets[1] === 19);
}

async function resolvePublicViaPublicDns(hostname) {
  try {
    const resolver = new Resolver();
    resolver.setServers(['1.1.1.1', '8.8.8.8', '223.5.5.5']);
    const addresses = await resolver.resolve4(hostname);
    const valid = addresses.filter((addr) => publicAddress(addr));
    if (valid.length) return valid;
  } catch {
    // Fall back to HTTPS DoH when Clash/Surge TUN intercepts or blocks raw UDP:53
  }
  const dohEndpoints = [
    `https://dns.alidns.com/resolve?name=${encodeURIComponent(hostname)}&type=A`,
    `https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(hostname)}&type=A`,
  ];
  for (const endpoint of dohEndpoints) {
    try {
      const res = await fetch(endpoint, {
        headers: { Accept: 'application/dns-json' },
        signal: AbortSignal.timeout(4000),
      });
      if (!res.ok) continue;
      const payload = await res.json();
      const answers = Array.isArray(payload?.Answer) ? payload.Answer : [];
      const ips = answers
        .filter((a) => a && a.type === 1 && typeof a.data === 'string' && publicAddress(a.data))
        .map((a) => a.data);
      if (ips.length) return ips;
    } catch { /* try next DoH endpoint */ }
  }
  return [];
}

export function isLocalOrInternalHostname(hostname) {
  const h = String(hostname || '').trim().toLowerCase().replace(/\.$/, '');
  if (!h || !h.includes('.')) return true;
  if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(h)) return !publicAddress(h);
  return /(?:^|\.)(?:localhost|local|internal|invalid|lan|home|arpa|localdomain|intranet|corp)$/i.test(h);
}

export async function referencePin(url, { lookupFn = lookup, publicResolveFn = resolvePublicViaPublicDns, allowFakeIpFallback = false } = {}) {
  if (url.protocol !== 'https:' || url.username || url.password || url.port
      || !/^[a-z0-9.-]+$/.test(url.hostname)) throw Error('参考网址须为公开 HTTPS 地址。');
  if (isLocalOrInternalHostname(url.hostname)) throw Error('参考网址不能指向本地地址。');
  const addresses = await lookupFn(url.hostname, { all: true, family: 4 });
  if (!addresses.length) throw Error('参考网址不能指向本地地址。');
  if (addresses.every(({ address }) => publicAddress(address))) {
    return { hostname: url.hostname, address: addresses[0].address, viaProxy: false };
  }
  if (addresses.every(({ address }) => isFakeIpProxyAddress(address))) {
    try {
      const publicAddrs = await publicResolveFn(url.hostname);
      if (publicAddrs.length && publicAddrs.every((addr) => publicAddress(addr))) {
        return { hostname: url.hostname, address: publicAddrs[0], viaProxy: true };
      }
    } catch {
      // Fall through: for trusted storefront audit/verify-variants allow Fake-IP fallback;
      // for untrusted external reference sites keep strict public-DNS rejection.
    }
    if (allowFakeIpFallback) {
      return { hostname: url.hostname, address: addresses[0].address, viaProxy: true };
    }
  }
  throw Error('参考网址不能指向本地地址。');
}
function getGeometry() {
  const main = document.querySelector('main, [role=main]') || document.body;
  const sections = [...main.querySelectorAll('section, [data-sf-region], article')].filter((el) =>
    !el.parentElement.closest('section, [data-sf-region], article'));
  const regions = sections.length ? sections : [...main.children];
  return regions.filter((el) => el.getBoundingClientRect().height > 10).slice(0, 25).map((el, index) => {
    const rect = el.getBoundingClientRect();
    const css = getComputedStyle(el);
    const hasHeading = !!el.querySelector('h1');
    const hasProduct = !!el.querySelector('form[action*="/cart/add"]');
    const productLinks = [...el.querySelectorAll('a[href*="/products/"]')].length;
    let role = index === 0 || hasHeading ? 'hero' : hasProduct ? 'product' : productLinks >= 2 ? 'collection' : 'story';
    const declared = el.getAttribute('data-sf-region');
    if (['hero', 'product', 'collection', 'guide', 'story'].includes(declared)) role = declared;
    const columns = css.gridTemplateColumns.split(' ').filter((entry) => entry !== 'none').length;
    const layout = columns > 2 ? 'grid' : columns === 2 || (css.display.includes('flex') && css.flexDirection === 'row') ? 'split' : 'stack';
    return {
      role, layout,
      bounds: { x: Math.round(rect.x), y: Math.round(rect.y + scrollY), width: Math.round(rect.width), height: Math.round(rect.height) },
      interaction: { links: el.querySelectorAll('a[href]').length, buttons: el.querySelectorAll('button').length,
        disclosures: el.querySelectorAll('details').length },
    };
  });
}

async function settleImages(page) {
  await page.evaluate(async () => {
    const step = Math.max(window.innerHeight, 600);
    const height = document.body.scrollHeight;
    const scrollDeadline = performance.now() + 1600;
    for (let y = 0; y <= height && performance.now() < scrollDeadline; y += step) {
      window.scrollTo(0, y);
      await new Promise((r) => setTimeout(r, 80));
    }
    window.scrollTo(0, 0);
    await Promise.all([...document.querySelectorAll('img')].map((img) => {
      if (img.complete) return null;
      return new Promise((resolve) => {
        const timer = setTimeout(resolve, 2500);
        img.addEventListener('load', () => { clearTimeout(timer); resolve(); }, { once: true });
        img.addEventListener('error', () => { clearTimeout(timer); resolve(); }, { once: true });
      });
    }));
  }).catch(() => null);
}

export async function captureReference(browser, address, output, { localFixture = false } = {}) {
  const url = new URL(address);
  if (!localFixture) {
    await referencePin(url);
  }
  await mkdir(output, { recursive: true, mode: 0o700 });
  const context = await browser.newContext({ serviceWorkers: 'block', acceptDownloads: false });
  try {
    if (!localFixture) {
      // Only requests on the employee-supplied origin are allowed. Use the authorized Codex browser for external media and interactions.
      await context.route('**/*', (route) => {
        const request = route.request();
        const target = new URL(request.url());
        return target.origin === url.origin && ['GET','HEAD'].includes(request.method()) ? route.continue() : route.abort();
      });
    }
    const page = await context.newPage();
    const captures = {};
    for (const [width, height] of viewports) {
      await page.setViewportSize({ width, height });
      const response = await page.goto(address, { waitUntil: 'domcontentloaded', timeout: 24000 });
      if (!response?.ok() || new URL(page.url()).origin !== url.origin) throw Error('参考页面未成功打开。');
      await page.locator('body').waitFor();
      await settleImages(page);
      const geometry = await page.evaluate(getGeometry);
      await page.screenshot({ path: path.join(output, `reference-${width}.png`), fullPage: true, timeout: 20000 });
      captures[width] = geometry;
    }
    const regions = captures[1440].map((region, index) => ({
      role: region.role, layout: region.layout, interaction: region.interaction, desktop: region.bounds,
      tablet: captures[768][index]?.role === region.role ? captures[768][index].bounds : null,
      mobile: captures[390][index]?.role === region.role ? captures[390][index].bounds : null,
    }));
    const result = { url: address, regions };
    await writeFile(path.join(output, 'reference.json'), JSON.stringify(result, null, 2), { mode: 0o600 });
    return result;
  } finally {
    await context.close();
  }
}

function publicAddress(address) {
  // Only use public IPv4 for this optional CLI probe. The authorized browser handles IPv6-only references.
  const octets = address.split('.').map(Number);
  const [first, second, third] = octets;
  return octets.length === 4 && !address.includes(':') && first > 0 && first < 224
    && first !== 10 && first !== 127 && !(first === 169 && second === 254)
    && !(first === 172 && second >= 16 && second <= 31) && !(first === 192 && second === 168)
    && !(first === 100 && second >= 64 && second <= 127) && !(first === 198 && [18, 19].includes(second))
    && !(first === 192 && [0, 88].includes(second)) && !(first === 198 && second === 51 && third === 100)
    && !(first === 203 && second === 0 && third === 113);
}

function stripQuery(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return rawUrl;
  }
}

const MARKET_PREFIX_RE = /^\/([a-z]{2}(?:-[a-z]{2,4})?)(?=\/|$)/i;
const LOCALIZED_AUDIT_PATH_RE = /^\/(?:[a-z]{2}(?:-[a-z]{2,4})?\/)?(pages|policies|collections|blogs)\//i;

export function normalizePathname(pathname) {
  const clean = String(pathname || '/').replace(/\/{2,}/g, '/');
  if (clean.length > 1 && clean.endsWith('/')) return clean.slice(0, -1);
  return clean || '/';
}

export function extractMarketPrefix(pathname) {
  const norm = normalizePathname(pathname);
  const match = norm.match(MARKET_PREFIX_RE);
  return match ? `/${match[1].toLowerCase()}` : '';
}

export function stripMarketPrefix(pathname) {
  const norm = normalizePathname(pathname);
  const prefix = extractMarketPrefix(norm);
  if (!prefix) return norm;
  const rest = norm.slice(prefix.length);
  return rest ? (rest.startsWith('/') ? rest : `/${rest}`) : '/';
}

export function applyMarketPrefix(relPath, marketPrefix) {
  const norm = normalizePathname(relPath.startsWith('/') ? relPath : `/${relPath}`);
  if (!marketPrefix) return norm;
  if (extractMarketPrefix(norm)) return norm;
  return norm === '/' ? marketPrefix : `${marketPrefix}${norm}`;
}

export function marketLabel(prefix) {
  return prefix || 'default';
}

export function evaluateMarketStatus({ expectedOrigin = '', actualOrigin = '', expectedPrefix = '', actualPathname = '/', status = 0, passwordGate = false }) {
  const actualPrefix = extractMarketPrefix(actualPathname);
  const expectedMarket = marketLabel(expectedPrefix);
  const actualMarket = marketLabel(actualPrefix);
  const sameOrigin = !expectedOrigin || !actualOrigin || expectedOrigin === actualOrigin;
  const sameMarket = sameOrigin && actualPrefix === expectedPrefix;
  let verificationStatus = 'verified';
  let verificationLabel = '已验证';
  let mismatchReason = '';
  if (passwordGate) {
    verificationStatus = 'unverified';
    verificationLabel = '未验证（密码保护页）';
    mismatchReason = '站点处于密码保护页';
  } else if (status !== 200) {
    verificationStatus = 'unverified';
    verificationLabel = `未验证（HTTP ${status}）`;
    mismatchReason = `页面不可访问 HTTP ${status}`;
  } else if (!sameOrigin) {
    verificationStatus = 'unverified';
    verificationLabel = '未验证（跳转至其他域名/市场）';
    mismatchReason = `目标站点为 ${expectedOrigin}，但实际跳转至 ${actualOrigin}`;
  } else if (!sameMarket) {
    verificationStatus = 'unverified';
    if (expectedPrefix && !actualPrefix) {
      verificationLabel = '未验证（跳回默认市场）';
      mismatchReason = `目标市场为 ${expectedMarket}，但实际打开或跳回了默认市场页面`;
    } else {
      verificationLabel = `未验证（市场不匹配：实际 ${actualMarket}）`;
      mismatchReason = `目标市场为 ${expectedMarket}，但实际打开了 ${actualMarket} 市场页面`;
    }
  }
  return {
    expected_market: expectedMarket,
    actual_market: sameOrigin ? actualMarket : `${actualOrigin}${actualPrefix || ''}`,
    market_verified: verificationStatus === 'verified',
    verification_status: verificationStatus,
    verification_label: verificationLabel,
    market_mismatch_reason: mismatchReason,
  };
}

function renderAuditMarkdown(results) {
  const ms = results.market_summary || {};
  const lines = [
    '# 站点巡检报告（Storefront Audit）',
    '',
    `- **巡检时间**：${results.checked_at}`,
    `- **请求入口网址**：${results.base_url}`,
    `- **目标市场**：\`${results.expected_market}\``,
    `- **首页实际打开网址**：${results.actual_home_url}`,
    `- **首页实际检查市场**：\`${results.actual_home_market}\`（html lang: \`${results.home_html_lang || '未声明'}\`）`,
    `- **首页市场状态**：${ms.home_verified ? '已验证' : (results.viewports?.[1440]?.verification_label || '未验证')}`,
    `- **页面验证统计**：已验证 ${ms.pages_verified ?? 0} / ${ms.pages_total ?? 0}（未验证 ${ms.pages_unverified ?? 0}）`,
    `- **商品页验证统计**：已验证 ${ms.products_verified ?? 0} / ${ms.products_total ?? 0}（未验证 ${ms.products_unverified ?? 0}）`,
    `- **发现问题总数**：${results.issues.length}`,
    '',
  ];
  if (results.detected_alternate_markets?.length) {
    lines.push('## 页面检测到的其他市场入口', '');
    for (const alt of results.detected_alternate_markets) {
      lines.push(`- \`${alt.market_prefix || 'default'}\` → ${alt.url}（来源：${alt.source}）`);
    }
    lines.push('');
  }
  if (ms.unverified_items?.length) {
    lines.push('## 未验证页面 / 市场跳回清单', '', '| 类型 | 请求路径 | 实际打开网址 | 实际市场 | 状态 |', '| --- | --- | --- | --- | --- |');
    for (const item of ms.unverified_items) {
      lines.push(`| ${item.kind} | \`${item.path}\` | ${item.actual_url} | \`${item.actual_market}\` | ${item.verification_label} |`);
    }
    lines.push('');
  }
  lines.push('## 页面实际检查明细', '', '| 请求路径 | 实际打开网址 | 实际市场 | HTTP | 状态 | H1 |', '| --- | --- | --- | --- | --- | --- |');
  for (const p of results.pages) {
    const h1 = String(p.h1 || '').replace(/\|/g, '\\|').slice(0, 60);
    lines.push(`| \`${p.path}\` | ${p.url} | \`${p.actual_market || 'unknown'}\` | ${p.status} | ${p.verification_label || p.verification_status || ''} | ${h1} |`);
  }
  lines.push('');
  if (results.products.length) {
    lines.push('## 商品页实际检查明细', '', '| 请求路径 | 实际打开网址 | 实际市场 | HTTP | 状态 | H1 |', '| --- | --- | --- | --- | --- | --- |');
    for (const p of results.products) {
      const h1 = String(p.h1_text || '').replace(/\|/g, '\\|').slice(0, 60);
      lines.push(`| \`${p.path}\` | ${p.url} | \`${p.actual_market || 'unknown'}\` | ${p.status} | ${p.verification_label || p.verification_status || ''} | ${h1} |`);
    }
    lines.push('');
  }
  if (results.articles?.length) {
    lines.push('## 博文深度检查明细', '', '| 博文路径 | HTTP | 状态 | 词/字数 | H2 数 | 列表/表 | 商品内链 | 标题 |', '| --- | --- | --- | --- | --- | --- | --- | --- |');
    for (const a of results.articles) {
      const h1 = String(a.h1 || a.title || '').replace(/\|/g, '\\|').slice(0, 50);
      lines.push(`| \`${a.path}\` | ${a.status} | ${a.verification_label || a.verification_status || ''} | ${a.word_count ?? 0} ${a.length_unit || 'words'} | ${a.h2_count ?? 0} | ${a.list_items ?? 0}/${a.table_count ?? 0} | ${a.internal_shop_links ?? 0} | ${h1} |`);
    }
    lines.push('');
  }
  if (results.issues.length) {
    lines.push('## 问题列表', '');
    for (const iss of results.issues) {
      lines.push(`- **[${iss.severity}]** \`${iss.area}\`：${iss.reason}`);
    }
    lines.push('');
  }
  return `${lines.join('\n')}\n`;
}

const DEFAULT_AUDIT_PAGES = [
  '/collections/all',
  '/pages/about-us',
  '/pages/contact',
  '/pages/faq',
  '/pages/payment-policy',
  '/pages/shipping-policy',
  '/pages/return-refund-policy',
  '/pages/privacy-policy',
  '/pages/terms-of-service',
  '/policies/shipping-policy',
  '/policies/refund-policy',
  '/policies/privacy-policy',
  '/policies/terms-of-service',
];

const LIVE_EXTENDED_AUDIT_PAGES = [
  '/policies/contact-information',
  '/search',
  '/cart',
];

export async function auditStorefront(browser, baseUrl, output, { pages = DEFAULT_AUDIT_PAGES, password = '', forbiddenTerms = [], entityName = '', allowCjk = false, expectCards = false, expectPayPal = false, noCards = false, localFixture = false } = {}) {
  const originUrl = new URL(baseUrl);
  const previewThemeId = originUrl.searchParams.get('preview_theme_id') || '';
  const expectedMarketPrefix = extractMarketPrefix(originUrl.pathname);
  const expectedMarket = marketLabel(expectedMarketPrefix);
  if (!localFixture) {
    await referencePin(originUrl, { allowFakeIpFallback: true });
  }
  await mkdir(output, { recursive: true, mode: 0o700 });
  const context = await browser.newContext({ serviceWorkers: 'block', acceptDownloads: false });
  const results = {
    base_url: stripQuery(baseUrl),
    expected_market: expectedMarket,
    actual_home_url: stripQuery(baseUrl),
    actual_home_market: expectedMarket,
    home_html_lang: '',
    checked_at: new Date().toISOString(),
    password_unlocked: false,
    detected_alternate_markets: [],
    market_summary: {},
    viewports: {},
    pages: [],
    articles: [],
    products: [],
    nav_links: [],
    issues: [],
  };
  const withPreview = (rel) => {
    const u = new URL(rel, originUrl.origin);
    if (previewThemeId && !u.searchParams.has('preview_theme_id')) u.searchParams.set('preview_theme_id', previewThemeId);
    return u.href;
  };
  const checkForbidden = (text) => forbiddenTerms.filter((term) => term && text.toLowerCase().includes(term.toLowerCase()));
  try {
    const page = await context.newPage();
    if (password) {
      await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 24000 });
      const pwdInput = page.locator('input[name="password"], input[type="password"]').first();
      const onPasswordPage = new URL(page.url()).pathname.includes('/password') || (await pwdInput.count()) > 0;
      if (onPasswordPage) {
        if (!(await pwdInput.isVisible().catch(() => false))) {
          const trigger = page.locator('summary.modal__toggle, .password-link, a[href*="LoginModal"], summary:has-text("password"), button:has-text("password")').first();
          if ((await trigger.count()) > 0) {
            await trigger.click().catch(() => null);
            await pwdInput.waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
          }
        }
        await pwdInput.fill(password);
        const submit = page.locator('button[type="submit"], input[type="submit"]').first();
        await Promise.all([
          page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 20000 }).catch(() => null),
          submit.count().then((n) => (n > 0 ? submit.click() : pwdInput.press('Enter'))),
        ]);
        results.password_unlocked = !new URL(page.url()).pathname.includes('/password');
      }
    }
    const placeholderRegex = /lorem ipsum|welcome to our store|talk about your brand|example product title|share information about your brand|your store name|pair text with an image to focus on your chosen|describe a product|multimedia collage|example@example\.com|123 main st|555-555-5555|as seen on (?:forbes|vogue)|only 1 left in stock|\{\{[^}]{1,60}\}\}|\{%[^%]{1,60}%\}/i;
    const bannedClaimRegex = /\b(?:miracle cure|100%\s+guaranteed\s+cure|clinically proven to cure)\b/i;
    const aiClicheRegex = /\b(?:in today'?s fast-paced world|in today'?s busy world|in a world where|unlock the power of|look no further|delve into|game-?changer|revolutionize your|elevate your [a-z0-9 -]{1,28} (?:experience|space|routine|lifestyle|home|style)|in conclusion,|to sum up,|ultimately,\s+choosing the right|seamlessly blends?|testament to|tapestry of|navigate the world of|let'?s dive (?:right )?in|without further ado|it is important to note that|it'?s worth noting that|stands out as a|whether you'?re a [a-z0-9 -]{2,32} or a [a-z0-9 -]{2,32}|dans le monde (?:d'aujourd'hui|effr[ée]n[ée])|ne cherchez plus|en conclusion,|plongeons dans|in der heutigen schnelllebigen welt|suchen sie nicht weiter|zusammenfassend l[äa]sst sich sagen|tauchen wir ein|w dzisiejszym szybkim [śs]wiecie|nie szukaj dalej|podsumowuj[ąa]c,|en el mundo acelerado de hoy|no busques m[áa]s|en conclusi[óo]n,|nel mondo frenetico di oggi|non cercare oltre|in conclusione,|in de snelle wereld van vandaag|zoek niet verder|concluderend,)\b/i;
    const discoveredProductPaths = new Set();
    const discoveredNavPaths = new Set();
    const discoveredArticlePaths = new Set();
    let footerPaymentIcons = [];
    for (const [width, height] of [[1440, 1000], [390, 844]]) {
      await page.setViewportSize({ width, height });
      const res = await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 24000 });
      await page.locator('body').waitFor();
      await settleImages(page);
      const metrics = await page.evaluate(() => {
        const overflow = document.documentElement.scrollWidth > window.innerWidth + 2;
        const text = (document.body.innerText || '').trim();
        const hasCjk = /[\u4e00-\u9fff\u3400-\u4dbf]/.test(text);
        const brokenImgs = [...document.querySelectorAll('img')].filter((i) => i.complete && i.naturalWidth === 0).map((i) => i.src);
        const nav = [...document.querySelectorAll('header a[href], footer a[href]')].map((a) => ({
          area: a.closest('header') ? 'header' : 'footer',
          label: (a.innerText || a.getAttribute('aria-label') || '').trim(),
          rawHref: (a.getAttribute('href') || '').trim(),
          href: a.href,
        })).filter((item) => item.href && !item.href.startsWith('javascript:'));
        const deadHashLinks = nav.filter((item) => item.rawHref === '#' || item.rawHref === '').map((item) => `${item.area}:${item.label || '#'}`);
        const placeholderSocialLinks = nav
          .filter((item) => /(?:facebook\.com|instagram\.com|twitter\.com|x\.com|tiktok\.com|pinterest\.com|youtube\.com)\/(?:shopify|yourstore|example|username)?\/?$/i.test(item.href))
          .map((item) => item.href);
        const fakeUrgencyMatch = text.match(/(?:only\s+\d+\s+left\s+in\s+stock\s*!?\s*order\s+now|someone\s+in\s+[A-Za-z\s]+\s+just\s+bought|flash\s+sale\s+ends\s+in\s+\d+:\d+|hurry!?\s+sale\s+ends\s+soon|people\s+are\s+viewing\s+this\s+right\s+now)/i);
        const favicon = document.querySelector('link[rel~="icon"][href]');
        const faviconUrl = favicon?.href || '';
        const hasFavicon = Boolean(faviconUrl);
        const hasHeaderLogo = [...document.querySelectorAll('header img[src]')].some((img) => img.complete && img.naturalWidth > 0);
        const footerEl = document.querySelector('footer');
        const footerEmails = footerEl
          ? [...new Set((footerEl.innerText || '').match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g) || [])].map((e) => e.toLowerCase())
          : [];
        const footerBlocks = footerEl ? [...footerEl.querySelectorAll('.footer-block')] : [];
        const footerHasContactInBlocks = footerBlocks.some((blk) => /mailto:|tel:/.test(blk.innerHTML) || /@/.test(blk.innerText || ''));
        const contactOutsideFooter = Boolean(document.querySelector('.sf-footer-contact') && !document.querySelector('footer .sf-footer-contact'));
        const footerPoweredBy = Boolean(footerEl && /powered by shopify/i.test(footerEl.innerText || ''));
        const paymentIcons = footerEl ? [...footerEl.querySelectorAll('.list-payment li svg')].map((svg) => {
          const raw = svg.getAttribute('aria-labelledby') || svg.querySelector('title')?.textContent || svg.id || 'unknown';
          return raw.replace(/^pi-/i, '').trim().toLowerCase();
        }) : [];
        const footerHeadingSizes = footerEl ? [...footerEl.querySelectorAll('.footer-block__heading, nav h2')].map((el) => parseFloat(getComputedStyle(el).fontSize)).filter(Boolean) : [];
        const footerLinkSizes = footerEl ? [...footerEl.querySelectorAll('.footer-block__details-content p, .footer-block__details-content a, nav li a')].map((el) => parseFloat(getComputedStyle(el).fontSize)).filter(Boolean) : [];
        const spread = (arr) => (arr.length > 1 ? Math.max(...arr) - Math.min(...arr) : 0);
        const footerFontMismatch = spread(footerHeadingSizes) > 1.5 || spread(footerLinkSizes) > 1.5;
        const rootStyle = getComputedStyle(document.documentElement);
        const hasSfBrand = Boolean(document.querySelector('link[href*="sf-brand.css"]'));
        const sfHeadingVar = rootStyle.getPropertyValue('--sf-font-heading').trim();
        const sfBodyVar = rootStyle.getPropertyValue('--sf-font-body').trim();
        const fontVarBroken = hasSfBrand && (!sfHeadingVar || !sfBodyVar);
        const lookbookTopOverlay = [...document.querySelectorAll('.sf-lookbook__tile')].some((tile) => {
          const bar = tile.querySelector('.sf-lookbook__bar');
          if (!bar) return false;
          const tr = tile.getBoundingClientRect();
          const br = bar.getBoundingClientRect();
          return tr.height > 120 && br.top < tr.top + tr.height * 0.4;
        });
        let lookbookHasHole = false;
        const mosaic = document.querySelector('.sf-lookbook__mosaic');
        if (mosaic) {
          const tiles = [...mosaic.querySelectorAll('.sf-lookbook__tile')];
          const mr = mosaic.getBoundingClientRect();
          if (tiles.length >= 3 && mr.width > 500 && mr.height > 200) {
            const tileArea = tiles.reduce((acc, el) => {
              const r = el.getBoundingClientRect();
              return acc + r.width * r.height;
            }, 0);
            if (tileArea / (mr.width * mr.height) < 0.78) lookbookHasHole = true;
          }
        }
        const singularPluralBug = [...document.querySelectorAll('.sf-cat-tile__tag')].some((el) => /\b1\s+items\b/i.test(el.innerText || ''));
        const sectionImgMap = new Map();
        const sectionSelectors = ['.sf-hero', '.sf-cat-grid', '.sf-compare', '.sf-story', '.sf-lookbook', '.sf-faq-guide'];
        for (const sel of sectionSelectors) {
          const sec = document.querySelector(sel);
          if (!sec) continue;
          const seenInSec = new Set();
          for (const img of sec.querySelectorAll('img')) {
            const rawSrc = img.currentSrc || img.getAttribute('src') || '';
            if (!rawSrc) continue;
            const file = rawSrc.split('?')[0].split('/').pop();
            if (!file || seenInSec.has(file)) continue;
            seenInSec.add(file);
            if (!sectionImgMap.has(file)) sectionImgMap.set(file, []);
            sectionImgMap.get(file).push(sel);
          }
        }
        const duplicateSectionImages = [...sectionImgMap.entries()].filter(([, secs]) => secs.length > 1).map(([file, secs]) => `${file} (${secs.join(', ')})`);
        const productLinks = [...document.querySelectorAll('a[href*="/products/"]')].map((a) => {
          try {
            const u = new URL(a.href);
            return u.origin === location.origin ? u.pathname : '';
          } catch {
            return '';
          }
        }).filter(Boolean);
        const mainCollectionLinks = [...document.querySelectorAll('main a[href*="/collections/"]')].map((a) => {
          try {
            const u = new URL(a.href);
            return u.origin === location.origin ? u.pathname : '';
          } catch {
            return '';
          }
        }).filter(Boolean);
        const alternateMarkets = [];
        for (const link of document.querySelectorAll('link[rel="alternate"][hreflang][href]')) {
          const hreflang = (link.getAttribute('hreflang') || '').trim();
          if (!hreflang || hreflang.toLowerCase() === 'x-default') continue;
          try {
            const u = new URL(link.href);
            if (['https:', 'http:'].includes(u.protocol)) {
              alternateMarkets.push({ url: `${u.origin}${u.pathname}`, pathname: u.pathname, source: `hreflang:${hreflang}` });
            }
          } catch { /* ignore invalid alternate link */ }
        }
        const robotsMeta = (document.querySelector('meta[name="robots"]')?.getAttribute('content') || '').trim();
        const canonicalHref = (document.querySelector('link[rel="canonical"]')?.getAttribute('href') || '').trim();
        const scrollHeight = Math.round(document.documentElement.scrollHeight || 0);
        const h1El = document.querySelector('h1');
        const h1FontSize = h1El ? Math.round(parseFloat(getComputedStyle(h1El).fontSize || '0')) : 0;
        const smallMobileInputs = [...document.querySelectorAll('input[type="text"], input[type="email"], input[type="search"], textarea, select')]
          .filter((el) => {
            const rect = el.getBoundingClientRect();
            if (rect.width < 10 || rect.height < 10) return false;
            const fs = parseFloat(getComputedStyle(el).fontSize || '16');
            return Number.isFinite(fs) && fs < 15.5;
          }).length;
        return {
          overflow, scrollHeight, smallMobileInputs, h1FontSize, hasCjk, text, brokenImgs, deadHashLinks, placeholderSocialLinks,
          fakeUrgency: fakeUrgencyMatch ? fakeUrgencyMatch[0] : '',
          hasFavicon, faviconUrl, hasHeaderLogo,
          robotsMeta, canonicalHref,
          footerHasContactInBlocks, footerEmails, contactOutsideFooter, footerPoweredBy, paymentIcons, footerFontMismatch,
          fontVarBroken, lookbookTopOverlay, lookbookHasHole, singularPluralBug, duplicateSectionImages,
          productLinks, mainCollectionLinks, alternateMarkets, htmlLang: (document.documentElement.getAttribute('lang') || '').trim(),
          title: document.title, h1: document.querySelector('h1')?.innerText?.trim() || '', nav,
        };
      });
      await page.screenshot({ path: path.join(output, `home-${width}.png`), fullPage: true, timeout: 20000 });
      const leaked = checkForbidden(metrics.text);
      const placeholderMatch = metrics.text.match(placeholderRegex);
      const actualHomeUrlObj = new URL(page.url());
      const actualHomeUrl = stripQuery(page.url());
      const isPasswordGate = actualHomeUrlObj.pathname.includes('/password');
      const homeStatus = res?.status() || 0;
      const homeMarketEval = evaluateMarketStatus({
        expectedOrigin: originUrl.origin,
        actualOrigin: actualHomeUrlObj.origin,
        expectedPrefix: expectedMarketPrefix,
        actualPathname: actualHomeUrlObj.pathname,
        status: homeStatus,
        passwordGate: isPasswordGate,
      });
      const faviconLoaded = metrics.hasFavicon && (width !== 1440 || localFixture || !homeMarketEval.market_verified
        || await page.evaluate(async (url) => {
          const image = new Image();
          image.src = url;
          return Promise.race([
            image.decode().then(() => image.naturalWidth > 0, () => false),
            new Promise((resolve) => setTimeout(() => resolve(false), 2600)),
          ]);
        }, metrics.faviconUrl));
      results.viewports[width] = {
        requested_url: stripQuery(baseUrl),
        url: actualHomeUrl,
        html_lang: metrics.htmlLang,
        expected_market: homeMarketEval.expected_market,
        actual_market: homeMarketEval.actual_market,
        market_verified: homeMarketEval.market_verified,
        verification_status: homeMarketEval.verification_status,
        verification_label: homeMarketEval.verification_label,
        status: homeStatus,
        password_gate: isPasswordGate,
        overflow: metrics.overflow,
        has_cjk: metrics.hasCjk,
        has_favicon: faviconLoaded,
        footer_contact_in_grid: metrics.footerHasContactInBlocks,
        footer_emails: metrics.footerEmails || [],
        contact_outside_footer: metrics.contactOutsideFooter,
        footer_powered_by: metrics.footerPoweredBy,
        payment_icons: metrics.paymentIcons,
        font_var_broken: metrics.fontVarBroken,
        lookbook_top_overlay: metrics.lookbookTopOverlay,
        lookbook_has_hole: metrics.lookbookHasHole,
        duplicate_section_images: metrics.duplicateSectionImages,
        placeholder: placeholderMatch ? placeholderMatch[0] : '',
        dead_hash_links: metrics.deadHashLinks,
        leaked_terms: leaked,
        broken_images: metrics.brokenImgs,
        title: metrics.title,
        h1: metrics.h1,
      };
      if (width === 1440) {
        footerPaymentIcons = metrics.paymentIcons;
        results.nav_links = metrics.nav.map(({ rawHref, ...item }) => ({ ...item, href: stripQuery(item.href) }));
        for (const p of metrics.productLinks) discoveredProductPaths.add(normalizePathname(p));
        for (const item of metrics.nav) {
          try {
            const u = new URL(item.href);
            if (u.origin === originUrl.origin && LOCALIZED_AUDIT_PATH_RE.test(u.pathname)) {
              discoveredNavPaths.add(normalizePathname(u.pathname));
            }
          } catch { /* ignore mailto/tel */ }
        }
        let mainColAdded = 0;
        for (const colPath of metrics.mainCollectionLinks) {
          const normCol = normalizePathname(colPath);
          if (!discoveredNavPaths.has(normCol) && LOCALIZED_AUDIT_PATH_RE.test(normCol)) {
            discoveredNavPaths.add(normCol);
            mainColAdded += 1;
            if (mainColAdded >= 8) break;
          }
        }
        const altSeen = new Set();
        for (const alt of metrics.alternateMarkets || []) {
          const prefix = extractMarketPrefix(alt.pathname);
          if (prefix === expectedMarketPrefix && new URL(alt.url).origin === originUrl.origin) continue;
          const cleanUrl = stripQuery(alt.url);
          const key = `${prefix}|${cleanUrl}`;
          if (altSeen.has(key)) continue;
          altSeen.add(key);
          results.detected_alternate_markets.push({
            market_prefix: prefix,
            url: cleanUrl,
            source: alt.source,
          });
        }
      }
      if (isPasswordGate) results.issues.push({ severity: 'P0', area: `home-${width}`, reason: '站点处于密码保护页，请传入 --password 参数解锁巡检' });
      if (!isPasswordGate && homeStatus === 200 && !homeMarketEval.market_verified) {
        results.issues.push({ severity: 'P1', area: `home-${width}`, reason: `${homeMarketEval.market_mismatch_reason}（实际打开：${actualHomeUrl}），已标为「未验证」` });
      }
      if (metrics.overflow) results.issues.push({ severity: 'P1', area: `home-${width}`, reason: '存在横向溢出' });
      if (width === 390 && !isPasswordGate && metrics.scrollHeight > 7600) {
        results.issues.push({
          severity: 'P2',
          area: 'home-390',
          reason: `手机端首页纵向过长（${metrics.scrollHeight}px，超 9 屏），请确认品类/卖点/对比/Lookbook 已启用移动端 2 列或横向滑动布局`,
        });
      }
      if (width === 390 && !isPasswordGate && metrics.smallMobileInputs > 0) {
        results.issues.push({
          severity: 'P2',
          area: 'home-390',
          reason: `手机端检测到 ${metrics.smallMobileInputs} 个输入框字号小于 16px，易触发 iOS Safari 自动放大，请设为 font-size: 16px`,
        });
      }
      if (metrics.brokenImgs.length) results.issues.push({ severity: 'P1', area: `home-${width}`, reason: `存在破图 (${metrics.brokenImgs.length})` });
      if (!allowCjk && metrics.hasCjk) results.issues.push({ severity: 'P1', area: `home-${width}`, reason: '非中文站点首页检测到中文残留字符' });
      if (placeholderMatch) results.issues.push({ severity: 'P1', area: `home-${width}`, reason: `发现模板占位词或默认残留：${placeholderMatch[0]}` });
      if (width === 1440 && metrics.deadHashLinks.length) results.issues.push({ severity: 'P1', area: 'navigation', reason: `页眉/页脚存在无效空链接 (#)：${metrics.deadHashLinks.slice(0, 5).join(', ')}` });
      if (width === 1440 && metrics.placeholderSocialLinks && metrics.placeholderSocialLinks.length) {
        results.issues.push({ severity: 'P1', area: 'footer-social', reason: `页脚/页眉社媒图标指向默认占位页或空主页：${metrics.placeholderSocialLinks.slice(0, 3).join(', ')}` });
      }
      if (width === 1440 && metrics.fakeUrgency) {
        results.issues.push({ severity: 'P1', area: 'conversion-widget', reason: `检测到易触发 GMC 虚假陈述的虚假紧迫感/倒计时/假购买弹窗文案：${metrics.fakeUrgency}` });
      }
      if (width === 1440 && metrics.contactOutsideFooter) results.issues.push({ severity: 'P1', area: 'footer', reason: '页脚经营主体与联系方式落在版权栏外部，应与页脚导航栏并列同排展示' });
      if (width === 1440 && !metrics.footerHasContactInBlocks) results.issues.push({ severity: 'P1', area: 'footer', reason: '页脚导航列区域未检测到公开联系方式（邮箱/电话/地址）' });
      if (width === 1440 && metrics.footerFontMismatch) results.issues.push({ severity: 'P1', area: 'footer', reason: '页脚各列标题或链接字体大小不一致，请使用原生 footer_columns 并统一页脚样式' });
      if (width === 1440 && metrics.footerPoweredBy) results.issues.push({ severity: 'P1', area: 'footer', reason: '页脚残留 Powered by Shopify 默认版权标识，请通过标准补丁清理' });
      if (width === 1440 && metrics.paymentIcons.length === 0) results.issues.push({ severity: 'P1', area: 'footer', reason: '页脚未渲染任何支付方式图标，请开启 payment_enable 并核对已确认支付方式' });
      if (width === 1440 && metrics.fontVarBroken) results.issues.push({ severity: 'P1', area: 'typography', reason: '检测到 CSS 字体变量失效（疑似 --font-heading-family 自引用循环），品牌字体未生效' });
      if (width === 1440 && !isPasswordGate && metrics.h1FontSize > 58) {
        results.issues.push({
          severity: 'P2',
          area: 'hero-typography',
          reason: `首页首屏 H1 标题字号过大（${metrics.h1FontSize}px），易折成 4 行巨字遮挡主视觉摄影，建议控制在 42–50px（2–3 行收口）`,
        });
      }
      if (width === 1440 && metrics.lookbookHasHole) results.issues.push({ severity: 'P1', area: 'lookbook', reason: 'Lookbook 网格存在明显空缺格，请核对 sf-sections.css 对应数量布局' });
      if (metrics.lookbookTopOverlay) results.issues.push({ severity: 'P1', area: `lookbook-${width}`, reason: 'Lookbook 卡片标题与按钮漂浮在图片顶部，未锚定在底部暗角区' });
      if (width === 1440 && metrics.singularPluralBug) results.issues.push({ severity: 'P2', area: 'category-grid', reason: '品类卡片角标存在单复数语法错误（1 items）' });
      if (width === 1440 && metrics.duplicateSectionImages.length) results.issues.push({ severity: 'P2', area: 'home-1440', reason: `首页多个模块重复使用了相同图片：${metrics.duplicateSectionImages.slice(0, 4).join('; ')}` });
      if (width === 1440 && !faviconLoaded) {
        results.issues.push({
          severity: localFixture ? 'P2' : 'P1',
          area: 'brand',
          reason: '浏览器 Favicon 缺失或图片无法加载，请核对主题里实际绑定的品牌图标',
        });
      }
      if (width === 1440 && !isPasswordGate && !localFixture && !metrics.hasHeaderLogo) {
        results.issues.push({
          severity: 'P1',
          area: 'brand-logo',
          reason: '页眉未检测到有效品牌 Logo 图片（或图片加载失败），请确认 config/settings_data.json 已统一写入品牌 Logo',
        });
      }
      if (width === 1440 && !isPasswordGate && !previewThemeId && !password && /\bnoindex\b/i.test(metrics.robotsMeta || '')) {
        results.issues.push({ severity: 'P0', area: 'seo-robots', reason: `首页检测到 meta robots="${metrics.robotsMeta}"（含 noindex），将阻断 Google 与 GMC 抓取` });
      }
      if (width === 1440 && !isPasswordGate && !originUrl.hostname.endsWith('.myshopify.com')
          && /\.myshopify\.com\b/i.test(metrics.canonicalHref || '')) {
        results.issues.push({ severity: 'P1', area: 'seo-canonical', reason: `主域名首页 canonical 错误指向测试域名（${metrics.canonicalHref}），请核对 Shopify Primary Domain 设置` });
      }
      if (leaked.length) results.issues.push({ severity: 'P0', area: `home-${width}`, reason: `疑似泄露后台注册主体或敏感词：${leaked.join(', ')}` });
    }

    let paymentPolicyMentionsCards = false;
    let paymentPolicyMentionsPayPal = false;
    let paymentPolicyChecked = false;

    const effectivePages = localFixture ? pages : [...new Set([...pages, ...LIVE_EXTENDED_AUDIT_PAGES])];
    const prefixedPages = effectivePages.map((p) => applyMarketPrefix(p, expectedMarketPrefix));
    const allPages = [...new Set([...prefixedPages, ...discoveredNavPaths])];
    const collectionHeadings = [];
    let checkedMobileCollection = false;
    let savedAboutShot = false;
    let savedPolicyShot = false;
    const corePolicyMatcher = /^\/(?:policies\/(?:shipping-policy|refund-policy|privacy-policy|terms-of-service|contact-information)|pages\/(?:shipping-policy|return-refund-policy|refund-policy|privacy-policy|terms-of-service|payment-policy))$/i;
    const aboutPageMatcher = /^\/pages\/(?:about(?:-us)?|a-propos|ueber-uns|uber-uns|o-nas|sobre-nosotros|chi-siamo|over-ons)$/i;
    const contactPageMatcher = /^\/pages\/(?:contact(?:-us)?|contactez-nous|kontakt|contacto|contatti)$/i;
    const faqPageMatcher = /^\/pages\/faq(?:s)?$/i;
    const paymentPageMatcher = /^\/pages\/payment(?:-policy)?$/i;
    const legalExtraMatcher = /^\/(?:policies\/legal-notice|pages\/(?:legal-notice|right-of-withdrawal|mentions-legales|impressum|widerrufsbelehrung|droit-de-retractation))$/i;
    for (const rel of allPages) {
      const target = withPreview(rel);
      const requestedUrl = stripQuery(target);
      try {
        await page.setViewportSize({ width: 1440, height: 1000 });
        const res = await page.goto(target, { waitUntil: 'domcontentloaded', timeout: 20000 });
        const status = res?.status() || 0;
        const actualUrlObj = new URL(page.url());
        const actualUrl = stripQuery(page.url());
        const isPasswordPage = actualUrlObj.pathname.includes('/password');
        const marketEval = evaluateMarketStatus({
          expectedOrigin: originUrl.origin,
          actualOrigin: actualUrlObj.origin,
          expectedPrefix: expectedMarketPrefix,
          actualPathname: actualUrlObj.pathname,
          status,
          passwordGate: isPasswordPage,
        });
        const canonicalPath = stripMarketPrefix(marketEval.market_verified ? actualUrlObj.pathname : rel);
        const isCollection = canonicalPath.startsWith('/collections/');
        const isCollectionAll = canonicalPath === '/collections/all';
        if (isCollection) await settleImages(page);
        const body = await page.evaluate(() => {
          const mainEl = document.querySelector('main') || document.body;
          const text = (mainEl.innerText || '').trim();
          const parseBg = (el) => {
            if (!el) return null;
            const raw = getComputedStyle(el).backgroundColor || '';
            const m = raw.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)/i);
            if (!m) return null;
            const alpha = m[4] === undefined ? 1 : parseFloat(m[4]);
            if (alpha < 0.1) return null;
            return [Number(m[1]), Number(m[2]), Number(m[3])];
          };
          const bgRgb = parseBg(document.querySelector('.shopify-policy__container'))
            || parseBg(mainEl)
            || parseBg(document.body)
            || [255, 255, 255];
          const [r, g, b] = bgRgb;
          const lin = (v) => {
            const s = v / 255;
            return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
          };
          const bgLuminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
          const bgSpread = Math.max(r, g, b) - Math.min(r, g, b);
          const bgRosyPink = (r - g > 10) && (r - b > 15);
          const productLinks = [...mainEl.querySelectorAll('a[href*="/products/"]')].map((a) => {
            try {
              const u = new URL(a.href);
              return u.origin === location.origin ? u.pathname : '';
            } catch {
              return '';
            }
          }).filter(Boolean);
          const emails = [...new Set((text.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g) || []).map((e) => e.toLowerCase()))];
          const cardSelector = '.card-wrapper, .grid__item .card, .product-card-wrapper';
          const visible = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
          const cardEls = [...mainEl.querySelectorAll(cardSelector)].filter((el) =>
            !el.parentElement?.closest(cardSelector) && visible(el) && el.querySelector('a[href*="/products/"]'));
          const onSaleCards = cardEls.filter((el) =>
            [...el.querySelectorAll('.price--on-sale, s.price-item--regular, del')].some(visible)).length;
          const articleLinkSet = new Set();
          for (const a of mainEl.querySelectorAll('a[href*="/blogs/"]')) {
            try {
              const u = new URL(a.href);
              if (u.origin !== location.origin) continue;
              const segs = u.pathname.replace(/\/{2,}/g, '/').replace(/\/$/, '').split('/').filter(Boolean);
              const blogIdx = segs.findIndex((s) => s.toLowerCase() === 'blogs');
              if (blogIdx >= 0 && segs.length === blogIdx + 3 && segs[blogIdx + 2].toLowerCase() !== 'tagged') {
                articleLinkSet.add(u.pathname.replace(/\/{2,}/g, '/').replace(/\/$/, ''));
              }
            } catch { /* ignore invalid blog link */ }
          }
          const articleLinks = [...articleLinkSet];
          return {
            title: document.title,
            htmlLang: (document.documentElement.getAttribute('lang') || '').trim(),
            h1: (mainEl.querySelector('h1')?.innerText || '').trim(),
            text,
            hasCjk: /[\u4e00-\u9fff\u3400-\u4dbf]/.test(text),
            detailsCount: mainEl.querySelectorAll('details').length,
            hasContactForm: Boolean(mainEl.querySelector('form[action*="/contact"]')),
            hasEntityBox: Boolean(mainEl.querySelector('.sf-entity-box')),
            hasEmail: emails.length > 0,
            emails,
            cardCount: cardEls.length,
            onSaleCards,
            hasFreeWebmail: /[^\s@]+@(?:gmail|yahoo|hotmail|outlook|live|qq|163|126|icloud)\.com\b/i.test(text),
            hasPoBox: /\bP\.?\s*O\.?\s*Box\b/i.test(text),
            hasPhone: /(?:\+?\d[\d\s().-]{6,}\d)/.test(text),
            hasDoublePeriod: /\b(?:Inc|Ltd|LLC|Corp|GmbH|SAS)\.\.(?!\.)/.test(text),
            hasBoilerplateBracket: /\[(?:insert|your|add|company|store|email|address|phone)[^\]]*\]/i.test(text),
            hasBannedClaim: /\b(?:miracle cure|100%\s+guaranteed\s+cure|clinically proven to cure)\b/i.test(text),
            bgRgb,
            bgLuminance: Number(bgLuminance.toFixed(3)),
            bgSpread,
            bgRosyPink,
            articleLinks,
            articleCount: articleLinks.length || mainEl.querySelectorAll('article, .article-card').length,
            hasHeaderLogo: [...document.querySelectorAll('header img[src]')].some((img) => img.complete && img.naturalWidth > 0),
            productLinks,
          };
        });
        let mobileOverflow = false;
        const isAbout = aboutPageMatcher.test(canonicalPath);
        const isCorePolicy = corePolicyMatcher.test(canonicalPath);
        const isContact = contactPageMatcher.test(canonicalPath);
        const isFaq = faqPageMatcher.test(canonicalPath);
        const isPayment = paymentPageMatcher.test(canonicalPath);
        const isTrustPage = isAbout || isCorePolicy || isContact || isFaq || isPayment || legalExtraMatcher.test(canonicalPath);
        let contentLayout = null;
        if (marketEval.market_verified && ((isCollection && !checkedMobileCollection) || isTrustPage)) {
          if (isCollection) checkedMobileCollection = true;
          const desktopLayout = isTrustPage ? await page.evaluate(inspectContentLayout) : null;
          await page.setViewportSize({ width: 390, height: 844 });
          const mobileLayout = await page.evaluate(inspectContentLayout);
          mobileOverflow = mobileLayout.overflow;
          if (desktopLayout) {
            contentLayout = { desktop: desktopLayout, mobile: mobileLayout };
            if (desktopLayout.overflow) {
              results.issues.push({ severity: 'P1', area: `${rel}-1440`, reason: '政策或信任页面桌面端（1440px）存在横向溢出' });
            }
            if (desktopLayout.nested || mobileLayout.nested) {
              results.issues.push({ severity: 'P1', area: rel, reason: '正文出现重复页面框架或多层可见边框。请将对应 Shopify 编辑器恢复为单层正文容器，并复验桌面与手机。' });
            }
          }
          if (mobileOverflow) results.issues.push({ severity: 'P1', area: `${rel}-390`, reason: '该页面手机端（390px）存在横向溢出' });
          await page.setViewportSize({ width: 1440, height: 1000 });
        }
        if (marketEval.market_verified && isAbout && !savedAboutShot) {
          savedAboutShot = true;
          await page.screenshot({ path: path.join(output, 'about-1440.png'), fullPage: true, timeout: 20000 }).catch(() => null);
        }
        if (marketEval.market_verified && isCorePolicy && !savedPolicyShot) {
          savedPolicyShot = true;
          await page.screenshot({ path: path.join(output, 'policy-1440.png'), fullPage: true, timeout: 20000 }).catch(() => null);
        }
        if (marketEval.market_verified && isCollectionAll) {
          for (const p of body.productLinks) discoveredProductPaths.add(normalizePathname(p));
          if (body.productLinks.length === 0) {
            results.issues.push({ severity: 'P1', area: rel, reason: '全部分类页未展示任何在售商品卡片' });
          }
          if (/^products$/i.test(body.h1)) {
            results.issues.push({ severity: 'P2', area: rel, reason: '全部分类页仍显示默认通用标题 "Products"，建议设置 collection_hero.heading_override' });
          }
          if (body.cardCount >= 4 && body.onSaleCards / body.cardCount >= 0.7) {
            const pct = Math.round((body.onSaleCards / body.cardCount) * 100);
            results.issues.push({ severity: 'P1', area: rel, reason: `全部分类页高达 ${pct}% 的商品（${body.onSaleCards}/${body.cardCount}）挂划线原价，易触发 GMC 虚假促销/虚假陈述拒审` });
          }
        } else if (marketEval.market_verified && isCollection && body.h1) {
          collectionHeadings.push({ path: rel, h1: body.h1 });
        }
        const leaked = checkForbidden(body.text);
        const placeholderMatch = body.text.match(placeholderRegex);
        results.pages.push({
          path: rel,
          requested_url: requestedUrl,
          url: actualUrl,
          expected_market: marketEval.expected_market,
          actual_market: marketEval.actual_market,
          market_verified: marketEval.market_verified,
          verification_status: marketEval.verification_status,
          verification_label: marketEval.verification_label,
          html_lang: body.htmlLang,
          status,
          title: body.title,
          h1: body.h1,
          has_cjk: body.hasCjk,
          details_count: body.detailsCount,
          has_contact_form: body.hasContactForm,
          has_entity_box: body.hasEntityBox,
          has_email: body.hasEmail,
          emails: body.emails || [],
          has_phone: body.hasPhone,
          bg_rgb: body.bgRgb,
          bg_luminance: body.bgLuminance,
          bg_spread: body.bgSpread,
          mobile_overflow: mobileOverflow,
          ...(contentLayout ? { content_layout: contentLayout } : {}),
          placeholder: placeholderMatch ? placeholderMatch[0] : '',
          leaked_terms: leaked,
          text_length: body.text.length,
          excerpt: body.text.slice(0, 400),
          ...(isCorePolicy || isFaq ? { policy_text: body.text } : {}),
        });
        if (status !== 200 || isPasswordPage) {
          results.issues.push({ severity: 'P1', area: rel, reason: `页面不可访问 HTTP ${status}` });
        } else if (!marketEval.market_verified) {
          results.issues.push({ severity: 'P1', area: rel, reason: `${marketEval.market_mismatch_reason}（实际打开：${actualUrl}），已标为「未验证」` });
        }
        if (marketEval.market_verified) {
          if (!allowCjk && body.hasCjk) results.issues.push({ severity: 'P1', area: rel, reason: '非中文站点页面检测到中文残留字符' });
          if (placeholderMatch) results.issues.push({ severity: 'P1', area: rel, reason: `页面残留模板占位词：${placeholderMatch[0]}` });
          if (body.hasBoilerplateBracket) results.issues.push({ severity: 'P1', area: rel, reason: '页面残留未替换的方括号模板占位符（如 [INSERT ...]）' });
          if (body.hasDoublePeriod) results.issues.push({ severity: 'P1', area: rel, reason: '页面正文存在公司名拼接双句点（如 Inc..），请清理标点' });
          if (body.hasBannedClaim) results.issues.push({ severity: 'P1', area: rel, reason: '页面存在易触发 GMC 拒审的夸大医疗或绝对承诺话术' });
          if (isTrustPage && (body.bgRosyPink || body.bgSpread > 22 || body.bgLuminance < 0.85)) {
            results.issues.push({ severity: 'P1', area: rel, reason: `信任/政策页阅读底色偏粉、偏暗或饱和度过高（rgb(${body.bgRgb.join(',')})），应保持纯白/极浅中性阅读底` });
          }
          if (isAbout) {
            const minAboutLen = localFixture ? 450 : 600;
            if (body.text.length < minAboutLen) results.issues.push({ severity: 'P1', area: rel, reason: `About Us 内容过于单薄（仅 ${body.text.length} 字符，建议 ≥ ${minAboutLen} 字符），不符合品牌官网与 GMC 信任标准` });
            if (!body.hasEmail || !body.hasPhone) results.issues.push({ severity: 'P1', area: rel, reason: 'About Us 缺少公开客服邮箱或电话，不符合 GMC 商家透明度要求' });
            if (!body.hasEntityBox && !/\b(?:address|adresse|anschrift|adres|dirección|indirizzo|street|st\.|dr\.|ave\.|rd\.|blvd|road|suite)\b/i.test(body.text)) {
              results.issues.push({ severity: 'P1', area: rel, reason: 'About Us 缺少经营主体商业地址信息，请补充完整经营主体披露块' });
            }
          }
          if (isCorePolicy) {
            const isContactPolicy = canonicalPath === '/policies/contact-information';
            const minPolicyLen = isContactPolicy ? 100 : (localFixture ? 350 : (isPayment ? 450 : 600));
            if (body.text.length < minPolicyLen) results.issues.push({ severity: 'P1', area: rel, reason: `政策页内容过于单薄（仅 ${body.text.length} 字符，最低标准 ${minPolicyLen} 字符），请使用新版 pages-draft 生成完整政策` });
            if (!body.hasEmail) results.issues.push({ severity: 'P1', area: rel, reason: '政策页缺少可核验的公开客服邮箱' });
            if (/contact details (?:provided|set out) below/i.test(body.text) && !body.hasEntityBox) {
              results.issues.push({ severity: 'P1', area: rel, reason: '政策页疑似残留 Shopify 默认模板悬空句（contact details provided below）且未附带经营主体联系信息块' });
            }
            if (/\bthe published policy (?:lists|does not list|states)\b/i.test(body.text)) {
              results.issues.push({ severity: 'P1', area: rel, reason: '政策页残留内部核对元描述（如 "The published policy lists..."），请替换为面向买家的正式条款' });
            }
            if (/^\/(?:pages\/shipping-policy|policies\/shipping-policy)$/i.test(canonicalPath)) {
              const hasDeliveryDays = /\b\d+\s*(?:[-–]\s*\d+\s*)?(?:business\s+|working\s+|calendar\s+)?(?:days?|jours?(?:\s+ouvr[ée]s)?|werktage[n]?|tage[n]?|dni(?:\s+roboczych)?|d[íi]as?(?:\s+laborables)?|giorni(?:\s+lavorativi)?|werkdagen|dagen)\b/i.test(body.text);
              if (!hasDeliveryDays) {
                results.issues.push({ severity: 'P1', area: rel, reason: '配送政策未写明具体的处理与运输工作日数字区间（如 1–2 / 4–7 business days），易触发 GMC 配送信息不符拒审' });
              }
            }
            if (/^\/(?:pages\/(?:return-refund-policy|refund-policy)|policies\/refund-policy)$/i.test(canonicalPath)) {
              const hasRefundDays = /(?:refund|remboursement|erstattung|zwrot|reembolso|rimborso|terugbetaling)[\s\S]{0,160}\b\d+\s*(?:[-–]\s*\d+\s*)?(?:business\s+|working\s+|calendar\s+)?(?:days?|jours?(?:\s+ouvr[ée]s)?|werktage[n]?|tage[n]?|dni(?:\s+roboczych)?|d[íi]as?(?:\s+laborables)?|giorni(?:\s+lavorativi)?|werkdagen|dagen)\b/i.test(body.text)
                || /\b\d+\s*(?:[-–]\s*\d+\s*)?(?:business\s+|working\s+|calendar\s+)?(?:days?|jours?(?:\s+ouvr[ée]s)?|werktage[n]?|tage[n]?|dni(?:\s+roboczych)?|d[íi]as?(?:\s+laborables)?|giorni(?:\s+lavorativi)?|werkdagen|dagen)\b[\s\S]{0,80}(?:refund|remboursement|erstattung|zwrot|reembolso|rimborso|terugbetaling)/i.test(body.text);
              if (!hasRefundDays) {
                results.issues.push({ severity: 'P1', area: rel, reason: '退货退款政策未写明审核通过后具体多少天内完成退款（如 5 business days），易触发 GMC 退货政策拒审' });
              }
              const hasRestocking = /(?:restocking\s*fee|frais\s+de\s+restockage|wiedereinlagerungsgeb[üu]hr|op[łl]ata\s+manipulacyjna|tarifa\s+de\s+reposici[óo]n|commissioni\s+di\s+riassortimento|herbevoorradingskosten)/i.test(body.text);
              if (!hasRestocking) {
                results.issues.push({ severity: 'P1', area: rel, reason: '退货退款政策缺少重新上架费说明（如 No restocking fee / $0），请使用新版 pages-draft 补齐' });
              }
            }
          }
          if (entityName && (isAbout || isCorePolicy || isContact)) {
            if (!body.text.toLowerCase().includes(entityName.toLowerCase())) {
              results.issues.push({ severity: 'P1', area: rel, reason: `页面未出现已确认的对外经营法定主体名称 "${entityName}"` });
            }
          }
          if (isTrustPage && body.hasFreeWebmail) {
            results.issues.push({ severity: 'P1', area: rel, reason: '检测到免费个人邮箱（如 gmail/qq/163/yahoo），易触发 GMC 虚假陈述拒审，请改用主域名企业邮箱' });
          }
          if ((isAbout || isContact) && body.hasPoBox) {
            results.issues.push({ severity: 'P1', area: rel, reason: '商业地址包含 P.O. Box（邮政信箱），易触发 GMC 实体地址核验失败，请填写真实街道地址' });
          }
          if (isFaq && body.detailsCount === 0) results.issues.push({ severity: 'P2', area: rel, reason: 'FAQ 页面未使用折叠手风琴样式（<details>），建议改为折叠式排版' });
          if (isContact && !body.hasContactForm) results.issues.push({ severity: 'P1', area: rel, reason: '联系页面未检测到原生联系表单（请确认页面模板已设为 contact）' });
          if (canonicalPath.startsWith('/blogs/')) {
            const blogParts = canonicalPath.split('/').filter(Boolean);
            const blogHandle = (blogParts[1] || '').toLowerCase();
            if (blogHandle === 'news' || blogHandle === 'journal') {
              results.issues.push({
                severity: 'P1',
                area: rel,
                reason: `博客 URL 仍使用旧路径 "${canonicalPath}"（handle="${blogHandle}"），请将 Shopify 博客 URL handle 修改为 "blog"（/blogs/blog）并同步顶部与页脚导航链接`,
              });
            }
            if (blogParts.length === 2) {
              if (/^(?:news|journal)$/i.test((body.h1 || '').trim())) {
                results.issues.push({
                  severity: 'P1',
                  area: rel,
                  reason: `博客列表页标题仍为旧名称 "${body.h1}"，英文站应设为 "Blog"（小语种使用对应本地化标题）`,
                });
              }
              for (const artLink of body.articleLinks || []) {
                discoveredArticlePaths.add(normalizePathname(artLink));
              }
              if (body.articleCount === 0) {
                results.issues.push({ severity: 'P1', area: rel, reason: '检测到空博客列表页（0 篇文章），系统应自动发布 3–5 篇目标市场语言高质量博文' });
              } else if (body.articleCount < 3) {
                results.issues.push({ severity: 'P2', area: rel, reason: `博客列表页当前仅 ${body.articleCount} 篇文章，建议自动补足至 3–5 篇目标市场语言实用指南博文` });
              }
            }
            const clicheMatch = body.text.match(aiClicheRegex);
            if (clicheMatch) {
              results.issues.push({ severity: 'P1', area: rel, reason: `博客内容检测到典型 AI 八股套话（"${clicheMatch[0]}"），请改写为结合真实商品规格的高价值实用指南` });
            }
          }
          if (canonicalPath === '/cart' && !localFixture && !body.hasHeaderLogo) {
            results.issues.push({ severity: 'P1', area: rel, reason: '购物车页页眉缺失品牌 Logo 图片，请核对全站 Logo 统一配置' });
          }
          if (isPayment) {
            paymentPolicyChecked = true;
            if (/\b(?:credit|debit|visa|mastercard|card|carte|kreditkarte|tarjeta|carta|creditcard)\b|信用卡|借记卡/i.test(body.text)) {
              paymentPolicyMentionsCards = true;
            }
            if (/\bpaypal\b|贝宝/i.test(body.text)) {
              paymentPolicyMentionsPayPal = true;
            }
          }
        }
        if (leaked.length) results.issues.push({ severity: 'P0', area: rel, reason: `页面泄露后台注册主体：${leaked.join(', ')}` });
      } catch (err) {
        results.pages.push({
          path: rel,
          requested_url: requestedUrl,
          url: requestedUrl,
          expected_market: expectedMarket,
          actual_market: 'unknown',
          market_verified: false,
          verification_status: 'unverified',
          verification_label: '未验证（加载失败）',
          status: 0,
          error: String(err.message || err),
        });
        results.issues.push({ severity: 'P1', area: rel, reason: '页面加载失败' });
      }
    }

    // 跨页一致性硬校验：核对 Online Store 独立政策页 (/pages/*) 与购物车/结账页引用的 Shopify 原生政策页 (/policies/*) 是否同步
    const verifiedPageLen = new Map();
    for (const p of results.pages) {
      if (p.market_verified && p.status === 200) {
        verifiedPageLen.set(stripMarketPrefix(p.path), Number(p.text_length || 0));
      }
    }
    const policySyncPairs = [
      ['/pages/shipping-policy', '/policies/shipping-policy', 'Shipping Policy'],
      ['/pages/return-refund-policy', '/policies/refund-policy', 'Return & Refund Policy'],
      ['/pages/privacy-policy', '/policies/privacy-policy', 'Privacy Policy'],
      ['/pages/terms-of-service', '/policies/terms-of-service', 'Terms of Service'],
    ];
    for (const [standalonePath, nativePath, label] of policySyncPairs) {
      const standaloneLen = verifiedPageLen.get(standalonePath);
      const nativeLen = verifiedPageLen.get(nativePath);
      const minRatio = localFixture ? 0.4 : 0.75;
      if (standaloneLen >= 400 && (nativeLen === undefined || nativeLen < Math.max(200, Math.round(standaloneLen * minRatio)))) {
        results.issues.push({
          severity: 'P1',
          area: nativePath,
          reason: `独立页 ${standalonePath}（${standaloneLen} 字符）与 Shopify 原生结账/购物车政策页 ${nativePath}（${nativeLen ?? 0} 字符）内容长度偏差过大或未同步，请立即将完整正文同步至 Settings → Policies（${label}）`,
        });
      }
    }

    if (collectionHeadings.length >= 2) {
      const uniqueH1s = new Set(collectionHeadings.map((c) => c.h1.toLowerCase()));
      if (uniqueH1s.size === 1) {
        results.issues.push({
          severity: 'P1',
          area: 'collections',
          reason: `多个不同商品分类页（${collectionHeadings.map((c) => c.path).join(', ')}）渲染了完全相同的 H1 标题 "${collectionHeadings[0].h1}"，请检查 sf-collection-hero.liquid`,
        });
      }
    }

    const cardIconSet = new Set(['visa', 'master', 'mastercard', 'american_express', 'discover', 'maestro', 'jcb', 'diners_club', 'unionpay']);
    const hasCardIcon = footerPaymentIcons.some((icon) => cardIconSet.has(icon));
    const hasPayPalIcon = footerPaymentIcons.some((icon) => icon.includes('paypal'));
    if ((expectCards || (paymentPolicyMentionsCards && !noCards && footerPaymentIcons.length > 0)) && !hasCardIcon) {
      results.issues.push({
        severity: 'P1',
        area: 'footer',
        reason: `店铺后台或付款政策支持信用卡/借记卡收款，但页脚仅显示 [${footerPaymentIcons.join(', ')}]，缺失 Visa/Mastercard 等信用卡图标`,
      });
    }
    if (expectPayPal && !hasPayPalIcon) {
      results.issues.push({
        severity: 'P1',
        area: 'footer',
        reason: `店铺后台已绑定 PayPal 收款，但页脚支付图标 [${footerPaymentIcons.join(', ')}] 缺失 PayPal 图标`,
      });
    }
    if (noCards && hasCardIcon) {
      results.issues.push({
        severity: 'P1',
        area: 'footer',
        reason: `店铺后台未开通信用卡/借记卡收款（仅确认非卡类方式），但页脚错误展示了信用卡图标 [${footerPaymentIcons.join(', ')}]，易触发 GMC 虚假陈述`,
      });
    }
    if (paymentPolicyChecked) {
      if (expectPayPal && !paymentPolicyMentionsPayPal) {
        results.issues.push({
          severity: 'P1',
          area: '/pages/payment-policy',
          reason: '店铺后台已绑定 PayPal 收款，但 Payment Policy 遗漏了 PayPal 说明，请与后台真实支付方式对齐',
        });
      }
      if (expectCards && !paymentPolicyMentionsCards) {
        results.issues.push({
          severity: 'P1',
          area: '/pages/payment-policy',
          reason: '店铺后台已开通信用卡/借记卡收款，但 Payment Policy 未列明对应卡组/信用卡收款说明',
        });
      }
      if (noCards && paymentPolicyMentionsCards) {
        results.issues.push({
          severity: 'P1',
          area: '/pages/payment-policy',
          reason: '店铺后台未开通信用卡/借记卡收款，但 Payment Policy 误写了信用卡/卡组字样，请更正为店铺真实支付方式',
        });
      }
    }

    // 深度抽查博客文章页（最多 5 篇：词数 ≥ 1,000、H2 结构、列表/表格、本店商品内链、去 AI 八股词、封面图、白底与 390px 溢出）
    const sampleArticles = [...discoveredArticlePaths].slice(0, 5);
    let savedArticleShot = false;
    for (let aIdx = 0; aIdx < sampleArticles.length; aIdx++) {
      const artPath = sampleArticles[aIdx];
      const target = withPreview(artPath);
      const requestedUrl = stripQuery(target);
      try {
        await page.setViewportSize({ width: 1440, height: 1000 });
        const res = await page.goto(target, { waitUntil: 'domcontentloaded', timeout: 20000 });
        await page.locator('body').waitFor();
        await settleImages(page);
        const status = res?.status() || 0;
        const actualUrlObj = new URL(page.url());
        const actualUrl = stripQuery(page.url());
        const isPasswordPage = actualUrlObj.pathname.includes('/password');
        const marketEval = evaluateMarketStatus({
          expectedOrigin: originUrl.origin,
          actualOrigin: actualUrlObj.origin,
          expectedPrefix: expectedMarketPrefix,
          actualPathname: actualUrlObj.pathname,
          status,
          passwordGate: isPasswordPage,
        });
        const info = await page.evaluate(() => {
          const mainEl = document.querySelector('main') || document.body;
          const contentEl = mainEl.querySelector('.article-template__content, article .rte, .article__content, article') || mainEl;
          const fullText = (mainEl.innerText || '').trim();
          const bodyText = (contentEl.innerText || '').trim();
          const h1 = (mainEl.querySelector('h1')?.innerText || '').trim();
          const h2Count = contentEl.querySelectorAll('h2').length;
          const listItems = contentEl.querySelectorAll('li').length;
          const tableCount = contentEl.querySelectorAll('table').length;
          const internalShopLinks = contentEl.querySelectorAll('a[href*="/products/"], a[href*="/collections/"]').length;
          const imgs = [...mainEl.querySelectorAll('img')];
          const brokenImgs = imgs.filter((i) => i.complete && i.naturalWidth === 0).map((i) => i.src);
          const hasImage = imgs.some((i) => i.complete && i.naturalWidth > 0);
          const parseBg = (el) => {
            if (!el) return null;
            const raw = getComputedStyle(el).backgroundColor || '';
            const m = raw.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)/i);
            if (!m) return null;
            const alpha = m[4] === undefined ? 1 : parseFloat(m[4]);
            if (alpha < 0.1) return null;
            return [Number(m[1]), Number(m[2]), Number(m[3])];
          };
          const bgRgb = parseBg(mainEl) || parseBg(document.body) || [255, 255, 255];
          const [r, g, b] = bgRgb;
          const lin = (v) => {
            const s = v / 255;
            return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
          };
          const bgLuminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
          const bgSpread = Math.max(r, g, b) - Math.min(r, g, b);
          const bgRosyPink = (r - g > 10) && (r - b > 15);
          return {
            title: document.title,
            htmlLang: (document.documentElement.getAttribute('lang') || '').trim(),
            h1,
            fullText,
            bodyText,
            h2Count,
            listItems,
            tableCount,
            internalShopLinks,
            brokenImgs,
            hasImage,
            hasCjk: /[\u4e00-\u9fff\u3400-\u4dbf]/.test(fullText),
            hasBoilerplateBracket: /\[(?:insert|your|add|company|store|email|address|phone)[^\]]*\]/i.test(fullText),
            hasBannedClaim: /\b(?:miracle cure|100%\s+guaranteed\s+cure|clinically proven to cure)\b/i.test(fullText),
            bgRgb,
            bgLuminance: Number(bgLuminance.toFixed(3)),
            bgSpread,
            bgRosyPink,
          };
        });
        let mobileOverflow = false;
        if (marketEval.market_verified && !savedArticleShot) {
          savedArticleShot = true;
          await page.screenshot({ path: path.join(output, 'article-1440.png'), fullPage: true, timeout: 20000 }).catch(() => null);
          await page.setViewportSize({ width: 390, height: 844 });
          mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
          if (mobileOverflow) results.issues.push({ severity: 'P1', area: `${artPath}-390`, reason: '博文页手机端（390px）存在横向溢出' });
          await page.setViewportSize({ width: 1440, height: 1000 });
        }
        const wordCount = allowCjk
          ? info.bodyText.replace(/\s+/g, '').length
          : (info.bodyText.match(/[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+(?:['’-][A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]+)*/g) || []).length;
        const lengthUnit = allowCjk ? 'chars' : 'words';
        const minLen = allowCjk ? 1500 : 1000;
        const leaked = checkForbidden(info.fullText);
        const placeholderMatch = info.fullText.match(placeholderRegex);
        const clicheMatch = info.fullText.match(aiClicheRegex);
        results.articles.push({
          path: artPath,
          requested_url: requestedUrl,
          url: actualUrl,
          expected_market: marketEval.expected_market,
          actual_market: marketEval.actual_market,
          market_verified: marketEval.market_verified,
          verification_status: marketEval.verification_status,
          verification_label: marketEval.verification_label,
          status,
          title: info.title,
          h1: info.h1,
          word_count: wordCount,
          length_unit: lengthUnit,
          h2_count: info.h2Count,
          list_items: info.listItems,
          table_count: info.tableCount,
          internal_shop_links: info.internalShopLinks,
          has_image: info.hasImage,
          broken_images: info.brokenImgs,
          ai_cliche: clicheMatch ? clicheMatch[0] : '',
          mobile_overflow: mobileOverflow,
        });
        if (status !== 200 || isPasswordPage) {
          results.issues.push({ severity: 'P1', area: artPath, reason: `博文页不可访问 HTTP ${status}` });
        } else if (!marketEval.market_verified) {
          results.issues.push({ severity: 'P1', area: artPath, reason: `博文页${marketEval.market_mismatch_reason}（实际打开：${actualUrl}），已标为「未验证」` });
        }
        if (marketEval.market_verified) {
          if (info.brokenImgs.length) results.issues.push({ severity: 'P1', area: artPath, reason: `博文页存在破图 (${info.brokenImgs.length})` });
          if (!allowCjk && info.hasCjk) results.issues.push({ severity: 'P1', area: artPath, reason: '非中文站点博文页检测到中文残留字符' });
          if (placeholderMatch) results.issues.push({ severity: 'P1', area: artPath, reason: `博文页残留模板占位词：${placeholderMatch[0]}` });
          if (info.hasBoilerplateBracket) results.issues.push({ severity: 'P1', area: artPath, reason: '博文页残留方括号模板占位符' });
          if (info.hasBannedClaim) results.issues.push({ severity: 'P1', area: artPath, reason: '博文页存在易触发 GMC 拒审的夸大医疗或绝对承诺话术' });
          if (info.bgRosyPink || info.bgSpread > 22 || info.bgLuminance < 0.85) {
            results.issues.push({ severity: 'P1', area: artPath, reason: `博文页阅读底色偏粉、偏暗或饱和度过高（rgb(${info.bgRgb.join(',')})），应保持纯白/极浅中性阅读底` });
          }
          if (wordCount < minLen) {
            const unitZh = allowCjk ? '字' : '词';
            results.issues.push({
              severity: 'P1',
              area: artPath,
              reason: `博文正文过短（仅 ${wordCount} ${unitZh}），未达到高价值长文最低标准（至少 ${minLen} ${unitZh}，推荐 1,000–2,000 词），请按 sf-pages 深度实操指南重写`,
            });
          }
          if (info.h2Count < 4) {
            results.issues.push({ severity: 'P1', area: artPath, reason: `博文仅含 ${info.h2Count} 个 <h2> 章节标题，高质量长文至少需要 4 个清晰章节` });
          }
          if (clicheMatch) {
            results.issues.push({ severity: 'P1', area: artPath, reason: `博文正文检测到典型 AI 八股套话（"${clicheMatch[0]}"），请改写为解决真实痛点的编辑级实用长文` });
          }
          if (info.listItems < 3 && info.tableCount === 0) {
            results.issues.push({ severity: 'P2', area: artPath, reason: '博文缺少实操要点列表或选购/规格对比表，建议补充清单与表格提升读者价值' });
          }
          if (info.internalShopLinks === 0) {
            results.issues.push({ severity: 'P2', area: artPath, reason: '博文正文未自然内链本店真实在售商品或系列（/products/ 或 /collections/）' });
          }
          if (!info.hasImage) {
            results.issues.push({ severity: 'P2', area: artPath, reason: '博文页未检测到可见封面图或配图，建议配 1 张 ImageGen 无字场景图' });
          }
        }
        if (leaked.length) results.issues.push({ severity: 'P0', area: artPath, reason: `博文页泄露后台注册主体或禁用词：${leaked.join(', ')}` });
      } catch (err) {
        results.articles.push({
          path: artPath,
          requested_url: requestedUrl,
          url: requestedUrl,
          expected_market: expectedMarket,
          actual_market: 'unknown',
          market_verified: false,
          verification_status: 'unverified',
          verification_label: '未验证（加载失败）',
          status: 0,
          error: String(err.message || err),
        });
        results.issues.push({ severity: 'P1', area: artPath, reason: '博文页加载失败' });
      }
    }

    // 抽查 1–2 个商品页（破图、中文残留、变体按钮中文、划线原价、Tab 详情结构、JSON-LD、市场一致性与 390px 手机端溢出）
    const sampleProducts = [...discoveredProductPaths].slice(0, 2);
    if (!localFixture && sampleProducts.length === 0) {
      results.issues.push({ severity: 'P1', area: 'products', reason: '此市场未从首页或导航找到商品详情页，无法验证购买入口' });
    }
    let savedProductShot = false;
    for (let pIdx = 0; pIdx < sampleProducts.length; pIdx++) {
      const prodPath = sampleProducts[pIdx];
      const target = withPreview(prodPath);
      const requestedUrl = stripQuery(target);
      try {
        await page.setViewportSize({ width: 1440, height: 1000 });
        const res = await page.goto(target, { waitUntil: 'domcontentloaded', timeout: 20000 });
        await page.locator('body').waitFor();
        await settleImages(page);
        const status = res?.status() || 0;
        const actualUrlObj = new URL(page.url());
        const actualUrl = stripQuery(page.url());
        const marketEval = evaluateMarketStatus({
          expectedOrigin: originUrl.origin,
          actualOrigin: actualUrlObj.origin,
          expectedPrefix: expectedMarketPrefix,
          actualPathname: actualUrlObj.pathname,
          status,
          passwordGate: actualUrlObj.pathname.includes('/password'),
        });
        const info = await page.evaluate(() => {
          const mainEl = document.querySelector('main') || document.body;
          const text = (mainEl.innerText || '').trim();
          const brokenImgs = [...mainEl.querySelectorAll('img')].filter((i) => i.complete && i.naturalWidth === 0).map((i) => i.src);
          const hasTabs = Boolean(mainEl.querySelector('.sf-pdp-tabs, [role="tablist"]'));
          const hasCompareAt = [...mainEl.querySelectorAll('.price__sale s.price-item--regular, .price--on-sale')]
            .some((el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true }));
          const addBtn = mainEl.querySelector('button[name="add"], .product-form__submit');
          const variantLabels = [...mainEl.querySelectorAll('.product-form__input label, .product-form__input legend')].map((el) => (el.innerText || '').trim());
          const variantHasCjk = variantLabels.some((lbl) => /[\u4e00-\u9fff\u3400-\u4dbf]/.test(lbl));
          const h1El = mainEl.querySelector('.product__title h1, h1');
          const h1Text = (h1El?.innerText || '').trim();
          const h1Style = h1El ? getComputedStyle(h1El) : null;
          const h1LineHeight = h1Style ? (parseFloat(h1Style.lineHeight) || parseFloat(h1Style.fontSize) * 1.25) : 0;
          const h1Lines = h1El && h1LineHeight ? Math.round(h1El.getBoundingClientRect().height / h1LineHeight) : 0;
          let ldProduct = null;
          for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
            try {
              const parsed = JSON.parse(script.textContent || '');
              const nodes = Array.isArray(parsed) ? parsed : (parsed?.['@graph'] || [parsed]);
              const isType = (node, type) => [].concat(node?.['@type'] ?? []).includes(type);
              const group = nodes.find((node) => isType(node, 'ProductGroup'));
              const prod = nodes.find((node) => isType(node, 'Product'))
                || [].concat(group?.hasVariant ?? []).find((node) => isType(node, 'Product'));
              if (prod) {
                const offersRaw = Array.isArray(prod.offers) ? prod.offers : (prod.offers ? [prod.offers] : []);
                const firstOffer = offersRaw[0] || {};
                const priceNum = Number(firstOffer.price ?? firstOffer.lowPrice ?? NaN);
                const brand = prod.brand || group?.brand;
                const brandVal = typeof brand === 'string' ? brand : String(brand?.name || '');
                const skuVal = String(prod.sku || firstOffer.sku || '');
                ldProduct = {
                  hasName: Boolean(prod.name || group?.name),
                  hasImage: Boolean(prod.image || group?.image),
                  brand: brandVal.trim(),
                  sku: skuVal.trim(),
                  price: Number.isFinite(priceNum) ? priceNum : null,
                  currency: String(firstOffer.priceCurrency || ''),
                  availability: String(firstOffer.availability || ''),
                };
                break;
              }
            } catch { /* ignore malformed non-product JSON-LD */ }
          }
          return {
            title: document.title,
            htmlLang: (document.documentElement.getAttribute('lang') || '').trim(),
            h1Text,
            h1Lines,
            textLength: text.length,
            hasCjk: /[\u4e00-\u9fff\u3400-\u4dbf]/.test(text),
            variantHasCjk,
            brokenImgs,
            hasTabs,
            hasCompareAt,
            ldProduct,
            addButtonDisabled: addBtn ? addBtn.disabled : true,
            text: text.slice(0, 4000),
          };
        });
        if (!savedProductShot && marketEval.market_verified) {
          await page.screenshot({ path: path.join(output, 'product-1440.png'), fullPage: true, timeout: 20000 }).catch(() => null);
        }
        const desktopContent = await page.evaluate(inspectContentLayout, { product: true });
        await page.setViewportSize({ width: 390, height: 844 });
        const mobileContent = await page.evaluate(inspectContentLayout, { product: true });
        const mobileOverflow = mobileContent.overflow;
        if (!savedProductShot && marketEval.market_verified) {
          savedProductShot = true;
          await page.screenshot({ path: path.join(output, 'product-390.png'), fullPage: true, timeout: 20000 }).catch(() => null);
        }
        const leaked = checkForbidden(info.text);
        results.products.push({
          path: prodPath,
          requested_url: requestedUrl,
          url: actualUrl,
          expected_market: marketEval.expected_market,
          actual_market: marketEval.actual_market,
          market_verified: marketEval.market_verified,
          verification_status: marketEval.verification_status,
          verification_label: marketEval.verification_label,
          html_lang: info.htmlLang,
          status,
          title: info.title,
          h1_text: info.h1Text,
          h1_lines: info.h1Lines,
          has_cjk: info.hasCjk,
          variant_has_cjk: info.variantHasCjk,
          mobile_overflow: mobileOverflow,
          has_tabs: info.hasTabs,
          has_compare_at_price: info.hasCompareAt,
          json_ld_product: info.ldProduct,
          broken_images: info.brokenImgs,
          add_button_disabled: info.addButtonDisabled,
        });
        if (status !== 200) {
          results.issues.push({ severity: 'P1', area: prodPath, reason: `商品页不可访问 HTTP ${status}` });
        } else if (!marketEval.market_verified) {
          results.issues.push({ severity: 'P1', area: prodPath, reason: `商品页${marketEval.market_mismatch_reason}（实际打开：${actualUrl}），已标为「未验证」` });
        }
        if (marketEval.market_verified) {
          if (info.brokenImgs.length) results.issues.push({ severity: 'P1', area: prodPath, reason: `商品页存在破图 (${info.brokenImgs.length})` });
          if (!allowCjk && info.hasCjk) results.issues.push({ severity: 'P1', area: prodPath, reason: '非中文站点商品页检测到中文残留字符' });
          if (!allowCjk && info.variantHasCjk) results.issues.push({ severity: 'P1', area: prodPath, reason: '商品页变体选项按钮存在未翻译的中文字符' });
          if (mobileOverflow) results.issues.push({ severity: 'P1', area: `${prodPath}-390`, reason: '商品页手机端（390px）存在横向溢出' });
          if (desktopContent.nested || mobileContent.nested) {
            results.issues.push({ severity: 'P1', area: prodPath, reason: '商品详情正文出现重复页面框架或多层可见边框' });
          }
          if (!info.ldProduct) {
            results.issues.push({ severity: 'P2', area: prodPath, reason: '商品页未检测到 Schema.org Product JSON-LD 结构化数据（建议保持 Dawn 原生 structured_data 以辅助 GMC 价格库存校验）' });
          } else {
            if (info.ldProduct.price === null || info.ldProduct.price <= 0) {
              results.issues.push({ severity: 'P1', area: prodPath, reason: `商品页 JSON-LD 售价无效或为 0（${info.ldProduct.price}），将触发 GMC 价格拒审` });
            }
            if (!info.ldProduct.currency || !info.ldProduct.availability) {
              results.issues.push({ severity: 'P1', area: prodPath, reason: '商品页 JSON-LD 缺少 priceCurrency 或 availability（InStock/OutOfStock），易导致 GMC 自动校验不匹配' });
            }
            if (info.ldProduct.brand && checkForbidden(info.ldProduct.brand).length) {
              results.issues.push({ severity: 'P0', area: prodPath, reason: `商品页 JSON-LD brand 字段残留禁用/旧店铺品牌名（${info.ldProduct.brand}），请立即更正商品 Vendor` });
            }
            if (!info.ldProduct.sku) {
              results.issues.push({ severity: 'P2', area: prodPath, reason: '商品页 JSON-LD 缺少 SKU，建议在 Shopify 商品 Inventory 中补齐规范唯一 SKU' });
            }
          }
          if (!info.hasTabs) results.issues.push({ severity: 'P2', area: prodPath, reason: '商品页下方未使用品牌级多 Tab 详情区（sf-product-tabs）' });
          if (info.h1Lines > 2 || (!allowCjk && info.h1Text.length > 58)) results.issues.push({ severity: 'P2', area: prodPath, reason: `站内商品标题偏长或桌面端折行超过 2 行（${info.h1Lines} 行 / ${info.h1Text.length} 字符），建议精简站内 title 并将关键词放入 seo_title` });
          if (info.hasCompareAt) results.issues.push({ severity: 'P2', area: prodPath, reason: '商品页存在划线原价，请核实是否具有真实历史销售依据以免触发 GMC 虚假促销' });
          const prodPlaceholder = info.text.match(placeholderRegex);
          if (prodPlaceholder) results.issues.push({ severity: 'P1', area: prodPath, reason: `商品页发现模板占位词或未解析标签残留：${prodPlaceholder[0]}` });
          if (bannedClaimRegex.test(info.text)) results.issues.push({ severity: 'P1', area: prodPath, reason: '商品页存在易触发 GMC 拒审的夸大医疗或绝对承诺话术' });
        }
        if (leaked.length) results.issues.push({ severity: 'P0', area: prodPath, reason: `商品页泄露后台注册主体：${leaked.join(', ')}` });
      } catch (err) {
        results.products.push({
          path: prodPath,
          requested_url: requestedUrl,
          url: requestedUrl,
          expected_market: expectedMarket,
          actual_market: 'unknown',
          market_verified: false,
          verification_status: 'unverified',
          verification_label: '未验证（加载失败）',
          status: 0,
          error: String(err.message || err),
        });
      }
    }

    const home1440 = results.viewports[1440] || {};
    const unverifiedPages = results.pages.filter((p) => p.verification_status !== 'verified');
    const unverifiedProducts = results.products.filter((p) => p.verification_status !== 'verified');
    results.actual_home_url = home1440.url || results.base_url;
    results.actual_home_market = home1440.actual_market || expectedMarket;
    results.home_html_lang = home1440.html_lang || '';
    results.market_summary = {
      expected_market: expectedMarket,
      actual_home_market: results.actual_home_market,
      actual_home_url: results.actual_home_url,
      home_verified: Boolean(home1440.market_verified && results.viewports[390]?.market_verified),
      pages_total: results.pages.length,
      pages_verified: results.pages.length - unverifiedPages.length,
      pages_unverified: unverifiedPages.length,
      products_total: results.products.length,
      products_verified: results.products.length - unverifiedProducts.length,
      products_unverified: unverifiedProducts.length,
      unverified_items: [
        ...(!home1440.market_verified ? [{ kind: 'home', path: normalizePathname(originUrl.pathname), requested_url: results.base_url, actual_url: results.actual_home_url, actual_market: results.actual_home_market, verification_label: home1440.verification_label || '未验证' }] : []),
        ...unverifiedPages.map((p) => ({ kind: 'page', path: p.path, requested_url: p.requested_url, actual_url: p.url, actual_market: p.actual_market, verification_label: p.verification_label })),
        ...unverifiedProducts.map((p) => ({ kind: 'product', path: p.path, requested_url: p.requested_url, actual_url: p.url, actual_market: p.actual_market, verification_label: p.verification_label })),
      ],
    };

    await writeFile(path.join(output, 'storefront-audit.json'), JSON.stringify(results, null, 2), { mode: 0o600 });
    await writeFile(path.join(output, 'storefront-audit.md'), renderAuditMarkdown(results), { mode: 0o600 });
    return results;
  } finally {
    await context.close();
  }
}

export async function readPublicPolicies(browser, urls, { localFixture = false } = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', acceptDownloads: false });
  try {
    const output = [];
    const pinned = new Set();
    const page = await context.newPage();
    for (const address of urls) {
      const target = new URL(address);
      if (!localFixture && !pinned.has(target.origin)) {
        await referencePin(target, { allowFakeIpFallback: true });
        pinned.add(target.origin);
      }
      const response = await page.goto(target.href, { waitUntil: 'domcontentloaded', timeout: 15000 });
      if (response?.status() !== 200 || stripQuery(page.url()).replace(/\/$/, '') !== target.href.replace(/\/$/, '')) {
        throw new Error('公开政策无法访问或重定向到了其他地址');
      }
      const body = await page.locator('main').innerText({ timeout: 5000 });
      if (!body.trim()) throw new Error('公开政策正文为空');
      output.push({ url: address, text: body.trim() });
    }
    return output;
  } finally {
    await context.close();
  }
}

export function inspectContentLayout({ product = false } = {}) {
  const main = document.querySelector('main') || document.body;
  const scope = product
    ? main.querySelector('.product__description, [data-product-description], .sf-pdp-tabs') || main
    : main;
  const shellClasses = new Set(['sf-doc', 'shopify-policy__body', 'shopify-policy__container', 'rte']);
  const shell = [...shellClasses].map((name) => `.${name}`).join(', ');
  const designedBlocks = '.sf-summary-card, .sf-faq-item, .sf-entity-box';
  const nestedDocument = Boolean(main.querySelector('main')) || [...scope.querySelectorAll(shell)].some((el) =>
    [...el.classList].some((name) => shellClasses.has(name)
      && el.parentElement?.closest(`.${CSS.escape(name)}`)));
  let decoratedDepth = 0;
  for (const paragraph of scope.querySelectorAll('p, li')) {
    if (!paragraph.getClientRects().length || paragraph.textContent.trim().length < 25
        || paragraph.closest(designedBlocks)) continue;
    let depth = 0;
    for (let box = paragraph.parentElement; box && scope.contains(box); box = box.parentElement) {
      if (!box.matches('div, section, article, aside') || box.getBoundingClientRect().width < 190) continue;
      const style = getComputedStyle(box);
      const framed = style.boxShadow !== 'none' || ['Top', 'Bottom', 'Left', 'Right'].some((side) =>
        parseFloat(style[`border${side}Width`]) > 0 && style[`border${side}Style`] !== 'none'
        && !['transparent', 'rgba(0, 0, 0, 0)'].includes(style[`border${side}Color`]));
      const coloredCard = parseFloat(style.borderTopLeftRadius) >= 5 && parseFloat(style.paddingLeft) >= 10
        && !['transparent', 'rgba(0, 0, 0, 0)', 'rgb(255, 255, 255)'].includes(style.backgroundColor);
      if (framed || coloredCard) depth += 1;
    }
    decoratedDepth = Math.max(decoratedDepth, depth);
  }
  return {
    overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    nested: nestedDocument || decoratedDepth >= 2,
    decorated_depth: decoratedDepth,
  };
}

export async function verifyProductVariants(browser, productUrl, output, { password = '', expectedVariantIds = [] } = {}) {
  await mkdir(output, { recursive: true, mode: 0o700 });
  const context = await browser.newContext({ serviceWorkers: 'block', acceptDownloads: false });
  try {
    const page = await context.newPage();
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(productUrl, { waitUntil: 'domcontentloaded', timeout: 24000 });
    if (password) {
      const pwdInput = page.locator('input[name="password"], input[type="password"]').first();
      const onPasswordPage = new URL(page.url()).pathname.includes('/password') || (await pwdInput.count()) > 0;
      if (onPasswordPage) {
        if (!(await pwdInput.isVisible().catch(() => false))) {
          const trigger = page.locator('summary.modal__toggle, .password-link, a[href*="LoginModal"], summary:has-text("password"), button:has-text("password")').first();
          if ((await trigger.count()) > 0) {
            await trigger.click().catch(() => null);
            await pwdInput.waitFor({ state: 'visible', timeout: 5000 }).catch(() => null);
          }
        }
        await pwdInput.fill(password);
        const submit = page.locator('button[type="submit"], input[type="submit"]').first();
        await Promise.all([
          page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 20000 }).catch(() => null),
          submit.count().then((n) => (n > 0 ? submit.click() : pwdInput.press('Enter'))),
        ]);
        if (!page.url().includes('/products/')) {
          await page.goto(productUrl, { waitUntil: 'domcontentloaded', timeout: 24000 });
        }
      }
    }
    await page.locator('body').waitFor();
    const productPage = new URL(page.url());
    if (!/(?:^|\/)products\/[^/]+\/?$/.test(productPage.pathname)) {
      throw new Error('未进入实际商品页，请复核店铺密码或商品链接');
    }
    const productJson = new URL(productPage);
    productJson.pathname = productJson.pathname.replace(/\/$/, '') + '.js';
    productJson.search = '';
    const inventory = await context.request.get(productJson.href, { timeout: 10000 })
      .then((response) => response.ok() ? response.json() : null).catch(() => null);
    const apiVariants = new Map((Array.isArray(inventory?.variants) ? inventory.variants : [])
      .filter((variant) => /^\d+$/.test(String(variant.id)))
      .map((variant) => [String(variant.id), variant]));
    const authoritativeIds = [...new Set(expectedVariantIds.map(String))];
    if (authoritativeIds.some((id) => !/^\d+$/.test(id))) throw new Error('Shopify 变体 ID 须为数字');
    const expected = authoritativeIds.length ? authoritativeIds : [...apiVariants.keys()];
    // Shopify's Ajax endpoint returns at most 250 variants. At that limit require the backend list.
    const inventoryVerified = authoritativeIds.length > 0 || (expected.length > 0 && expected.length < 250);
    const variantImage = '.product__media-item.is-active img';
    const fallbackImage = '[data-product-media] img, .product__media img';
    const readState = (target, label) => target.evaluate(({ optionLabel, imageSelector, fallbackSelector }) => {
      const main = document.querySelector('main') || document;
      const form = main.querySelector('form[action*="/cart/add"]:has([name="add"])')
        || main.querySelector('form[action*="/cart/add"]');
      const idInput = form?.querySelector('input[name="id"], select[name="id"]');
      const priceEl = [...main.querySelectorAll('.price-item--sale, .price-item--regular, [data-product-price]')]
        .find((element) => element.getClientRects().length && element.innerText.trim());
      const addButton = form?.querySelector('[name="add"], button[type="submit"]');
      const activeImg = main.querySelector(imageSelector) || main.querySelector(fallbackSelector);
      return {
        label: optionLabel,
        variant_id: (idInput?.value || '').trim(),
        url: window.location.href,
        title: (main.querySelector('h1')?.innerText || '').trim(),
        price: (priceEl?.innerText || '').trim(),
        purchasable: Boolean(addButton && !addButton.disabled && addButton.getAttribute('aria-disabled') !== 'true'
          && addButton.getClientRects().length),
        image_src: activeImg?.currentSrc || activeImg?.getAttribute('src') || '',
        image_ok: Boolean(activeImg && activeImg.complete && activeImg.naturalWidth > 0),
        has_cjk_options: [...main.querySelectorAll('variant-radios label, variant-selects label, variant-selects option, .product-form__input label')]
          .some((element) => /[\u4e00-\u9fff]/.test(element.textContent || '')),
      };
    }, { optionLabel: label, imageSelector: variantImage, fallbackSelector: fallbackImage });

    const variants = Array(expected.length);
    let next = 0;
    let rateLimited = false;
    async function checkVariants() {
      const tab = await context.newPage();
      try {
        while (next < expected.length && !rateLimited) {
          const index = next++;
          const id = expected[index];
          const url = new URL(productPage);
          url.searchParams.set('variant', id);
          try {
            const response = await tab.goto(url.href, { waitUntil: 'domcontentloaded', timeout: 12000 });
            if (response?.status() === 429) {
              rateLimited = true;
              variants[index] = { label: apiVariants.get(id)?.title || id, expected_variant_id: id,
                variant_id: '', rendered: false, image_ok: false, price: '', rate_limited: true };
              break;
            }
            if (!response?.ok() || new URL(tab.url()).pathname !== productPage.pathname
                || new URL(tab.url()).origin !== productPage.origin) throw new Error('未加载目标商品');
            await tab.waitForFunction(({ id, imageSelector, fallbackSelector }) => {
              const main = document.querySelector('main') || document;
              const input = main.querySelector('form[action*="/cart/add"]:has([name="add"]) [name="id"], form[action*="/cart/add"] [name="id"]');
              const image = main.querySelector(imageSelector) || main.querySelector(fallbackSelector);
              return input?.value === id && image?.complete;
            }, { id, imageSelector: variantImage, fallbackSelector: fallbackImage }, { timeout: 3500 }).catch(() => null);
            const apiVariant = apiVariants.get(id);
            const readback = await readState(tab, apiVariant?.title || id);
            const mediaFile = (src) => src ? new URL(src, productPage).pathname.split('/').pop() : '';
            const expectedImage = mediaFile(apiVariant?.featured_image?.src);
            variants[index] = { ...readback, expected_variant_id: id, rendered: readback.variant_id === id,
              variant_image_matches: !expectedImage || expectedImage === mediaFile(readback.image_src),
              availability_matches: typeof apiVariant?.available !== 'boolean' || readback.purchasable === apiVariant.available };
          } catch {
            variants[index] = { label: apiVariants.get(id)?.title || id, expected_variant_id: id,
              variant_id: '', rendered: false, image_ok: false, price: '' };
          }
        }
      } finally {
        await tab.close();
      }
    }
    await Promise.all(Array.from({ length: Math.min(2, expected.length) }, checkVariants));
    for (let i = 0; i < expected.length; i++) {
      if (!variants[i]) {
        const id = expected[i];
        variants[i] = { label: apiVariants.get(id)?.title || id, expected_variant_id: id,
          variant_id: '', rendered: false, image_ok: false, price: '', skipped_due_to_rate_limit: rateLimited };
      }
    }
    const missingVariantIds = variants.filter((variant) => !variant.rendered).map((variant) => variant.expected_variant_id);
    const coverageVerified = !rateLimited && inventoryVerified && missingVariantIds.length === 0;
    await page.screenshot({ path: path.join(output, 'product-1440.png'), fullPage: false, timeout: 15000 });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(output, 'product-390.png'), fullPage: false, timeout: 15000 });

    const report = {
      product_url: productUrl,
      checked_at: new Date().toISOString(),
      headless: true,
      rate_limited: rateLimited,
      expected_variant_count: expected.length,
      variant_count: variants.filter((variant) => variant.rendered).length,
      coverage_verified: coverageVerified,
      missing_variant_ids: missingVariantIds,
      all_images_ok: coverageVerified && variants.every((variant) => variant.image_ok),
      variant_images_consistent: coverageVerified && variants.every((variant) => variant.variant_image_matches),
      all_prices_visible: coverageVerified && variants.every((variant) => Boolean(variant.price)),
      availability_consistent: coverageVerified && variants.every((variant) => variant.availability_matches),
      any_cjk_options: variants.some((v) => v.has_cjk_options),
      variants,
    };
    await writeFile(path.join(output, 'variant-verification.json'), JSON.stringify(report, null, 2), { mode: 0o600 });
    const md = [
      '# 商品变体无头极速核验报告',
      '',
      `- 商品网址：${productUrl}`,
      `- 核验时间：${report.checked_at}（无头模式，零抢鼠标）`,
      `- 核验变体数：${report.variant_count}/${report.expected_variant_count}`,
      `- 覆盖完整：${report.coverage_verified ? '是' : '否，需使用完整后台变体 ID 继续核验'}`,
      `- 图片全部加载正常：${report.all_images_ok ? '是' : '否'}`,
      `- 变体名称残留中文：${report.any_cjk_options ? '是（需清洗）' : '无'}`,
      '',
      '| 选项 | Variant ID | 价格 | 可购 | 图片正常 |',
      '| --- | --- | --- | --- | --- |',
      ...variants.map((v) => `| ${v.label} | ${v.variant_id} | ${v.price} | ${v.purchasable ? '是' : '否'} | ${v.image_ok ? '是' : '否'} |`),
    ].join('\n');
    await writeFile(path.join(output, 'variant-verification.md'), md + '\n', { mode: 0o600 });
    return report;
  } finally {
    await context.close();
  }
}

function isMainEntry() {
  if (!process.argv[1]) return false;
  const resolved = pathToFileURL(path.resolve(process.argv[1])).href;
  return process.platform === 'win32'
    ? import.meta.url.toLowerCase() === resolved.toLowerCase()
    : import.meta.url === resolved;
}

if (isMainEntry()) {
  const argv = process.argv.slice(2);
  const [command, url, output] = argv;
  if (!['reference', 'audit', 'verify-variants'].includes(command) || !url || !output) {
    throw Error('用法 node scripts/browser.mjs <reference|audit|verify-variants> URL PRIVATE-DIR [--password 密码] [--forbidden 敏感词1,敏感词2] [--entity 法定主体名] [--expect-cards] [--allow-cjk]');
  }
  const flag = (name) => {
    const idx = argv.indexOf(name);
    return idx >= 0 && idx + 1 < argv.length ? argv[idx + 1] : '';
  };
  const password = flag('--password') || process.env.SHOPIFY_STORE_PASSWORD || '';
  const forbiddenTerms = flag('--forbidden').split(',').map((s) => s.trim()).filter(Boolean);
  const entityName = flag('--entity').trim();
  const allowCjk = argv.includes('--allow-cjk');
  const expectCards = argv.includes('--expect-cards');
  const expectPayPal = argv.includes('--expect-paypal');
  const noCards = argv.includes('--no-cards');
  // Validate target URL is public (prevents SSRF to 127.0.0.1/LAN).
  // CRITICAL: ONLY apply strict DNS blackhole (`MAP * ~NOTFOUND` + `--no-proxy-server`) for untrusted
  // external `reference` sites! Live Shopify `audit` & `verify-variants` MUST load `cdn.shopify.com`,
  // `fonts.shopifycdn.com`, checkout hosts, and honor macOS system proxy (Clash/Surge).
  const pin = await referencePin(new URL(url), { allowFakeIpFallback: command !== 'reference' });
  const browser = await chromium(command === 'reference' ? pin : null);
  try {
    if (command === 'reference') {
      const result = await captureReference(browser, url, output);
      console.log(`已采集 ${result.regions.length} 个布局区域。`);
    } else if (command === 'verify-variants') {
      const result = await verifyProductVariants(browser, url, output, { password, expectedVariantIds: flag('--variant-ids').split(',').filter(Boolean) });
      console.log(`已完成无头变体核验：共 ${result.variant_count} 个变体，图片正常=${result.all_images_ok}，中文残留=${result.any_cjk_options}。明细见 ${path.join(output, 'variant-verification.md')}`);
    } else {
      const result = await auditStorefront(browser, url, output, { password, forbiddenTerms, entityName, allowCjk, expectCards, expectPayPal, noCards });
      const ms = result.market_summary || {};
      console.log(
        `已完成站点巡检（目标市场：${result.expected_market}，首页实际：${result.actual_home_url} [${ms.home_verified ? '已验证' : '未验证'}]）：`
        + `页面 ${ms.pages_verified ?? 0}/${result.pages.length} 已验证（未验证 ${ms.pages_unverified ?? 0}），`
        + `商品页 ${ms.products_verified ?? 0}/${result.products.length} 已验证，发现 ${result.issues.length} 个问题。`
        + `明细见 ${path.join(output, 'storefront-audit.md')}`
      );
    }
  } finally {
    await browser.close();
  }
}
