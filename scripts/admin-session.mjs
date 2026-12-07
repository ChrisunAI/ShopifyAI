#!/usr/bin/env node
/**
 * ShopifyAI建站助手 — 独立隔离浏览器档案、常驻会话复用与无头静默工具（Mac mini M4 优化版）
 *
 * 核心设计（彻底根治：不主动弹登录、登录完立刻关窗丢登录态、反复触发 Shopify 验证码、抢鼠标）：
 * 1. 固定浏览器通道（Pin Channel）：优先使用本机真实 Google Chrome（channel: 'chrome'），并将选定通道与
 *    真实 User-Agent 记录到 `.session-meta.json`（零密钥/零 Cookies），确保可见登录与后台无头永远使用
 *    完全同一个 Chrome 内核与 macOS Keychain 加密密钥，绝不混用 Chromium 导致 Cookies 无法解密而掉登录！
 * 2. 真实引擎一致（反反复验证）：全程移除 `--enable-automation`、屏蔽 `navigator.webdriver`，无头模式强制使用
 *    Chrome `--headless=new` 并复用登录时的真实非 Headless User-Agent，杜绝 `HeadlessChrome` 指纹跳变触发验证。
 * 3. 登录稳态落盘（不秒关浏览器）：检测到登录成功后，等待 Shopify Polaris 后台主体加载、排除 2FA/验证挑战页、
 *    3 秒二次确认 URL 未弹回登录页，并等待磁盘 Cookie/Storage 刷新完成后才优雅退出。
 * 4. 主动弹出 `ensure` + 常驻后台会话 `daemon`：
 *    - `ensure <SHOP>`：先静默检查；若未登录或遇到 Shopify 验证码挑战，自动弹出可见 Chrome 窗口让员工登录 1 次。
 *    - `daemon-start <SHOP>`：在无头后台常驻 1 个本店铺专属 Chrome 实例（绑定 127.0.0.1），后续几十次
 *      商品/页面/政策/博文写入直接通过 CDP 复用同一会话，告别频繁冷启杀进程触发 Shopify 风控！
 * 5. 安全底线：绝不向磁盘、标准输出或报告打印 Cookies、密码、令牌或 KYC 信息。
 */
