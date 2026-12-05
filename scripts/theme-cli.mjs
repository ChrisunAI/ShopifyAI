#!/usr/bin/env node
/**
 * ShopifyAI建站助手 — Dawn 在线主题自动化同步工具（彻底砍掉草稿复制/手动传 ZIP/切店无权限报错）
 *
 * 核心能力：
 * 1. 自动补齐 Mac mini M4 (Apple Silicon /opt/homebrew/bin) 与常见 Node/CLI PATH，杜绝找不到 shopify 命令。
 * 2. 自动检测 Shopify CLI 是否因切换新店铺出现「无权限 / 账户不匹配」报错；一旦命中，自动执行
 *    `shopify auth logout` 后重新拉起当前目标店铺的标准登录授权，严禁把 PowerShell 或终端命令丢给员工。
 * 3. `ensure-dawn <SHOP>`：
 *    - 若当前在线主题（role: main）已是 Dawn → 直接返回其主题 ID，全程在线操作；
 *    - 若主题库已有未发布的 Dawn → 直接将其发布为在线主题并返回 ID；
 *    - 若店铺未安装 Dawn → 自动安装官方 Dawn（基于官方 GitHub Dawn 模板或本地基线）并立即发布为在线主题！
 * 4. `pull-live <SHOP> <OUT_DIR>`：直接拉取当前在线 Dawn 主题到本地目录供 `factory.py dawn` 生成补丁。
 * 5. `push-live <SHOP> <DIR> [--theme <ID>]`：运行 Theme Check 后直接推送到在线 Dawn 主题（--allow-live --nodelete），
 *    彻底杜绝「编辑被后台拦截 → 让员工手动上传 ZIP 传草稿 → 卡在无法发布」的死循环。
 */
import { existsSync } from 'node:fs';
import { mkdir, rm, writeFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..');
const PRIVATE_ROOT = path.join(ROOT, 'stores-private');
const SHOP_RE = /^[a-z0-9][a-z0-9-]*\.myshopify\.com$/i;
const AUTH_ERROR_RE = /don'?t have permission|not authorized|unauthorized|invalid session|expired|access denied|forbidden|store .* not found|failed to authenticate|login required|re-?authenticate|different account/i;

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
      // fall through
    }
  }
  const clean = raw.trim().toLowerCase();
  if (!SHOP_RE.test(clean)) {
    throw new Error(`店铺域名必须为完整的 myshopify.com 格式（或 admin.shopify.com/store/<店铺> 网址），收到：${shop}`);
  }
  return clean;
}

export function buildAugmentedEnv(baseEnv = process.env) {
  const env = { ...baseEnv };
  const sep = process.platform === 'win32' ? ';' : ':';
  const existing = String(env.PATH || '').split(sep).filter(Boolean);
  const extras = process.platform === 'darwin'
    ? [
      '/opt/homebrew/bin',
      '/opt/homebrew/sbin',
      '/usr/local/bin',
      path.join(os.homedir(), '.volta', 'bin'),
      path.join(os.homedir(), '.fnm', 'current', 'bin'),
      path.join(os.homedir(), '.npm-global', 'bin'),
    ]
    : process.platform === 'linux'
      ? ['/usr/local/bin', path.join(os.homedir(), '.local', 'bin'), path.join(os.homedir(), '.volta', 'bin')]
      : [];
  const merged = [];
  for (const dir of [...extras, ...existing]) {
    if (dir && !merged.includes(dir)) merged.push(dir);
  }
  env.PATH = merged.join(sep);
  env.SHOPIFY_FLAG_NO_COLOR = '1';
  return env;
}

export function isAuthOrPermissionError(text) {
  return AUTH_ERROR_RE.test(String(text || ''));
}

export function isDawnThemeName(name) {
  return /\bdawn\b/i.test(String(name || ''));
}

export function parseThemeListJson(stdout) {
  const raw = String(stdout || '').trim();
  if (!raw) return [];
  const start = raw.indexOf('[');
  const end = raw.lastIndexOf(']');
  const slice = start >= 0 && end > start ? raw.slice(start, end + 1) : raw;
  const parsed = JSON.parse(slice);
  if (!Array.isArray(parsed)) return [];
  return parsed.map((item) => ({
    id: String(item.id || ''),
    name: String(item.name || ''),
    role: String(item.role || '').toLowerCase(),
  })).filter((item) => item.id);
}

