#!/usr/bin/env node
/**
 * ShopifyAI建站助手 — 独立隔离浏览器档案与无头后台静默会话工具（彻底根治抢鼠标/抢焦点）
 *
 * 原则：
 * 1. 每家店铺使用完全独立的 Chrome/Edge/Chromium 用户目录 `stores-private/<SHOP>/.chrome-profile`，
 *    绝不碰员工正在办公的主 Chrome 窗口。
 * 2. 仅首次未登录时以可见窗口打开 1 次供员工扫码/输入账号登录；登录完成后关闭可见窗口。
 * 3. 后续所有状态核验、页面采集、批量图片上传（`setInputFiles`，零系统文件弹窗）均在
 *    `headless: true` 无头后台模式下静默运行，绝不抢占鼠标或前台窗口焦点。
 * 4. 绝不向磁盘、标准输出或报告打印 Cookies、密码、令牌或 KYC 信息。
 */
import { mkdir, writeFile } from 'node:fs/promises';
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
  const clean = String(shop || '').trim().toLowerCase();
  if (!SHOP_RE.test(clean)) {
    throw new Error(`店铺域名必须为完整的 myshopify.com 格式，收到：${shop}`);
  }
  return clean;
}

export function storeHandle(shop) {
  return normalizeShop(shop).replace(/\.myshopify\.com$/i, '');
}

export function profileDirForShop(shop, privateRoot = PRIVATE_ROOT) {
  const clean = normalizeShop(shop);
  return path.join(privateRoot, clean, '.chrome-profile');
}

export function adminHomeUrl(shop) {
  return `https://admin.shopify.com/store/${storeHandle(shop)}`;
}

export function isAdminLoggedInUrl(rawUrl, shop) {
  try {
    const parsed = new URL(String(rawUrl || ''));
    const host = parsed.hostname.toLowerCase();
    const pathname = parsed.pathname.toLowerCase();
    if (host.includes('accounts.shopify.com')) return false;
    if (pathname.includes('/login') || pathname.includes('/lookup') || pathname.includes('/auth/')) return false;
    const handle = storeHandle(shop);
    if (host === 'admin.shopify.com' && pathname.startsWith(`/store/${handle}`)) return true;
    if (host === normalizeShop(shop) && pathname.startsWith('/admin')) return true;
    return false;
  } catch {
    return false;
  }
}

export async function launchPersistentAdmin(shop, { headless = true, privateRoot = PRIVATE_ROOT } = {}) {
  const profileDir = profileDirForShop(shop, privateRoot);
  await mkdir(profileDir, { recursive: true, mode: 0o700 });
  const module = process.env.FACTORY_PLAYWRIGHT;
  const playwright = await import(moduleSpecifier(module));
  const common = {
    headless: Boolean(headless),
    viewport: { width: 1440, height: 960 },
    acceptDownloads: false,
    args: [
      '--disable-blink-features=AutomationControlled',
      '--no-first-run',
      '--no-default-browser-check',
    ],
  };
  const explicitChannel = (process.env.FACTORY_CHROME_CHANNEL || '').trim();
  if (explicitChannel) {
    return playwright.chromium.launchPersistentContext(profileDir, { ...common, channel: explicitChannel });
  }
  try {
    return await playwright.chromium.launchPersistentContext(profileDir, common);
  } catch (primaryErr) {
    for (const fallbackChannel of ['chrome', 'msedge']) {
      try {
        return await playwright.chromium.launchPersistentContext(profileDir, { ...common, channel: fallbackChannel });
      } catch {
        // Try next available system browser channel.
      }
    }
    throw primaryErr;
  }
}