import { existsSync, lstatSync, readdirSync, statSync } from 'node:fs';
import { mkdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..');
const PRIVATE_ROOT = path.join(ROOT, 'stores-private');
const SHOP_RE = /^[a-z0-9][a-z0-9-]*\.myshopify\.com$/i;

function moduleSpecifier(entry) {
  if (!entry) return 'playwright';
  return /^file:\/\//i.test(entry) ? entry : pathToFileURL(path.resolve(entry)).href;
}

export function normalizeShop(shop) {
  let raw = String(shop || '').trim();
  if (/^https?:\/\//i.test(raw) || raw.includes('/')) {
    try {
      const parsed = new URL(/^https?:\/\//i.test(raw) ? raw : `https://${raw}`);
      const host = parsed.hostname.toLowerCase();
      if (host === 'admin.shopify.com') {
        const m = parsed.pathname.match(/^\/store\/([a-z0-9-]+)/i);
        if (m) raw = `${m[1].toLowerCase()}.myshopify.com`;
      } else {
        raw = host;
      }
    } catch {
      // fall through to validation error
    }
  }
  const clean = raw.trim().toLowerCase();
  if (!SHOP_RE.test(clean)) {
    throw new Error(`店铺域名必须为完整的 myshopify.com 格式（或 admin.shopify.com/store/<店铺> 网址），收到：${shop}`);
  }
  return clean;
}

export function storeHandle(shop) {
  return normalizeShop(shop).replace(/\.myshopify\.com$/i, '');
}

export function profileDirForShop(shop, privateRoot = PRIVATE_ROOT) {
  const clean = normalizeShop(shop);
  const directory = path.join(privateRoot, clean);
  const profile = path.join(directory, '.chrome-profile');
  if ([directory, profile].some((item) => lstatSync(item, { throwIfNoEntry: false })?.isSymbolicLink())) {
    throw new Error('店铺私有目录和 Chrome 档案不能链接到其他目录');
  }
  return profile;
}

export function sessionMetaPath(shop, privateRoot = PRIVATE_ROOT) {
  return path.join(profileDirForShop(shop, privateRoot), '.session-meta.json');
}

export function daemonMetaPath(shop, privateRoot = PRIVATE_ROOT) {
  return path.join(profileDirForShop(shop, privateRoot), '.daemon.json');
}

export function adminHomeUrl(shop) {
  return `https://admin.shopify.com/store/${storeHandle(shop)}`;
}

export function isShopifyChallengeUrl(rawUrl) {
  try {
    const parsed = new URL(String(rawUrl || ''));
    const host = parsed.hostname.toLowerCase();
    const pathname = parsed.pathname.toLowerCase();
    const full = `${host}${pathname}${parsed.search}`.toLowerCase();
    if (host.includes('accounts.shopify.com') || host.includes('accounts.google.com') || host.includes('appleid.apple.com')) return true;
    if (host === 'admin.shopify.com' && (pathname === '/' || pathname === '' || pathname === '/select' || pathname.startsWith('/store-selection'))) return true;
    if (pathname.includes('/challenge') || pathname.includes('/checkpoint')) return true;
    if (pathname.includes('/login') || pathname.includes('/lookup') || pathname.includes('/auth/')) return true;
    if (pathname.includes('/verify') && !pathname.includes('/settings/')) return true;
    if (full.includes('captcha') || full.includes('hcaptcha') || full.includes('turnstile')) return true;
    return false;
  } catch {
    return false;
  }
}

export function isRateLimitSignal({ status = 0, title = '', text = '', url = '' } = {}) {
  if (Number(status) === 429) return true;
  const combined = `${title || ''}\n${String(text || '').slice(0, 3000)}`;
  if (/\b(?:http\s*)?429\b|too many requests|rate limit(?:ed| exceeded)?|try again in a few minutes|请求过于频繁|访问频率过高/i.test(combined)) {
    return true;
  }
  try {
    const parsed = new URL(String(url || ''));
    if (/too[-_]?many[-_]?requests|rate[-_]?limit/i.test(`${parsed.pathname}${parsed.search}`)) return true;
  } catch { /* ignore invalid URL */ }
  return false;
}

function rateLimitHint(shop) {
  return `检测到 Shopify 返回 HTTP 429（临时请求限流），已立即停止自动重试并保留 ${shop} 当前独立档案。请等待 2–5 分钟后再继续，切勿反复刷新触发更长冷却（此状态仅说明 Shopify 临时限制自动化请求，不能据此判定账号或网络异常）。`;
}

export function buildInteractiveBrowserArgs(profileDir, port, targetUrl, { platform = process.platform } = {}) {
  // Launch clean native Chrome/Edge with ZERO Playwright automation flags and ZERO
  // unsupported-flag warning banners (no --enable-automation, no --disable-blink-features,
  // no --disable-infobars, no --unsafely-disable-devtools-self-xss-warnings).
  const args = [
    `--user-data-dir=${profileDir}`,
    '--remote-debugging-address=127.0.0.1',
    `--remote-debugging-port=${port}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--window-size=1440,960',
  ];
  if (platform === 'darwin' || platform === 'linux') {
    args.push('--password-store=basic', '--use-mock-keychain', '--disable-sync');
  }
  if (targetUrl) args.push(targetUrl);
  return args;
}

function hasCookieStoreFiles(profileDir) {
  const candidates = [
    path.join(profileDir, 'Default', 'Network', 'Cookies'),
    path.join(profileDir, 'Default', 'Cookies'),
    path.join(profileDir, 'Profile 1', 'Network', 'Cookies'),
    path.join(profileDir, 'Profile 1', 'Cookies'),
  ];
  return candidates.some((file) => {
    try {
      return existsSync(file) && statSync(file).size > 0;
    } catch {
      return false;
    }
  });
}

export async function hasSavedProfileSession(shop, privateRoot = PRIVATE_ROOT) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  // 1. Live daemon already running for this store -> reuse silently
  try {
    const raw = await readFile(daemonMetaPath(cleanShop, privateRoot), 'utf-8');
    const info = JSON.parse(raw);
    if (info.port && info.shop_domain === cleanShop && processAlive(info.pid)) {
      const fp = await daemonFingerprint(info.port, 1000).catch(() => '');
      if (fp && (!info.endpoint_sha256 || fp === info.endpoint_sha256)) return true;
    }
  } catch { /* no live daemon */ }
  if (!existsSync(profileDir)) return false;
  const meta = await readSessionMeta(cleanShop, privateRoot);
  if (meta.session_settled === false) return false;
  if (meta.session_settled === true) return hasCookieStoreFiles(profileDir);
  // Legacy profile (created before `session_settled` was tracked):
  // Only treat as saved if Chrome Cookies exist AND last recorded status was NOT logged_in=false.
  if (!hasCookieStoreFiles(profileDir)) return false;
  try {
    const statusRaw = await readFile(path.join(privateRoot, cleanShop, 'evidence', 'admin-session-status.json'), 'utf-8');
    const lastStatus = JSON.parse(statusRaw);
    if (lastStatus && lastStatus.logged_in === false) return false;
  } catch { /* no status evidence yet */ }
  return Boolean(meta.user_agent || meta.channel);
}

export function detectWrongStoreInAdminUrl(rawUrl, expectedShop) {
  try {
    const parsed = new URL(String(rawUrl || ''));
    const host = parsed.hostname.toLowerCase();
    const pathname = parsed.pathname.toLowerCase();
    const expectedHandle = storeHandle(expectedShop);
    if (host === 'admin.shopify.com') {
      const m = pathname.match(/^\/store\/([a-z0-9-]+)/i);
      if (m && m[1].toLowerCase() !== expectedHandle) {
        return { wrongStore: true, actualHandle: m[1].toLowerCase(), expectedHandle };
      }
    } else if (host.endsWith('.myshopify.com') && host !== normalizeShop(expectedShop)) {
      return { wrongStore: true, actualHandle: host.replace(/\.myshopify\.com$/i, ''), expectedHandle };
    }
    return { wrongStore: false, actualHandle: '', expectedHandle };
  } catch {
    return { wrongStore: false, actualHandle: '', expectedHandle: storeHandle(expectedShop) };
  }
}

function requireExpectedStore(url, shop) {
  const wrong = detectWrongStoreInAdminUrl(url, shop);
  if (wrong.wrongStore) {
    throw new Error(`已停止 Shopify 操作。任务店铺是 ${shop}，当前后台是 ${wrong.actualHandle}.myshopify.com。`);
  }
}

function safeStatusUrl(url) {
  try {
    const parsed = new URL(url);
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return '';
  }
}

export function isAdminLoggedInUrl(rawUrl, shop) {
  try {
    const parsed = new URL(String(rawUrl || ''));
    if (isShopifyChallengeUrl(rawUrl)) return false;
    const host = parsed.hostname.toLowerCase();
    const pathname = parsed.pathname.toLowerCase();
    const handle = storeHandle(shop);
    if (host === 'admin.shopify.com' && (pathname === `/store/${handle}` || pathname.startsWith(`/store/${handle}/`))) return true;
    if (host === normalizeShop(shop) && pathname.startsWith('/admin')) return true;
    return false;
  } catch {
    return false;
  }
}

export function cleanHeadlessUserAgent(ua) {
  const text = String(ua || '').trim();
  if (!text) return '';
  return text.replace(/HeadlessChrome\//gi, 'Chrome/');
}

export function detectSystemBrowserPath(channel = '') {
  if (process.platform === 'darwin') {
    const macCandidates = [
      { channel: 'chrome', executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' },
      { channel: 'msedge', executablePath: '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge' },
    ];
    for (const c of macCandidates) {
      if ((!channel || channel === c.channel) && existsSync(c.executablePath)) return c;
    }
  } else if (process.platform === 'win32') {
    const bases = [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)'], process.env.LOCALAPPDATA].filter(Boolean);
    for (const base of bases) {
      const chromeExe = path.join(base, 'Google', 'Chrome', 'Application', 'chrome.exe');
      if ((!channel || channel === 'chrome') && existsSync(chromeExe)) return { channel: 'chrome', executablePath: chromeExe };
    }
    for (const base of bases) {
      const edgeExe = path.join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe');
      if ((!channel || channel === 'msedge') && existsSync(edgeExe)) return { channel: 'msedge', executablePath: edgeExe };
    }
  }
  return { channel: '', executablePath: '' };
}

async function readSessionMeta(shop, privateRoot = PRIVATE_ROOT) {
  try {
    const raw = await readFile(sessionMetaPath(shop, privateRoot), 'utf-8');
    return JSON.parse(raw);
  } catch {
    return {};
  }
}

async function writeSessionMeta(shop, patch, privateRoot = PRIVATE_ROOT) {
  const prev = await readSessionMeta(shop, privateRoot);
  const next = {
    ...prev,
    ...patch,
    updated_at: new Date().toISOString(),
  };
  await mkdir(profileDirForShop(shop, privateRoot), { recursive: true, mode: 0o700 });
  await writeFile(sessionMetaPath(shop, privateRoot), JSON.stringify(next, null, 2), { mode: 0o600 });
  return next;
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
  if (explicit) {
    return import(moduleSpecifier(explicit));
  }
  const localPw = path.join(ROOT, 'node_modules', 'playwright', 'index.mjs');
  if (existsSync(localPw)) {
    return import(pathToFileURL(localPw).href);
  }
  const localCore = path.join(ROOT, 'node_modules', 'playwright-core', 'index.mjs');
  if (existsSync(localCore)) {
    return import(pathToFileURL(localCore).href);
  }
  const npxEntry = findNpxPlaywrightEntry();
  if (npxEntry) {
    return import(pathToFileURL(npxEntry).href);
  }
  return import('playwright');
}

async function detectPageChallenge(page, httpStatus = 0) {
  try {
    const url = page.url();
    const signal = await page.evaluate(() => {
      const title = document.title || '';
      const text = (document.body?.innerText || '').slice(0, 3000);
      const low = `${title}\n${text}`.toLowerCase();
      const hasCaptcha = [...document.querySelectorAll(
        'iframe[src*="hcaptcha"], iframe[src*="turnstile"], iframe[src*="recaptcha"], #captcha, [data-hcaptcha-widget-id]'
      )].some((node) => node.getClientRects().length > 0 && node.getBoundingClientRect().height > 30
        && getComputedStyle(node).visibility !== 'hidden');
      const hasVerifyPrompt = /verify you are human|are you human|enter the authentication code|confirm it'?s you|输入验证码|安全验证|身份验证/.test(low);
      const hasSoftAuthPrompt = /two-step authentication|security check/.test(low);
      const hasAdminShell = Boolean(
        document.querySelector('#AppFrameMain, [data-polaris-top-bar], nav[aria-label], main [class*="Polaris"]')
      );
      return { title, text, hasCaptcha, hasVerifyPrompt, hasSoftAuthPrompt, hasAdminShell };
    });
    if (isRateLimitSignal({ status: httpStatus, title: signal.title, text: signal.text, url })) {
      return { challenged: false, rateLimited: true, reason: 'http_429', hasAdminShell: false };
    }
    if (isShopifyChallengeUrl(url)) return { challenged: true, rateLimited: false, reason: 'auth_or_challenge_url', hasAdminShell: false };
    if (signal.hasCaptcha || signal.hasVerifyPrompt || (signal.hasSoftAuthPrompt && !signal.hasAdminShell)) {
      return { challenged: true, rateLimited: false, reason: signal.hasCaptcha ? 'captcha' : 'verification_prompt', hasAdminShell: signal.hasAdminShell };
    }
    return { challenged: false, rateLimited: false, hasAdminShell: signal.hasAdminShell };
  } catch {
    const url = page.url();
    if (Number(httpStatus) === 429) return { challenged: false, rateLimited: true, reason: 'http_429', hasAdminShell: false };
    if (isShopifyChallengeUrl(url)) return { challenged: true, rateLimited: false, reason: 'auth_or_challenge_url', hasAdminShell: false };
    return { challenged: false, rateLimited: false, hasAdminShell: false };
  }
}

function attachRateLimitTracker(page) {
  let saw429 = false;
  const onResponse = (res) => {
    try {
      if (res.status() === 429) {
        const req = res.request();
        if (req.isNavigationRequest() || req.resourceType() === 'document') {
          saw429 = true;
        }
      }
    } catch { /* ignore */ }
  };
  page.on('response', onResponse);
  return {
    saw429: () => saw429,
    detach: () => page.off('response', onResponse),
  };
}

async function applyStealth(context) {
  await context.addInitScript(() => {
    try {
      Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
    } catch { /* ignore */ }
  }).catch(() => null);
}

/**
 * Resolve channel order with strict pinning:
 * 1. Previously pinned channel saved in `.session-meta.json` (preserves cookie compatibility)
 * 2. Explicit FACTORY_CHROME_CHANNEL env var for a new profile
 * 3. Locally installed Google Chrome (`chrome`) -> Microsoft Edge (`msedge`) -> bundled Chromium (`''`)
 */
export async function resolveChannelOrder(shop, privateRoot = PRIVATE_ROOT) {
  const order = [];
  const push = (ch) => {
    if (ch !== undefined && ch !== null && !order.includes(ch)) order.push(ch);
  };
  const meta = await readSessionMeta(shop, privateRoot);
  if (typeof meta.channel === 'string' && meta.channel) {
    return [meta.channel === 'chromium' ? '' : meta.channel];
  }
  const explicit = (process.env.FACTORY_CHROME_CHANNEL || '').trim();
  if (explicit) push(explicit);
  const sysBrowser = detectSystemBrowserPath();
  if (sysBrowser.channel) push(sysBrowser.channel);
  push('chrome');
  push('msedge');
  push(''); // Bundled Playwright Chromium as last resort
  return order;
}

function isProfileHeldByChrome(profileDir) {
  if (process.platform === 'win32') {
    const lockFile = path.join(profileDir, 'lockfile');
    if (!existsSync(lockFile)) return false;
    try {
      const res = spawnSync(
        'powershell.exe',
        ['-NoProfile', '-NonInteractive', '-Command',
          `try { $f = [IO.File]::Open('${lockFile.replace(/'/g, "''")}', 'Open', 'ReadWrite', 'None'); $f.Close(); exit 0 } catch { exit 1 }`],
        { encoding: 'utf-8', timeout: 2500, windowsHide: true },
      );
      return res.status !== 0;
    } catch {
      return true;
    }
  }
  if (process.platform !== 'darwin' && process.platform !== 'linux') return false;
  try {
    // Use `ps -ax` + exact literal substring check instead of regex `pgrep -f` so macOS paths
    // containing spaces, brackets, parentheses, or Chinese characters match 100% accurately.
    const needle = `--user-data-dir=${profileDir}`;
    const res = spawnSync('ps', ['-ax', '-o', 'pid=,command='], { encoding: 'utf-8', timeout: 2500 });
    if (res.status !== 0) return false;
    for (const rawLine of String(res.stdout || '').split('\n')) {
      const line = rawLine.trim();
      if (!line) continue;
      const spaceIdx = line.search(/\s/);
      if (spaceIdx <= 0) continue;
      const pid = Number(line.slice(0, spaceIdx));
      if (!Number.isSafeInteger(pid) || pid === process.pid) continue;
      const cmd = line.slice(spaceIdx + 1);
      const pos = cmd.indexOf(needle);
      if (pos >= 0) {
        const before = pos === 0 ? ' ' : cmd[pos - 1];
        const after = pos + needle.length >= cmd.length ? '' : cmd[pos + needle.length];
        if (/\s/.test(before) && (after === '' || /\s/.test(after))) {
          return true;
        }
      }
    }
    return false;
  } catch {
    return false;
  }
}