export function authAliasForShop(shop) {
  return normalizeShop(shop).replace(/\.myshopify\.com$/i, '');
}

function runShopify(args, { cwd = ROOT, timeoutMs = 180000 } = {}) {
  const env = buildAugmentedEnv();
  const cmd = process.platform === 'win32' ? 'shopify.cmd' : 'shopify';
  const res = spawnSync(cmd, args, {
    cwd,
    env,
    encoding: 'utf-8',
    // Feed newline so "Press any key to open the login page on your browser" opens immediately without hanging
    input: '\n',
    timeout: timeoutMs,
    maxBuffer: 20 * 1024 * 1024,
  });
  return {
    status: res.status ?? 1,
    stdout: String(res.stdout || ''),
    stderr: String(res.stderr || ''),
    error: res.error ? String(res.error.message || res.error) : '',
  };
}

/**
 * Execute a Shopify CLI command with per-store `--auth-alias` isolation + automatic auth recovery:
 * 1. Every store uses its own `--auth-alias <store_handle>` so switching between stores on the same
 *    Mac mini M4 never invalidates or clashes with another store's login!
 * 2. If CLI still fails with permission/account mismatch, automatically runs `shopify auth logout`
 *    and retries once so browser OAuth opens cleanly — NEVER dumping CLI/PowerShell commands to employees.
 */
function runShopifyWithAuthRecovery(args, opts = {}) {
  const shop = opts.shop ? normalizeShop(opts.shop) : '';
  const effectiveArgs = shop && !args.includes('--auth-alias')
    ? [...args, '--auth-alias', authAliasForShop(shop)]
    : args;
  let res = runShopify(effectiveArgs, opts);
  if (res.status === 0) return { ...res, auth_recovered: false };
  const combined = `${res.stderr}\n${res.stdout}\n${res.error}`;
  if (isAuthOrPermissionError(combined)) {
    runShopify(['auth', 'logout'], { cwd: opts.cwd || ROOT, timeoutMs: 30000 });
    res = runShopify(effectiveArgs, opts);
    return { ...res, auth_recovered: true };
  }
  return { ...res, auth_recovered: false };
}

export function listThemes(shop) {
  const cleanShop = normalizeShop(shop);
  const res = runShopifyWithAuthRecovery(['theme', 'list', '--store', cleanShop, '--json'], { shop: cleanShop });
  if (res.status !== 0) {
    throw new Error(`读取店铺主题列表失败（已自动尝试切换授权）：${(res.stderr || res.stdout || res.error).trim()}`);
  }
  const themes = parseThemeListJson(res.stdout);
  const liveTheme = themes.find((t) => t.role === 'live' || t.role === 'main') || null;
  const dawnThemes = themes.filter((t) => isDawnThemeName(t.name));
  return {
    shop_domain: cleanShop,
    auth_alias: authAliasForShop(cleanShop),
    auth_recovered: res.auth_recovered,
    live_theme: liveTheme,
    live_is_dawn: Boolean(liveTheme && isDawnThemeName(liveTheme.name)),
    dawn_themes: dawnThemes,
    themes,
    checked_at: new Date().toISOString(),
  };
}

export async function ensureMinimalThemeStubDir(shop, privateRoot = PRIVATE_ROOT) {
  // `shopify theme publish` in CLI v4 validates that `--path` matches the default Shopify theme
  // folder structure even when publishing a remote theme ID. Create a tiny valid stub dir inside
  // the store's private folder so `publish` never fails with "not a Shopify theme directory".
  const stubDir = path.join(privateRoot, normalizeShop(shop), '.theme-publish-stub');
  for (const sub of ['assets', 'config', 'layout', 'locales', 'sections', 'snippets', 'templates']) {
    await mkdir(path.join(stubDir, sub), { recursive: true, mode: 0o700 });
  }
  const themeLiquid = path.join(stubDir, 'layout', 'theme.liquid');
  if (!existsSync(themeLiquid)) {
    await writeFile(themeLiquid, '<!doctype html><html><head>{{ content_for_header }}</head><body>{{ content_for_layout }}</body></html>\n', { mode: 0o600 });
  }
  const settingsSchema = path.join(stubDir, 'config', 'settings_schema.json');
  if (!existsSync(settingsSchema)) {
    await writeFile(settingsSchema, '[{"name":"theme_info","theme_name":"Dawn","theme_version":"15.0.0","theme_author":"Shopify","theme_documentation_url":"https://help.shopify.com","theme_support_url":"https://help.shopify.com"}]\n', { mode: 0o600 });
  }
  return stubDir;
}