export async function checkAdminSessionStatus(shop, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  const context = await launchPersistentAdmin(cleanShop, { headless: true, privateRoot });
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.goto(adminHomeUrl(cleanShop), { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(1800);
    const currentUrl = page.url();
    const loggedIn = isAdminLoggedInUrl(currentUrl, cleanShop);
    const title = await page.title().catch(() => '');
    const result = {
      shop_domain: cleanShop,
      logged_in: loggedIn,
      headless: true,
      url: currentUrl,
      title,
      profile_dir: profileDir,
      checked_at: new Date().toISOString(),
      next_hint: loggedIn
        ? '后台静默会话有效：所有读写、传图与验收均可直接在 headless 无头后台运行，不会抢占员工鼠标。'
        : `独立档案尚未登录 Shopify 后台，请运行 node scripts/admin-session.mjs login ${cleanShop} 完成一次性登录。`,
    };
    const evidenceDir = path.join(privateRoot, cleanShop, 'evidence');
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await writeFile(
      path.join(evidenceDir, 'admin-session-status.json'),
      JSON.stringify(result, null, 2),
      { mode: 0o600 },
    );
    return result;
  } finally {
    await context.close();
  }
}

export async function interactiveLoginOnce(shop, { timeoutSeconds = 300, privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const profileDir = profileDirForShop(cleanShop, privateRoot);
  const context = await launchPersistentAdmin(cleanShop, { headless: false, privateRoot });
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.goto(adminHomeUrl(cleanShop), { waitUntil: 'domcontentloaded', timeout: 30000 });
    const deadline = Date.now() + Math.max(30, Number(timeoutSeconds) || 300) * 1000;
    let loggedIn = isAdminLoggedInUrl(page.url(), cleanShop);
    while (!loggedIn && Date.now() < deadline) {
      await page.waitForTimeout(1500);
      loggedIn = isAdminLoggedInUrl(page.url(), cleanShop);
    }
    const result = {
      shop_domain: cleanShop,
      logged_in: loggedIn,
      headless: false,
      url: page.url(),
      profile_dir: profileDir,
      checked_at: new Date().toISOString(),
      next_hint: loggedIn
        ? '一次性登录已完成并保存至独立店铺档案，可见窗口已关闭；后续全程使用无头后台静默执行，零抢鼠标。'
        : '等待登录超时，请重新运行 login 命令并完成 Shopify 后台登录。',
    };
    const evidenceDir = path.join(privateRoot, cleanShop, 'evidence');
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await writeFile(
      path.join(evidenceDir, 'admin-session-status.json'),
      JSON.stringify(result, null, 2),
      { mode: 0o600 },
    );
    return result;
  } finally {
    await context.close();
  }
}

export async function batchUploadFilesHeadless(shop, targetUrl, files, { selector = 'input[type="file"]', privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedFiles = files.map((f) => path.resolve(f));
  if (!resolvedFiles.length) {
    throw new Error('至少需要提供 1 个待上传的本地文件路径');
  }
  const context = await launchPersistentAdmin(cleanShop, { headless: true, privateRoot });
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 35000 });
    await page.waitForTimeout(2000);
    if (!isAdminLoggedInUrl(page.url(), cleanShop)) {
      throw new Error(`独立店铺档案未登录或会话已失效，请先执行一次 admin-session.mjs login ${cleanShop}`);
    }
    const input = page.locator(selector).first();
    await input.waitFor({ state: 'attached', timeout: 15000 });
    // 直接通过 Playwright setInputFiles 一次性批量注入，严禁触发 Windows 原生文件选择弹窗！
    await input.setInputFiles(resolvedFiles);
    await page.waitForTimeout(Math.min(12000, 2500 + resolvedFiles.length * 1000));
    return {
      shop_domain: cleanShop,
      url: page.url(),
      headless: true,
      uploaded_count: resolvedFiles.length,
      files: resolvedFiles.map((f) => path.basename(f)),
      completed_at: new Date().toISOString(),
    };
  } finally {
    await context.close();
  }
}

export async function captureAdminPageHeadless(shop, targetUrl, outDir, { privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  await mkdir(outDir, { recursive: true, mode: 0o700 });
  const context = await launchPersistentAdmin(cleanShop, { headless: true, privateRoot });
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 35000 });
    await page.waitForTimeout(2200);
    const loggedIn = isAdminLoggedInUrl(page.url(), cleanShop);
    const screenshotPath = path.join(outDir, 'admin-capture-1440.png');
    await page.screenshot({ path: screenshotPath, fullPage: true, timeout: 25000 });
    const text = await page.evaluate(() => (document.body?.innerText || '').trim().slice(0, 12000)).catch(() => '');
    const meta = {
      shop_domain: cleanShop,
      logged_in: loggedIn,
      headless: true,
      url: page.url(),
      title: await page.title().catch(() => ''),
      screenshot: screenshotPath,
      text_excerpt: text,
      captured_at: new Date().toISOString(),
    };
    await writeFile(path.join(outDir, 'admin-capture.json'), JSON.stringify(meta, null, 2), { mode: 0o600 });
    return meta;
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
  const [command, shop, ...rest] = argv;
  if (!command || ['--help', '-h', 'help'].includes(command)) {
    console.log([
      '用法: node scripts/admin-session.mjs <status|login|upload-files|capture> <SHOP.myshopify.com> [参数]',
      '  status <SHOP>                                无头静默检查独立店铺档案登录态（零抢鼠标）',
      '  login <SHOP> [--timeout 300]                 仅首次登录时弹出独立窗口，登录后自动关闭并保存会话',
      '  upload-files <SHOP> <ADMIN_URL> <F1> [F2..]  无头批量注入上传图片（不弹 Windows 文件框、零抢鼠标）',
      '  capture <SHOP> <ADMIN_URL> <OUT_DIR>         无头静默读取后台页面原文与截图（零抢鼠标）',
    ].join('\n'));
    process.exit(0);
  }
  const flag = (name) => {
    const idx = rest.indexOf(name);
    return idx >= 0 && idx + 1 < rest.length ? rest[idx + 1] : '';
  };
  let output;
  if (command === 'status') {
    output = await checkAdminSessionStatus(shop);
  } else if (command === 'login') {
    output = await interactiveLoginOnce(shop, { timeoutSeconds: Number(flag('--timeout') || 300) });
  } else if (command === 'upload-files') {
    const [targetUrl, ...files] = rest;
    output = await batchUploadFilesHeadless(shop, targetUrl, files);
  } else if (command === 'capture') {
    const [targetUrl, outDir] = rest;
    output = await captureAdminPageHeadless(shop, targetUrl, outDir);
  } else {
    throw new Error(`未知子命令：${command}`);
  }
  console.log(JSON.stringify(output, null, 2));
}