export async function cleanupStaleProfileLocks(profileDir) {
  // On macOS/Linux/Windows, an unexpected reboot or Chrome crash can leave lock files behind
  // and block future launches. Only remove lock files if NO Chrome process uses this profileDir.
  if (isProfileHeldByChrome(profileDir)) return false;
  let removed = false;
  for (const name of ['SingletonLock', 'SingletonSocket', 'SingletonCookie', 'lockfile']) {
    const target = path.join(profileDir, name);
    if (lstatSync(target, { throwIfNoEntry: false })) {
      await rm(target, { force: true }).catch(() => null);
      removed = true;
    }
  }
  return removed;
}

async function waitForProfileUnlock(profileDir, maxMs = 5000) {
  const deadline = Date.now() + maxMs;
  const hasLockFile = () => Boolean(
    lstatSync(path.join(profileDir, 'SingletonLock'), { throwIfNoEntry: false })
    || (process.platform === 'win32' && lstatSync(path.join(profileDir, 'lockfile'), { throwIfNoEntry: false })),
  );
  while (Date.now() < deadline) {
    if (!hasLockFile() && !isProfileHeldByChrome(profileDir)) {
      return true;
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  await cleanupStaleProfileLocks(profileDir);
  return !hasLockFile() && !isProfileHeldByChrome(profileDir);
}

export async function launchPersistentAdmin(shop, { headless = true, privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  await mkdir(profileDir, { recursive: true, mode: 0o700 });
  await cleanupStaleProfileLocks(profileDir);
  const playwright = await resolvePlaywright();
  const meta = await readSessionMeta(cleanShop, privateRoot);
  const savedUa = cleanHeadlessUserAgent(meta.user_agent || '');
  const channels = await resolveChannelOrder(cleanShop, privateRoot);

  let lastErr = null;
  for (const ch of channels) {
    const args = [
      '--no-first-run',
      '--no-default-browser-check',
    ];
    // Only apply AutomationControlled suppression in headless mode; visible fallback avoids Chrome warning flags.
    if (headless) {
      args.unshift('--disable-blink-features=AutomationControlled');
    }
    // Use real Chrome engine in headless mode (--headless=new) instead of old HeadlessShell
    // so cookies, Safe Storage Keychain, WebGL & TLS fingerprints remain 100% consistent.
    if (headless && (ch === 'chrome' || ch === 'msedge')) {
      args.push('--headless=new');
    }
    const opts = {
      headless: Boolean(headless),
      viewport: { width: 1440, height: 960 },
      acceptDownloads: false,
      ignoreDefaultArgs: ['--enable-automation'],
      args,
    };
    if (ch) opts.channel = ch;
    if (savedUa) opts.userAgent = savedUa;
    try {
      const context = await playwright.chromium.launchPersistentContext(profileDir, opts);
      await applyStealth(context);
      // Pin chosen channel (never store cookies/secrets) so future calls use identical binary & Keychain key
      const chosenChannel = ch || 'chromium';
      if (chosenChannel !== meta.channel) {
        await writeSessionMeta(cleanShop, { channel: chosenChannel }, privateRoot);
      }
      return context;
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr || new Error('无法启动本店铺独立 Chrome 档案，请确认已安装 Google Chrome 或 Playwright');
}

async function daemonFingerprint(port, timeout = 1500) {
  const response = await fetch(`http://127.0.0.1:${port}/json/version`, { signal: AbortSignal.timeout(timeout) });
  if (!response.ok) return '';
  const { webSocketDebuggerUrl } = await response.json();
  return typeof webSocketDebuggerUrl === 'string' ? createHash('sha256').update(webSocketDebuggerUrl).digest('hex') : '';
}

async function pruneStaleBlankDaemonTabs(context) {
  try {
    const pages = context.pages();
    if (pages.length <= 4) return;
    // Keep at least 1 anchor tab alive so Chrome stays running; close leaked blank/error tabs only.
    const disposable = pages.filter((p) => {
      const url = String(p.url() || '');
      return url === 'about:blank' || url === '' || url.startsWith('chrome-error://');
    });
    const toClose = disposable.length === pages.length ? disposable.slice(1) : disposable;
    for (const p of toClose) {
      await p.close().catch(() => null);
    }
  } catch { /* best-effort cleanup */ }
}

async function tryConnectDaemon(shop, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const metaFile = daemonMetaPath(cleanShop, privateRoot);
  let info = null;
  try {
    const raw = await readFile(metaFile, 'utf-8');
    info = JSON.parse(raw);
    if (!info.port || info.shop_domain !== cleanShop || !processAlive(info.pid)) return null;
    const fingerprint = await daemonFingerprint(info.port);
    if (!fingerprint || (info.endpoint_sha256 && fingerprint !== info.endpoint_sha256)) {
      // Zombie/wedged daemon after macOS sleep/wake: clean it up gracefully so caller starts a fresh one
      if (isProfileHeldByChrome(profileDirForShop(cleanShop, privateRoot))) {
        await closeChromeGracefully(info.port, info.pid).catch(() => null);
      }
      await rm(metaFile, { force: true }).catch(() => null);
      return null;
    }
    const playwright = await resolvePlaywright();
    const browser = await playwright.chromium.connectOverCDP(`http://127.0.0.1:${info.port}`, { timeout: 6000 });
    const context = browser.contexts()[0];
    if (!context) {
      await browser.close();
      return null;
    }
    await pruneStaleBlankDaemonTabs(context);
    await applyStealth(context);
    // Touch activity timestamp so multi-store reaper knows this daemon is actively in use
    const updated = { ...info, last_activity_at: new Date().toISOString() };
    await writeFile(metaFile, JSON.stringify(updated, null, 2), { mode: 0o600 }).catch(() => null);
    return { browser, context, viaDaemon: true, port: info.port, cdpUrl: `http://127.0.0.1:${info.port}` };
  } catch {
    // If the daemon PID is still alive but CDP connection froze (e.g. post-sleep wedged Chrome),
    // shut it down gracefully so the caller doesn't stay stuck on a dead socket.
    if (info && info.shop_domain === cleanShop && processAlive(info.pid)
        && isProfileHeldByChrome(profileDirForShop(cleanShop, privateRoot))) {
      await closeChromeGracefully(info.port, info.pid).catch(() => null);
      await rm(metaFile, { force: true }).catch(() => null);
    }
    return null;
  }
}

async function openAdminContext(shop, { headless = true, privateRoot = PRIVATE_ROOT, startupLocked = false } = {}) {
  if (headless) {
    const reused = await tryConnectDaemon(shop, { privateRoot });
    if (reused) {
      return {
        context: reused.context,
        viaDaemon: true,
        close: async () => {
          // Disconnect CDP handle ONLY; keep warm background daemon running so we don't cold-restart Chrome!
          await reused.browser.close().catch(() => null);
        },
      };
    }
  }
  if (!startupLocked) {
    let release;
    const closed = new Promise((resolve) => { release = resolve; });
    return new Promise((resolve, reject) => {
      withAdminStartupLock(shop, privateRoot, 390000, async () => {
        const handle = await openAdminContext(shop, { headless, privateRoot, startupLocked: true });
        if (handle.viaDaemon) {
          resolve(handle);
          return;
        }
        resolve({ ...handle, close: async () => {
          try { await handle.close(); } finally { release(); }
        } });
        await closed;
      }).catch(reject);
    });
  }
  const context = await launchPersistentAdmin(shop, { headless, privateRoot });
  return {
    context,
    viaDaemon: false,
    close: async () => {
      await context.close().catch(() => null);
    },
  };
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

export async function startAdminDaemon(shop, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const existing = await tryConnectDaemon(cleanShop, { privateRoot });
  if (existing) {
    await existing.browser.close().catch(() => null);
    return {
      shop_domain: cleanShop,
      running: true,
      reused: true,
      port: existing.port,
      cdp_url: `http://127.0.0.1:${existing.port}`,
      profile_dir: profileDirForShop(cleanShop, privateRoot),
      checked_at: new Date().toISOString(),
    };
  }
  const meta = await readSessionMeta(cleanShop, privateRoot);
  const sysBrowser = detectSystemBrowserPath(meta.channel);
  if (!sysBrowser.executablePath) {
    return {
      shop_domain: cleanShop,
      running: false,
      reused: false,
      cdp_url: '',
      reason: '未找到本机 Google Chrome/Edge 可执行文件，将自动使用按需无头上下文模式。',
      checked_at: new Date().toISOString(),
    };
  }
  // Before starting a new store's daemon, gently release RAM from already-completed (or >12h abandoned)
  // other stores ONLY — NEVER touch any active/in-progress store!
  await reapCompletedStoreDaemons({ excludeShop: cleanShop, privateRoot }).catch(() => null);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  await mkdir(profileDir, { recursive: true, mode: 0o700 });
  await cleanupStaleProfileLocks(profileDir);
  const port = await findFreePort();
  const savedUa = cleanHeadlessUserAgent(meta.user_agent || '');
  const args = [
    '--headless=new',
    `--user-data-dir=${profileDir}`,
    '--remote-debugging-address=127.0.0.1',
    `--remote-debugging-port=${port}`,
    '--disable-blink-features=AutomationControlled',
    // Prevent macOS App Nap / background tab throttling during long 3–4 hour builds
    '--disable-background-timer-throttling',
    '--disable-backgrounding-occluded-windows',
    '--disable-renderer-backgrounding',
    '--disable-ipc-flooding-protection',
    '--no-first-run',
    '--no-default-browser-check',
    '--window-size=1440,960',
  ];
  if (process.platform === 'darwin' || process.platform === 'linux') {
    // CRITICAL on macOS: interactive & headless Chrome MUST share identical keychain flags
    // (--password-store=basic & --use-mock-keychain) so saved login cookies always decrypt cleanly!
    args.push('--password-store=basic', '--use-mock-keychain', '--disable-sync');
  }
  if (savedUa) args.push(`--user-agent=${savedUa}`);
  const child = spawn(sysBrowser.executablePath, args, {
    detached: true,
    stdio: 'ignore',
    windowsHide: true,
  });
  child.unref();

  const deadline = Date.now() + 12000;
  let fingerprint = '';
  while (Date.now() < deadline) {
    try {
      fingerprint = await daemonFingerprint(port, 1000);
      if (fingerprint) break;
    } catch { /* wait */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  if (!fingerprint) {
    try { process.kill(child.pid); } catch { /* ignore */ }
    throw new Error('常驻后台 Chrome 启动超时，请重试');
  }
  const nowIso = new Date().toISOString();
  const info = {
    shop_domain: cleanShop,
    pid: child.pid,
    port,
    endpoint_sha256: fingerprint,
    cdp_url: `http://127.0.0.1:${port}`,
    channel: sysBrowser.channel,
    started_at: nowIso,
    last_activity_at: nowIso,
  };
  await writeFile(daemonMetaPath(cleanShop, privateRoot), JSON.stringify(info, null, 2), { mode: 0o600 });
  await writeSessionMeta(cleanShop, { channel: sysBrowser.channel }, privateRoot);
  return {
    ...info,
    running: true,
    reused: false,
    profile_dir: profileDir,
  };
}

async function sendCdpBrowserClose(port, timeoutMs = 2000) {
  if (!port || typeof globalThis.WebSocket !== 'function') return false;
  try {
    const res = await fetch(`http://127.0.0.1:${port}/json/version`, { signal: AbortSignal.timeout(1200) });
    if (!res.ok) return false;
    const { webSocketDebuggerUrl } = await res.json();
    if (typeof webSocketDebuggerUrl !== 'string' || !webSocketDebuggerUrl) return false;
    await new Promise((resolve) => {
      let settled = false;
      const done = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve();
      };
      const timer = setTimeout(done, timeoutMs);
      try {
        const ws = new WebSocket(webSocketDebuggerUrl);
        ws.addEventListener('open', () => {
          try { ws.send(JSON.stringify({ id: 1, method: 'Browser.close' })); } catch { /* ignore */ }
        });
        ws.addEventListener('message', () => {
          try { ws.close(); } catch { /* ignore */ }
          done();
        });
        ws.addEventListener('close', done);
        ws.addEventListener('error', done);
      } catch {
        done();
      }
    });
    return true;
  } catch {
    return false;
  }
}

async function waitForPidExit(pid, maxMs = 4000) {
  if (!Number.isSafeInteger(pid) || pid <= 0) return true;
  const deadline = Date.now() + maxMs;
  while (Date.now() < deadline) {
    if (!processAlive(pid)) return true;
    await new Promise((r) => setTimeout(r, 150));
  }
  return !processAlive(pid);
}

async function closeChromeGracefully(port, pid) {
  // Always ask Chrome to exit cleanly via CDP Browser.close first so SQLite Cookies
  // and LocalStorage flush cleanly on BOTH Windows and macOS (avoiding TerminateProcess).
  if (port) {
    await sendCdpBrowserClose(port, 2000).catch(() => false);
    if (await waitForPidExit(pid, 3500)) return true;
  }
  if (processAlive(pid)) {
    try { process.kill(pid, 'SIGTERM'); } catch { /* already dead */ }
    await waitForPidExit(pid, 2500);
  }
  return !processAlive(pid);
}

export async function stopAdminDaemon(shop, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const metaFile = daemonMetaPath(cleanShop, privateRoot);
  let stopped = false;
  try {
    const info = JSON.parse(await readFile(metaFile, 'utf-8'));
    const matches = info.port && info.shop_domain === cleanShop && processAlive(info.pid)
      && (info.endpoint_sha256 ? await daemonFingerprint(info.port).catch(() => '') === info.endpoint_sha256
        : isProfileHeldByChrome(profileDirForShop(cleanShop, privateRoot)));
    if (matches) {
      await closeChromeGracefully(info.port, info.pid);
      stopped = !processAlive(info.pid);
    }
  } catch { /* no daemon */ }
  await rm(metaFile, { force: true }).catch(() => null);
  return {
    shop_domain: cleanShop,
    stopped,
    checked_at: new Date().toISOString(),
  };
}

export async function isStoreBuildCompleted(shop, privateRoot = PRIVATE_ROOT) {
  try {
    const cleanShop = normalizeShop(shop);
    const runPath = path.join(privateRoot, cleanShop, 'run-state.json');
    if (!existsSync(runPath)) return false;
    const run = JSON.parse(await readFile(runPath, 'utf-8'));
    const phases = run?.phases || {};
    const done = new Set(['done_verified', 'done_with_warning']);
    return done.has(phases.gmc?.status) && done.has(phases.public?.status);
  } catch {
    return false;
  }
}

export async function reapCompletedStoreDaemons({
  excludeShop = '',
  privateRoot = PRIVATE_ROOT,
  completedIdleMinutes = 5,
  abandonedIdleHours = 12,
  nowMs = Date.now(),
  stopFn = stopAdminDaemon,
} = {}) {
  const skipped = [];
  const stopped = [];
  if (!existsSync(privateRoot)) return { stopped, skipped };
  const excluded = excludeShop ? normalizeShop(excludeShop) : '';
  const entries = readdirSync(privateRoot, { withFileTypes: true });
  for (const entry of entries) {
    if (!entry.isDirectory() || entry.isSymbolicLink() || !SHOP_RE.test(entry.name)) continue;
    const shopName = entry.name.toLowerCase();
    if (excluded && shopName === excluded) {
      skipped.push({ shop: shopName, reason: 'current_store' });
      continue;
    }
    const metaFile = daemonMetaPath(shopName, privateRoot);
    if (!existsSync(metaFile)) continue;
    // NEVER touch any store that currently holds an active startup/operation lock!
    const lockDir = path.join(privateRoot, shopName, '.admin-startup-lock');
    if (existsSync(lockDir)) {
      skipped.push({ shop: shopName, reason: 'active_lock' });
      continue;
    }
    let info;
    try {
      info = JSON.parse(await readFile(metaFile, 'utf-8'));
    } catch {
      continue;
    }
    if (!processAlive(info?.pid)) {
      await rm(metaFile, { force: true }).catch(() => null);
      continue;
    }
    const lastTs = Date.parse(info.last_activity_at || info.started_at || '') || 0;
    const idleMs = Math.max(0, nowMs - lastTs);
    const completed = await isStoreBuildCompleted(shopName, privateRoot);
    const shouldReapCompleted = completed && idleMs >= completedIdleMinutes * 60 * 1000;
    const shouldReapAbandoned = idleMs >= abandonedIdleHours * 60 * 60 * 1000;
    if (!shouldReapCompleted && !shouldReapAbandoned) {
      skipped.push({ shop: shopName, reason: completed ? 'completed_in_grace_window' : 'in_progress' });
      continue;
    }
    // Gracefully shut down via CDP Browser.close so SQLite Cookies stay 100% intact on disk!
    await stopFn(shopName, { privateRoot }).catch(() => null);
    stopped.push({ shop: shopName, reason: shouldReapCompleted ? 'build_completed' : 'abandoned_idle' });
  }
  return { stopped, skipped };
}

export async function closeChromeByMetaFile(metaFile) {
  if (!metaFile || !existsSync(metaFile)) return { closed: false };
  try {
    const info = JSON.parse(await readFile(metaFile, 'utf-8'));
    if (info && processAlive(info.pid)) {
      await closeChromeGracefully(info.port || 0, info.pid);
    }
    if (info?.profile_dir && existsSync(info.profile_dir)) {
      await waitForProfileUnlock(info.profile_dir, 4000).catch(() => null);
    }
    await rm(metaFile, { force: true }).catch(() => null);
    return { closed: true, pid: info?.pid || 0 };
  } catch {
    await rm(metaFile, { force: true }).catch(() => null);
    return { closed: false };
  }
}

async function saveStatusEvidence(cleanShop, result, privateRoot = PRIVATE_ROOT) {
  const evidenceDir = path.join(privateRoot, cleanShop, 'evidence');
  await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
  await writeFile(
    path.join(evidenceDir, 'admin-session-status.json'),
    JSON.stringify(result, null, 2),
    { mode: 0o600 },
  );
}

export async function checkAdminSessionStatus(shop, { privateRoot = PRIVATE_ROOT, startupLocked = false } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  const handle = await openAdminContext(cleanShop, { headless: true, privateRoot, startupLocked });
  let page;
  let tracker;
  try {
    page = handle.viaDaemon ? await handle.context.newPage() : (handle.context.pages()[0] || await handle.context.newPage());
    tracker = attachRateLimitTracker(page);
    const response = await page.goto(adminHomeUrl(cleanShop), { waitUntil: 'domcontentloaded', timeout: 30000 });
    const httpStatus = response?.status() ?? 0;
    if (isAdminLoggedInUrl(page.url(), cleanShop) && httpStatus !== 429 && !tracker.saw429()) {
      await page.locator('#AppFrameMain, [data-polaris-top-bar], nav[aria-label], main [class*="Polaris"]')
        .first().waitFor({ state: 'attached', timeout: 12000 }).catch(() => null);
    }
    const currentUrl = page.url();
    requireExpectedStore(currentUrl, cleanShop);
    const challenge = await detectPageChallenge(page, tracker.saw429() ? 429 : httpStatus);
    const rateLimited = Boolean(challenge.rateLimited || httpStatus === 429 || tracker.saw429());
    const loggedIn = !rateLimited && isAdminLoggedInUrl(currentUrl, cleanShop) && challenge.hasAdminShell && !challenge.challenged;
    const title = await page.title().catch(() => '');
    if (rateLimited) {
      const result = {
        shop_domain: cleanShop,
        logged_in: false,
        rate_limited: true,
        http_status: 429,
        retry_blocked: true,
        challenge_detected: false,
        challenge_reason: 'http_429',
        headless: true,
        via_daemon: handle.viaDaemon,
        url: safeStatusUrl(currentUrl),
        title,
        profile_dir: profileDir,
        checked_at: new Date().toISOString(),
        next_hint: rateLimitHint(cleanShop),
      };
      await saveStatusEvidence(cleanShop, result, privateRoot);
      return result;
    }
    if (!loggedIn && !challenge.challenged && isAdminLoggedInUrl(currentUrl, cleanShop)) {
      throw new Error(`Shopify 后台尚未加载到可操作状态（HTTP ${httpStatus || '未知'}），已保留登录会话。`);
    }
    if (loggedIn) {
      await writeSessionMeta(cleanShop, { session_settled: true }, privateRoot);
    }
    const result = {
      shop_domain: cleanShop,
      logged_in: loggedIn,
      rate_limited: false,
      http_status: httpStatus,
      challenge_detected: Boolean(challenge.challenged || !isAdminLoggedInUrl(currentUrl, cleanShop)),
      challenge_reason: challenge.reason || (isAdminLoggedInUrl(currentUrl, cleanShop) ? '' : 'redirected_away_from_admin'),
      headless: true,
      via_daemon: handle.viaDaemon,
      url: safeStatusUrl(currentUrl),
      title,
      profile_dir: profileDir,
      checked_at: new Date().toISOString(),
      next_hint: loggedIn
        ? '后台静默会话有效：已固定本机 Chrome 档案，后续读写与传图可直接静默执行，零抢鼠标、无需重复登录。'
        : challenge.challenged
          ? '检测到 Shopify 登录或安全验证挑战，工具将自动弹出本店铺独立 Chrome 窗口供员工完成一次验证。'
          : '独立店铺档案尚未登录 Shopify 后台，工具将自动弹出本店铺独立 Chrome 窗口供员工一次性登录。',
    };
    await saveStatusEvidence(cleanShop, result, privateRoot);
    return result;
  } finally {
    tracker?.detach();
    if (handle.viaDaemon) await page?.close().catch(() => null);
    await handle.close();
  }
}

async function fetchDebugTabs(port, timeout = 1500) {
  const res = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(timeout) });
  if (!res.ok) return [];
  const list = await res.json();
  return Array.isArray(list) ? list.filter((item) => item && item.type === 'page') : [];
}

async function interactiveLoginNativeChrome(cleanShop, profileDir, sysBrowser, { timeoutSeconds = 300, privateRoot = PRIVATE_ROOT } = {}) {
  await mkdir(profileDir, { recursive: true, mode: 0o700 });
  await cleanupStaleProfileLocks(profileDir);
  const port = await findFreePort();
  const args = buildInteractiveBrowserArgs(profileDir, port, adminHomeUrl(cleanShop));
  const child = spawn(sysBrowser.executablePath, args, {
    detached: false,
    stdio: 'ignore',
  });
  let exited = false;
  child.on('exit', () => { exited = true; });

  // Wait for native Chrome's local debugging HTTP endpoint (passive read-only /json/list; NO CDP attach yet!)
  const bootDeadline = Date.now() + 15000;
  let ready = false;
  while (Date.now() < bootDeadline) {
    if (exited) break;
    try {
      const fp = await daemonFingerprint(port, 1000);
      if (fp) { ready = true; break; }
    } catch { /* wait for Chrome startup */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  if (!ready) {
    await closeChromeGracefully(port, child.pid).catch(() => null);
    throw new Error('未能启动本店铺独立 Chrome 登录窗口（请确认该店铺没有残留未关闭的 Chrome 窗口后重试）。');
  }
  await writeSessionMeta(cleanShop, { channel: sysBrowser.channel }, privateRoot);

  let settledLoggedIn = false;
  let rateLimited = false;
  let windowClosed = false;
  let lastUrl = adminHomeUrl(cleanShop);
  const deadline = Date.now() + Math.max(30, Number(timeoutSeconds) || 300) * 1000;

  try {
    while (Date.now() < deadline) {
      if (exited || !processAlive(child.pid)) {
        windowClosed = true;
        break;
      }
      const tabs = await fetchDebugTabs(port, 2000).catch(() => []);
      if (!tabs.length && (exited || !processAlive(child.pid))) {
        windowClosed = true;
        break;
      }
      for (const tab of tabs) {
        if (tab.url) {
          requireExpectedStore(tab.url, cleanShop);
          if (tab.url.startsWith('http')) lastUrl = tab.url;
        }
        if (isRateLimitSignal({ title: tab.title, url: tab.url })) {
          rateLimited = true;
          break;
        }
      }
      if (rateLimited) break;

      // ONLY attach Playwright via CDP AFTER a tab has already landed on the target Shopify Admin URL,
      // so accounts.shopify.com / accounts.google.com / CAPTCHA see a 100% pure native Chrome browser!
      const adminTab = tabs.find((tab) => isAdminLoggedInUrl(tab.url, cleanShop));
      if (adminTab) {
        const playwright = await resolvePlaywright();
        let browser = null;
        try {
          browser = await playwright.chromium.connectOverCDP(`http://127.0.0.1:${port}`, { timeout: 6000 });
          const context = browser.contexts()[0];
          const pages = context ? context.pages() : [];
          const page = pages.find((p) => isAdminLoggedInUrl(p.url(), cleanShop)) || pages[0];
          if (page) {
            lastUrl = page.url();
            requireExpectedStore(lastUrl, cleanShop);
            const challenge = await detectPageChallenge(page);
            if (challenge.rateLimited) {
              rateLimited = true;
              break;
            }
            if (!challenge.challenged && challenge.hasAdminShell) {
              // Wait for Polaris admin shell & session cookies to fully settle (NEVER close immediately!)
              await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => null);
              await page.waitForTimeout(3000);
              const recheckUrl = page.url();
              lastUrl = recheckUrl;
              requireExpectedStore(recheckUrl, cleanShop);
              const recheckChallenge = await detectPageChallenge(page);
              if (recheckChallenge.rateLimited) {
                rateLimited = true;
                break;
              }
              if (isAdminLoggedInUrl(recheckUrl, cleanShop) && recheckChallenge.hasAdminShell && !recheckChallenge.challenged) {
                const realUa = cleanHeadlessUserAgent(await page.evaluate(() => navigator.userAgent).catch(() => ''));
                await writeSessionMeta(cleanShop, {
                  channel: sysBrowser.channel,
                  ...(realUa ? { user_agent: realUa } : {}),
                  session_settled: true,
                  last_login_at: new Date().toISOString(),
                }, privateRoot);
                // Extra flush window so Chrome commits SQLite Cookies & LocalStorage cleanly before graceful close
                await page.waitForTimeout(2000);
                settledLoggedIn = true;
                break;
              }
            }
          }
        } catch (err) {
          if (String(err?.message || '').includes('已停止 Shopify 操作')) throw err;
        } finally {
          await browser?.close().catch(() => null);
        }
      }
      await new Promise((r) => setTimeout(r, 1500));
    }
    if (!settledLoggedIn) {
      await writeSessionMeta(cleanShop, { session_settled: false }, privateRoot);
    }
    const result = {
      shop_domain: cleanShop,
      logged_in: settledLoggedIn,
      rate_limited: rateLimited,
      ...(rateLimited ? { http_status: 429, retry_blocked: true } : {}),
      window_closed: windowClosed,
      headless: false,
      native_browser: true,
      channel: sysBrowser.channel,
      session_settled: settledLoggedIn,
      url: safeStatusUrl(lastUrl),
      profile_dir: profileDir,
      checked_at: new Date().toISOString(),
      next_hint: settledLoggedIn
        ? '一次性登录已完成并等待会话稳态落盘至本店铺独立 Chrome 档案，后续将自动复用同一会话，无需反复登录。'
        : rateLimited
          ? rateLimitHint(cleanShop)
          : windowClosed
            ? '检测到登录窗口已提前关闭，尚未完成 Shopify 后台登录。请重新打开一次独立登录窗口完成登录。'
            : '等待登录超时，请重新触发一次登录窗口并完成 Shopify 后台登录。',
    };
    await saveStatusEvidence(cleanShop, result, privateRoot);
    return result;
  } finally {
    await closeChromeGracefully(port, child.pid);
    await waitForProfileUnlock(profileDir, 5000);
  }
}

async function interactiveLoginOnce(shop, { timeoutSeconds = 300, privateRoot = PRIVATE_ROOT, startDaemonAfter = true } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  // Stop any headless daemon holding the profile lock before launching visible Chrome window
  await stopAdminDaemon(cleanShop, { privateRoot });
  await waitForProfileUnlock(profileDir, 5000);
  const meta = await readSessionMeta(cleanShop, privateRoot);
  const sysBrowser = detectSystemBrowserPath(meta.channel && meta.channel !== 'chromium' ? meta.channel : '');
  let settledLoggedIn = false;
  try {
    if (sysBrowser.executablePath) {
      const result = await interactiveLoginNativeChrome(cleanShop, profileDir, sysBrowser, { timeoutSeconds, privateRoot });
      settledLoggedIn = Boolean(result.logged_in);
      return result;
    }
    // Fallback when neither Google Chrome nor Microsoft Edge is installed locally
    const context = await launchPersistentAdmin(cleanShop, { headless: false, privateRoot });
    let rateLimited = false;
    let lastUrl = adminHomeUrl(cleanShop);
    try {
      const page = context.pages()[0] || await context.newPage();
      const tracker = attachRateLimitTracker(page);
      try {
        const realUa = cleanHeadlessUserAgent(await page.evaluate(() => navigator.userAgent).catch(() => ''));
        if (realUa) {
          await writeSessionMeta(cleanShop, { user_agent: realUa }, privateRoot);
        }
        const response = await page.goto(adminHomeUrl(cleanShop), { waitUntil: 'domcontentloaded', timeout: 30000 });
        if ((response?.status() ?? 0) === 429 || tracker.saw429()) {
          rateLimited = true;
        }
        await page.bringToFront().catch(() => null);
        const deadline = Date.now() + Math.max(30, Number(timeoutSeconds) || 300) * 1000;
        while (!rateLimited && Date.now() < deadline) {
          const allPages = context.pages();
          if (!allPages.length) break;
          for (const p of allPages) {
            const pUrl = p.url();
            requireExpectedStore(pUrl, cleanShop);
            if (pUrl.startsWith('http')) lastUrl = pUrl;
            const ch = await detectPageChallenge(p, tracker.saw429() ? 429 : 0);
            if (ch.rateLimited) {
              rateLimited = true;
              break;
            }
            if (isAdminLoggedInUrl(pUrl, cleanShop) && !ch.challenged && ch.hasAdminShell) {
              await p.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => null);
              await p.waitForTimeout(3000);
              const recheckUrl = p.url();
              lastUrl = recheckUrl;
              requireExpectedStore(recheckUrl, cleanShop);
              const recheckChallenge = await detectPageChallenge(p);
              if (recheckChallenge.rateLimited) {
                rateLimited = true;
                break;
              }
              if (isAdminLoggedInUrl(recheckUrl, cleanShop) && recheckChallenge.hasAdminShell && !recheckChallenge.challenged) {
                await writeSessionMeta(cleanShop, { session_settled: true, last_login_at: new Date().toISOString() }, privateRoot);
                await p.waitForTimeout(2000);
                settledLoggedIn = true;
                break;
              }
            }
          }
          if (settledLoggedIn || rateLimited) break;
          await new Promise((r) => setTimeout(r, 1500));
        }
      } finally {
        tracker.detach();
      }
      if (!settledLoggedIn) {
        await writeSessionMeta(cleanShop, { session_settled: false }, privateRoot);
      }
      const result = {
        shop_domain: cleanShop,
        logged_in: settledLoggedIn,
        rate_limited: rateLimited,
        ...(rateLimited ? { http_status: 429, retry_blocked: true } : {}),
        headless: false,
        native_browser: false,
        session_settled: settledLoggedIn,
        url: safeStatusUrl(lastUrl),
        profile_dir: profileDir,
        checked_at: new Date().toISOString(),
        next_hint: settledLoggedIn
          ? '一次性登录已完成并等待会话稳态落盘至本店铺独立 Chrome 档案，后续将自动复用同一会话，无需反复登录。'
          : rateLimited
            ? rateLimitHint(cleanShop)
            : '等待登录超时，请重新触发一次登录窗口并完成 Shopify 后台登录。',
      };
      await saveStatusEvidence(cleanShop, result, privateRoot);
      return result;
    } finally {
      await context.close().catch(() => null);
    }
  } finally {
    // Wait for Chrome to release profile lock before spawning background daemon,
    // and ONLY start daemon when login actually succeeded!
    if (startDaemonAfter && settledLoggedIn) {
      await waitForProfileUnlock(profileDir, 5000);
      await startAdminDaemon(cleanShop, { privateRoot }).catch(() => null);
    }
  }
}

/**
 * One-step smart login assurance:
 * 1. If this store has NO saved settled session yet (e.g. brand-new Store #2), SKIPS the headless
 *    pre-flight request completely and opens clean native Chrome directly (preventing HTTP 429
 *    rate-limiting, Google OAuth bounce-back, and Chrome unsupported-flag security banners).
 * 2. If this store already has a saved session, checks silently in headless Chrome first (reusing
 *    warm daemon if running). On HTTP 429, stops immediately without auto-retrying.
 */
function processAlive(pid) {
  if (!Number.isSafeInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code !== 'ESRCH';
  }
}

export async function withAdminStartupLock(shop, privateRoot, waitMs, callback) {
  const directory = path.join(privateRoot, normalizeShop(shop));
  const lock = path.join(directory, '.admin-startup-lock');
  const ownerPath = path.join(lock, 'owner');
  const token = `${process.pid}:${Date.now()}:${Math.random()}`;
  const deadline = Date.now() + waitMs;
  await mkdir(directory, { recursive: true, mode: 0o700 });
  while (true) {
    try {
      await mkdir(lock, { mode: 0o700 });
      break;
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    }
    const owner = await readFile(ownerPath, 'utf-8').catch(() => '');
    const info = await stat(lock).catch(() => null);
    if (owner ? !processAlive(Number(owner.split(':')[0])) : info && Date.now() - info.mtimeMs > 10000) {
      // A single contender may reclaim the abandoned lock. Recheck the owner after claiming it.
      const marker = path.join(lock, 'recovery');
      const claimed = await mkdir(marker).then(() => true, () => false);
      if (claimed) {
        const current = await readFile(ownerPath, 'utf-8').catch(() => '');
        if (current === owner) await rm(lock, { recursive: true, force: true });
        else await rm(marker, { recursive: true, force: true });
      }
    }
    if (Date.now() >= deadline) throw new Error('本店正在建立 Shopify 会话，等待超时。保留现有登录状态，稍后可继续。');
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  try {
    await writeFile(ownerPath, token, { mode: 0o600 });
    return await callback();
  } finally {
    await rm(lock, { recursive: true, force: true });
  }
}

export async function ensureAdminSession(shop, { timeoutSeconds = 300, privateRoot = PRIVATE_ROOT, forceInteractive = false } = {}) {
  const waitMs = (Math.max(30, Number(timeoutSeconds) || 300) + 90) * 1000;
  return withAdminStartupLock(shop, privateRoot, waitMs, () => ensureAdminSessionLocked(shop, timeoutSeconds, privateRoot, { forceInteractive }));
}

async function ensureAdminSessionLocked(shop, timeoutSeconds, privateRoot, { forceInteractive = false } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  const hasSaved = !forceInteractive && await hasSavedProfileSession(cleanShop, privateRoot);
  let status = null;
  if (hasSaved) {
    status = await checkAdminSessionStatus(cleanShop, { privateRoot, startupLocked: true });
    if (status.rate_limited) {
      // HARD STOP on HTTP 429: NEVER auto-retry or pop up a second request loop!
      return {
        ...status,
        action_taken: 'stopped_on_rate_limit',
        daemon_running: Boolean(status.via_daemon),
        cdp_url: '',
      };
    }
    if (status.logged_in && !status.challenge_detected) {
      // Wait for cold headless Chrome (if used) to release profile lock before booting warm daemon
      if (!status.via_daemon) {
        await waitForProfileUnlock(profileDir, 5000);
      }
      // Ensure warm daemon is running so subsequent operations stay in one session
      const daemon = await startAdminDaemon(cleanShop, { privateRoot }).catch(() => ({ running: false, cdp_url: '' }));
      return {
        ...status,
        action_taken: 'reused_existing_session',
        daemon_running: Boolean(daemon.running),
        cdp_url: daemon.cdp_url || '',
      };
    }
  }
  const loginRes = await interactiveLoginOnce(cleanShop, {
    timeoutSeconds,
    privateRoot,
    startDaemonAfter: true,
  });
  const daemonInfo = loginRes.logged_in
    ? await startAdminDaemon(cleanShop, { privateRoot }).catch(() => ({ running: false, cdp_url: '' }))
    : { running: false, cdp_url: '' };
  return {
    ...loginRes,
    daemon_running: Boolean(daemonInfo.running),
    cdp_url: daemonInfo.cdp_url || '',
    action_taken: loginRes.rate_limited
      ? 'stopped_on_rate_limit'
      : !hasSaved
        ? 'direct_first_time_login'
        : status?.challenge_detected
          ? 'auto_popup_challenge_recovery'
          : 'auto_popup_login',
  };
}

export async function getAdminCdpUrl(shop, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const daemon = await withAdminStartupLock(cleanShop, privateRoot, 390000,
    () => startAdminDaemon(cleanShop, { privateRoot }));
  return {
    shop_domain: cleanShop,
    running: Boolean(daemon.running),
    port: daemon.port || 0,
    cdp_url: daemon.cdp_url || '',
    profile_dir: profileDirForShop(cleanShop, privateRoot),
    checked_at: new Date().toISOString(),
  };
}

export async function execAdminScript(shop, scriptPath, { privateRoot = PRIVATE_ROOT, autoLogin = true } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedScript = path.resolve(scriptPath);
  if (!existsSync(resolvedScript)) {
    throw new Error(`后台自动化脚本不存在：${resolvedScript}`);
  }
  const mod = await import(`${pathToFileURL(resolvedScript).href}?t=${Date.now()}`);
  const fn = mod.default || mod.run;
  if (typeof fn !== 'function') {
    throw new Error(`后台自动化脚本须 export default async function ({ page, context, shop, adminUrl })`);
  }
  const runOnce = async () => {
    const handle = await openAdminContext(cleanShop, { headless: true, privateRoot });
    try {
      const page = handle.viaDaemon ? await handle.context.newPage() : (handle.context.pages()[0] || await handle.context.newPage());
      const tracker = attachRateLimitTracker(page);
      try {
        const response = await page.goto(adminHomeUrl(cleanShop), { waitUntil: 'domcontentloaded', timeout: 35000 });
        await page.waitForTimeout(1800);
        requireExpectedStore(page.url(), cleanShop);
        const challenge = await detectPageChallenge(page, tracker.saw429() ? 429 : (response?.status() ?? 0));
        if (challenge.rateLimited || (response?.status() ?? 0) === 429 || tracker.saw429()) {
          return { needsLogin: false, rateLimited: true, url: page.url() };
        }
        if (!isAdminLoggedInUrl(page.url(), cleanShop) || challenge.challenged) {
          return { needsLogin: true, rateLimited: false, reason: challenge.reason || 'not_logged_in', url: page.url() };
        }
        const data = await fn({
          page,
          context: handle.context,
          shop: cleanShop,
          handle: storeHandle(cleanShop),
          adminUrl: adminHomeUrl(cleanShop),
        });
        return { needsLogin: false, rateLimited: false, shop_domain: cleanShop, via_daemon: handle.viaDaemon, result: data ?? null };
      } finally {
        tracker.detach();
        if (handle.viaDaemon) await page.close().catch(() => null);
      }
    } finally {
      await handle.close();
    }
  };
  if (autoLogin && !(await hasSavedProfileSession(cleanShop, privateRoot))) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) throw new Error(rateLimitHint(cleanShop));
    if (!login.logged_in) {
      throw new Error('等待员工完成 Shopify 登录超时，无法执行后台自动化脚本');
    }
  }
  let out = await runOnce();
  if (out.rateLimited) {
    throw new Error(rateLimitHint(cleanShop));
  }
  if (out.needsLogin && autoLogin) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) throw new Error(rateLimitHint(cleanShop));
    if (!login.logged_in) {
      throw new Error('等待员工完成 Shopify 登录超时，无法执行后台自动化脚本');
    }
    out = await runOnce();
    if (out.rateLimited) {
      throw new Error(rateLimitHint(cleanShop));
    }
  }
  if (out.needsLogin) {
    throw new Error(`本店铺登录态已失效或触发验证（${out.reason}），请先执行 admin-ensure 后重试`);
  }
  return out;
}

export async function batchUploadFilesHeadless(shop, targetUrl, files, { selector = 'input[type="file"]', privateRoot = PRIVATE_ROOT, autoLogin = false } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedFiles = files.map((f) => path.resolve(f));
  if (!resolvedFiles.length) {
    throw new Error('至少需要提供 1 个待上传的本地文件路径');
  }
  const attemptUpload = async () => {
    const handle = await openAdminContext(cleanShop, { headless: true, privateRoot });
    try {
      const page = handle.viaDaemon ? await handle.context.newPage() : (handle.context.pages()[0] || await handle.context.newPage());
      const tracker = attachRateLimitTracker(page);
      try {
        const response = await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 35000 });
        requireExpectedStore(page.url(), cleanShop);
        const challenge = await detectPageChallenge(page, tracker.saw429() ? 429 : (response?.status() ?? 0));
        if (challenge.rateLimited || (response?.status() ?? 0) === 429 || tracker.saw429()) {
          return { needsLogin: false, rateLimited: true, url: page.url() };
        }
        if (!isAdminLoggedInUrl(page.url(), cleanShop) || challenge.challenged) {
          return { needsLogin: true, rateLimited: false, url: page.url(), challenge: challenge.reason || 'not_logged_in' };
        }
        const input = page.locator(selector).first();
        const hasDirectInput = await input.waitFor({ state: 'attached', timeout: 8000 }).then(() => true).catch(() => false);
        if (hasDirectInput) {
          // 直接通过 Playwright setInputFiles 一次性批量注入，绝不触发系统原生文件选择弹窗
          await input.setInputFiles(resolvedFiles);
        } else {
          // 兼容 Shopify Content -> Files 或新版 Polaris 懒加载上传按钮：拦截 filechooser，同样绝不弹系统窗
          // 注意：严禁宽泛匹配 button:has-text("Add")，以免在商品页误点 "Add variant" / "Add option"
          const trigger = page.locator(
            'button:has-text("Upload files"), button:has-text("Upload new"), button:has-text("Add files"), button:has-text("Add media"), button:has-text("Upload"), button:has-text("上传文件"), [data-testid*="upload"]'
          ).first();
          const [chooser] = await Promise.all([
            page.waitForEvent('filechooser', { timeout: 12000 }),
            trigger.click({ timeout: 10000 }),
          ]);
          await chooser.setFiles(resolvedFiles);
        }
        const waitMs = Math.min(45000, 4000 + resolvedFiles.length * 2500);
        await page.waitForLoadState('networkidle', { timeout: Math.min(20000, waitMs) }).catch(() => null);
        await page.waitForTimeout(Math.min(12000, 2000 + resolvedFiles.length * 800));
        return {
          needsLogin: false,
          rateLimited: false,
          shop_domain: cleanShop,
          url: page.url(),
          headless: true,
          via_daemon: handle.viaDaemon,
          uploaded_count: resolvedFiles.length,
          files: resolvedFiles.map((f) => path.basename(f)),
          completed_at: new Date().toISOString(),
        };
      } finally {
        tracker.detach();
        if (handle.viaDaemon) await page.close().catch(() => null);
      }
    } finally {
      await handle.close();
    }
  };

  if (autoLogin && !(await hasSavedProfileSession(cleanShop, privateRoot))) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) throw new Error(rateLimitHint(cleanShop));
    if (!login.logged_in) {
      throw new Error('等待员工完成 Shopify 登录超时，无法继续批量上传图片');
    }
  }
  let res = await attemptUpload();
  if (res.rateLimited) {
    throw new Error(rateLimitHint(cleanShop));
  }
  if (res.needsLogin && autoLogin) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) throw new Error(rateLimitHint(cleanShop));
    if (!login.logged_in) {
      throw new Error('等待员工完成 Shopify 登录超时，无法继续批量上传图片');
    }
    res = await attemptUpload();
    if (res.rateLimited) {
      throw new Error(rateLimitHint(cleanShop));
    }
  }
  if (res.needsLogin) {
    throw new Error(`本店铺登录态已失效或触发验证（${res.challenge}），请先由工具执行一次 ensure 自动弹窗登录后重试`);
  }
  return res;
}