export async function ensureLiveDawnTheme(shop, { dawnDir = '', privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  let info = listThemes(cleanShop);
  let actionTaken = 'already_live_dawn';

  if (info.live_is_dawn && info.live_theme) {
    actionTaken = 'already_live_dawn';
  } else if (info.dawn_themes.length > 0) {
    const targetDawn = info.dawn_themes[0];
    const stubDir = await ensureMinimalThemeStubDir(cleanShop, privateRoot);
    const pub = runShopifyWithAuthRecovery([
      'theme', 'publish', '--store', cleanShop, '--theme', targetDawn.id, '--force', '--path', stubDir,
    ], { shop: cleanShop });
    if (pub.status !== 0) {
      throw new Error(`自动启用已有 Dawn 主题失败：${(pub.stderr || pub.stdout || pub.error).trim()}`);
    }
    actionTaken = 'published_existing_dawn_to_live';
    info = listThemes(cleanShop);
  } else {
    // Store does not have Dawn installed yet -> download official Dawn cleanly and publish as live in one atomic step (--publish)
    const shopDir = path.join(privateRoot, cleanShop);
    const baseDir = dawnDir ? path.resolve(dawnDir) : path.join(shopDir, 'dawn-source');
    if (!dawnDir && !existsSync(path.join(baseDir, 'layout', 'theme.liquid'))) {
      await mkdir(shopDir, { recursive: true, mode: 0o700 });
      // Remove any stale/empty directory before cloning (git clone & shopify theme init fail on pre-existing dirs)
      if (existsSync(baseDir)) {
        await rm(baseDir, { recursive: true, force: true }).catch(() => null);
      }
      const env = buildAugmentedEnv();
      const gitRes = spawnSync('git', ['clone', '--depth', '1', 'https://github.com/Shopify/dawn.git', baseDir], {
        cwd: shopDir,
        env,
        encoding: 'utf-8',
        timeout: 180000,
      });
      if ((gitRes.status ?? 1) !== 0 || !existsSync(path.join(baseDir, 'layout', 'theme.liquid'))) {
        if (existsSync(baseDir)) {
          await rm(baseDir, { recursive: true, force: true }).catch(() => null);
        }
        const initRes = runShopify([
          'theme', 'init', path.basename(baseDir), '--path', shopDir,
          '--clone-url', 'https://github.com/Shopify/dawn.git', '--latest',
        ], {
          cwd: shopDir,
          timeoutMs: 180000,
        });
        if (initRes.status !== 0 && !existsSync(path.join(baseDir, 'layout', 'theme.liquid'))) {
          throw new Error(`自动下载官方 Dawn 主题失败：${(initRes.stderr || initRes.stdout || gitRes.stderr || initRes.error).trim()}`);
        }
      }
    }
    const pushRes = runShopifyWithAuthRecovery([
      'theme', 'push', '--store', cleanShop, '--path', baseDir, '--unpublished', '--theme', 'Dawn', '--publish', '--json',
    ], { shop: cleanShop, timeoutMs: 240000 });
    if (pushRes.status !== 0) {
      throw new Error(`自动安装并发布 Dawn 主题到店铺失败：${(pushRes.stderr || pushRes.stdout || pushRes.error).trim()}`);
    }
    actionTaken = 'installed_and_published_dawn_to_live';
    info = listThemes(cleanShop);
  }

  const result = {
    shop_domain: cleanShop,
    action_taken: actionTaken,
    live_theme: info.live_theme,
    live_is_dawn: info.live_is_dawn,
    theme_id: info.live_theme?.id || '',
    theme_name: info.live_theme?.name || '',
    role: 'main',
    checked_at: new Date().toISOString(),
  };
  const evidenceDir = path.join(privateRoot, cleanShop, 'evidence');
  await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
  await writeFile(path.join(evidenceDir, 'live-dawn-theme.json'), JSON.stringify(result, null, 2), { mode: 0o600 });
  return result;
}

export async function pullLiveTheme(shop, outDir, { themeId = '' } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedOut = path.resolve(outDir);
  await mkdir(resolvedOut, { recursive: true, mode: 0o700 });
  let targetId = String(themeId || '').trim();
  if (!targetId) {
    const info = listThemes(cleanShop);
    if (!info.live_theme?.id) {
      throw new Error('未能读取当前在线主题 ID');
    }
    targetId = info.live_theme.id;
  }
  // Note: `shopify theme pull` in CLI v4 does NOT have a `--force` flag; `--theme <id> --path <dir>` is non-interactive.
  const res = runShopifyWithAuthRecovery([
    'theme', 'pull', '--store', cleanShop, '--theme', targetId, '--path', resolvedOut,
  ], { shop: cleanShop, timeoutMs: 240000 });
  if (res.status !== 0) {
    throw new Error(`拉取在线主题失败：${(res.stderr || res.stdout || res.error).trim()}`);
  }
  return {
    shop_domain: cleanShop,
    theme_id: targetId,
    role: 'main',
    path: resolvedOut,
    auth_recovered: res.auth_recovered,
    pulled_at: new Date().toISOString(),
  };
}

export function pushLiveTheme(shop, themeDir, { themeId = '', skipCheck = false } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedDir = path.resolve(themeDir);
  if (!existsSync(resolvedDir)) {
    throw new Error(`待推送主题目录不存在：${resolvedDir}`);
  }
  let targetId = String(themeId || '').trim();
  if (!targetId) {
    const info = listThemes(cleanShop);
    if (!info.live_theme?.id) {
      throw new Error('未能读取当前在线主题 ID');
    }
    targetId = info.live_theme.id;
  }
  let checkOutput = '';
  if (!skipCheck) {
    const check = runShopify(['theme', 'check', '--path', resolvedDir, '--fail-level', 'error'], { timeoutMs: 120000 });
    checkOutput = `${check.stdout}\n${check.stderr}`.trim().slice(0, 4000);
    if (check.status !== 0) {
      throw new Error(`Shopify Theme Check 发现致命语法错误，已中止推送：\n${checkOutput}`);
    }
  }
  const push = runShopifyWithAuthRecovery([
    'theme', 'push', '--store', cleanShop, '--theme', targetId, '--allow-live', '--nodelete', '--path', resolvedDir,
  ], { shop: cleanShop, timeoutMs: 240000 });
  if (push.status !== 0) {
    throw new Error(`推送到在线 Dawn 主题失败：${(push.stderr || push.stdout || push.error).trim()}`);
  }
  return {
    shop_domain: cleanShop,
    theme_id: targetId,
    role: 'main',
    path: resolvedDir,
    auth_recovered: push.auth_recovered,
    theme_check_passed: !skipCheck,
    pushed_at: new Date().toISOString(),
  };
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
      '用法: node scripts/theme-cli.mjs <list|ensure-dawn|pull-live|push-live> <SHOP.myshopify.com> [参数]',
      '  list <SHOP>                                   列出店铺全部主题并自动处理切店 CLI 权限切换',
      '  ensure-dawn <SHOP> [--dawn-dir DIR]           检测在线主题是否为 Dawn；否则自动安装并直接发布为在线主题',
      '  pull-live <SHOP> <OUT_DIR> [--theme ID]       直接拉取在线 Dawn 主题到本地目录',
      '  push-live <SHOP> <DIR> [--theme ID]           经 Theme Check 后直接推送到在线 Dawn 主题（零草稿、零手动 ZIP）',
    ].join('\n'));
    process.exit(0);
  }
  const flag = (name) => {
    const idx = rest.indexOf(name);
    return idx >= 0 && idx + 1 < rest.length ? rest[idx + 1] : '';
  };
  let output;
  if (command === 'list') {
    output = listThemes(shop);
  } else if (command === 'ensure-dawn') {
    output = await ensureLiveDawnTheme(shop, { dawnDir: flag('--dawn-dir') });
  } else if (command === 'pull-live') {
    output = await pullLiveTheme(shop, rest[0], { themeId: flag('--theme') });
  } else if (command === 'push-live') {
    output = pushLiveTheme(shop, rest[0], { themeId: flag('--theme'), skipCheck: rest.includes('--skip-check') });
  } else {
    throw new Error(`未知子命令：${command}`);
  }
  console.log(JSON.stringify(output, null, 2));
}