export async function captureAdminPageHeadless(shop, targetUrl, outDir, { privateRoot = PRIVATE_ROOT, autoLogin = false } = {}) {
  const cleanShop = normalizeShop(shop);
  await mkdir(outDir, { recursive: true, mode: 0o700 });
  const runCapture = async () => {
    const handle = await openAdminContext(cleanShop, { headless: true, privateRoot });
    try {
      const page = handle.viaDaemon ? await handle.context.newPage() : (handle.context.pages()[0] || await handle.context.newPage());
      const tracker = attachRateLimitTracker(page);
      try {
        const response = await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 35000 });
        requireExpectedStore(page.url(), cleanShop);
        const challenge = await detectPageChallenge(page, tracker.saw429() ? 429 : (response?.status() ?? 0));
        const rateLimited = Boolean(challenge.rateLimited || (response?.status() ?? 0) === 429 || tracker.saw429());
        if (rateLimited) {
          return {
            shop_domain: cleanShop,
            logged_in: false,
            rate_limited: true,
            http_status: 429,
            retry_blocked: true,
            url: safeStatusUrl(page.url()),
            next_hint: rateLimitHint(cleanShop),
          };
        }
        const loggedIn = isAdminLoggedInUrl(page.url(), cleanShop) && !challenge.challenged;
        if (!loggedIn) {
          return { shop_domain: cleanShop, logged_in: false, rate_limited: false, url: safeStatusUrl(page.url()),
            challenge_detected: Boolean(challenge.challenged), challenge_reason: challenge.reason || '' };
        }
        const screenshotPath = path.join(outDir, 'admin-capture-1440.png');
        await page.screenshot({ path: screenshotPath, fullPage: true, timeout: 25000 });
        const text = await page.evaluate(() => (document.body?.innerText || '').trim().slice(0, 12000)).catch(() => '');
        const meta = {
          shop_domain: cleanShop,
          logged_in: loggedIn,
          rate_limited: false,
          challenge_detected: Boolean(challenge.challenged),
          challenge_reason: challenge.reason || '',
          headless: true,
          via_daemon: handle.viaDaemon,
          url: page.url(),
          title: await page.title().catch(() => ''),
          screenshot: screenshotPath,
          text_excerpt: text,
          captured_at: new Date().toISOString(),
        };
        await writeFile(path.join(outDir, 'admin-capture.json'), JSON.stringify(meta, null, 2), { mode: 0o600 });
        return meta;
      } finally {
        tracker.detach();
        if (handle.viaDaemon) await page.close().catch(() => null);
      }
    } finally {
      await handle.close();
    }
  };
  if (autoLogin && !(await hasSavedProfileSession(cleanShop, privateRoot))) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) {
      return {
        shop_domain: cleanShop,
        logged_in: false,
        rate_limited: true,
        http_status: 429,
        retry_blocked: true,
        next_hint: rateLimitHint(cleanShop),
      };
    }
    if (!login.logged_in) {
      return { shop_domain: cleanShop, logged_in: false, rate_limited: false, url: safeStatusUrl(targetUrl), next_hint: login.next_hint };
    }
  }
  let meta = await runCapture();
  if (meta.rate_limited) return meta;
  if ((!meta.logged_in || meta.challenge_detected) && autoLogin) {
    const login = await ensureAdminSession(cleanShop, { privateRoot });
    if (login.rate_limited) {
      return {
        shop_domain: cleanShop,
        logged_in: false,
        rate_limited: true,
        http_status: 429,
        retry_blocked: true,
        next_hint: rateLimitHint(cleanShop),
      };
    }
    if (login.logged_in) {
      meta = await runCapture();
    }
  }
  return meta;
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
  const [command, shop, ...rest] = argv;
  if (!command || ['--help', '-h', 'help'].includes(command)) {
    console.log([
      '用法: node scripts/admin-session.mjs <ensure|status|login|daemon-start|daemon-stop|cdp-url|exec|upload-files|capture> <SHOP.myshopify.com> [参数]',
      '  ensure <SHOP> [--timeout 300]                智能确保登录：首次直接弹出干净本机 Chrome 独立档案（省掉无头前置访问），已有登录态静默复用，遇 429 立即停重试',
      '  status <SHOP>                                无头静默检查独立店铺档案登录态（零抢鼠标）',
      '  login <SHOP> [--timeout 300]                 直接弹出干净独立 Chrome 窗口完成一次性登录，稳态落盘后自动切入常驻后台会话',
      '  daemon-start <SHOP>                          启动本店铺专属无头常驻 Chrome 会话（单进程复用，杜绝反复冷启触发验证）',
      '  daemon-stop <SHOP>                           优雅关闭本店铺无头常驻 Chrome 会话',
      '  reap-daemons [--exclude SHOP]                优雅回收已完成建站或超 12 小时闲置的旧店无头 Chrome（绝不动在建店铺）',
      '  cdp-url <SHOP>                               返回本店铺常驻 Chrome 的 CDP 复用地址（供 Playwright connectOverCDP 直接复用）',
      '  exec <SHOP> <JS_FILE> [--auto-login]         在常驻后台会话内直接执行本地 JS 自动化脚本（自动防串店与验证恢复）',
      '  upload-files <SHOP> <ADMIN_URL> <F1> [F2..]  无头批量注入上传图片（兼容商品图与 Content->Files，零系统弹窗，支持 --auto-login）',
      '  capture <SHOP> <ADMIN_URL> <OUT_DIR>         无头静默读取后台页面原文与截图（零抢鼠标，支持 --auto-login）',
    ].join('\n'));
    process.exit(0);
  }
  const flag = (name) => {
    const idx = rest.indexOf(name);
    return idx >= 0 && idx + 1 < rest.length ? rest[idx + 1] : '';
  };
  const hasFlag = (name) => rest.includes(name);
  let output;
  if (command === 'ensure') {
    output = await ensureAdminSession(shop, { timeoutSeconds: Number(flag('--timeout') || 300) });
  } else if (command === 'status') {
    output = await checkAdminSessionStatus(shop);
  } else if (command === 'login') {
    output = await ensureAdminSession(shop, { timeoutSeconds: Number(flag('--timeout') || 300), forceInteractive: true });
  } else if (command === 'daemon-start') {
    output = await withAdminStartupLock(shop, PRIVATE_ROOT, 390000, () => startAdminDaemon(shop));
  } else if (command === 'daemon-stop') {
    output = await stopAdminDaemon(shop);
  } else if (command === 'reap-daemons') {
    const excludeArg = shop === '--exclude' ? rest[0] : (flag('--exclude') || '');
    output = await reapCompletedStoreDaemons({ excludeShop: excludeArg });
  } else if (command === 'close-auth-chrome') {
    output = await closeChromeByMetaFile(shop);
  } else if (command === 'cdp-url') {
    output = await getAdminCdpUrl(shop);
  } else if (command === 'exec') {
    const positional = rest.filter((a) => a !== '--auto-login' && a !== '--no-auto-login');
    output = await execAdminScript(shop, positional[0], { autoLogin: !hasFlag('--no-auto-login') });
  } else if (command === 'upload-files') {
    const positional = rest.filter((a) => a !== '--auto-login');
    const [targetUrl, ...files] = positional;
    output = await batchUploadFilesHeadless(shop, targetUrl, files, { autoLogin: hasFlag('--auto-login') });
  } else if (command === 'capture') {
    const positional = rest.filter((a) => a !== '--auto-login');
    const [targetUrl, outDir] = positional;
    output = await captureAdminPageHeadless(shop, targetUrl, outDir, { autoLogin: hasFlag('--auto-login') });
  } else {
    throw new Error(`未知子命令：${command}`);
  }
  console.log(JSON.stringify(output, null, 2));
}
