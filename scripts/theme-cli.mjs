#!/usr/bin/env node
/**
 * ShopifyAI建站助手 — Dawn 在线主题自动化同步工具（彻底砍掉草稿复制/手动传 ZIP/切店无权限报错）
 *
 * 核心能力：
 * 1. 自动补齐 Mac mini M4 (Apple Silicon /opt/homebrew/bin) 与常见 Node/CLI PATH，杜绝找不到 shopify 命令。
 * 2. 优先复用可用授权。新店授权冲突时使用本店独立 CLI 配置，避免清除其他店铺的会话。
 * 3. `ensure-dawn <SHOP>`：
 *    - 若当前在线主题（role: main）已是 Dawn → 直接返回其主题 ID，全程在线操作；
 *    - 若主题库已有未发布的 Dawn → 直接将其发布为在线主题并返回 ID；
 *    - 若店铺未安装 Dawn → 自动安装官方 Dawn（基于官方 GitHub Dawn 模板或本地基线）并立即发布为在线主题！
 * 4. `pull-live <SHOP> <OUT_DIR>`：直接拉取当前在线 Dawn 主题到本地目录供 `factory.py dawn` 生成补丁。
 * 5. `push-live <SHOP> <DIR> [--theme <ID>]`：运行 Theme Check 后直接推送到在线 Dawn 主题（--allow-live --nodelete），
 *    彻底杜绝「编辑被后台拦截 → 让员工手动上传 ZIP 传草稿 → 卡在无法发布」的死循环。
 */
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { mkdir, rm, writeFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { detectSystemBrowserPath, withAdminStartupLock } from './admin-session.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..');
const PRIVATE_ROOT = path.join(ROOT, 'stores-private');
const LOCAL_SHOPIFY_ENTRY = path.join(ROOT, 'node_modules', '@shopify', 'cli', 'bin', 'run.js');
const SHOP_RE = /^[a-z0-9][a-z0-9-]*\.myshopify\.com$/i;
const AUTH_ERROR_RE = /don'?t have permission|not authorized|unauthorized|invalid session|session (?:has )?expired|access denied|forbidden|failed to authenticate|authorization is required|login required|re-?authenticate|different account|no authenticated account found|shopify auth login/i;
const RATE_LIMIT_RE = /\b(?:http\s*)?429\b|too many requests|rate limit(?:ed| exceeded)?/i;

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
  const nvmExtras = [];
  if (process.platform === 'darwin' || process.platform === 'linux') {
    const nvmRoot = path.join(os.homedir(), '.nvm', 'versions', 'node');
    if (existsSync(nvmRoot)) {
      try {
        const versions = readdirSync(nvmRoot).sort().reverse();
        for (const ver of versions) {
          const binDir = path.join(nvmRoot, ver, 'bin');
          if (existsSync(binDir)) {
            nvmExtras.push(binDir);
            break;
          }
        }
      } catch { /* ignore */ }
    }
  }
  const extras = process.platform === 'darwin'
    ? [
      '/opt/homebrew/bin',
      '/opt/homebrew/sbin',
      '/usr/local/bin',
      path.join(os.homedir(), '.volta', 'bin'),
      path.join(os.homedir(), '.fnm', 'current', 'bin'),
      path.join(os.homedir(), '.npm-global', 'bin'),
      ...nvmExtras,
    ]
    : process.platform === 'linux'
      ? ['/usr/local/bin', path.join(os.homedir(), '.local', 'bin'), path.join(os.homedir(), '.volta', 'bin'), ...nvmExtras]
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
  const raw = String(text || '');
  if (RATE_LIMIT_RE.test(raw)) return false;
  return AUTH_ERROR_RE.test(raw);
}

export function isRateLimitError(text) {
  return RATE_LIMIT_RE.test(String(text || ''));
}

export function isDawnThemeName(name) {
  return /\bdawn\b/i.test(String(name || ''));
}

export function parseThemeListJson(stdout) {
  const raw = String(stdout || '').trim();
  if (!raw) return [];
  // Robustly locate the JSON array even when CLI banners/warnings contain `[...]` brackets before JSON.
  let parsed = null;
  for (let i = raw.indexOf('['); i >= 0; i = raw.indexOf('[', i + 1)) {
    const end = raw.lastIndexOf(']');
    if (end <= i) break;
    try {
      const candidate = JSON.parse(raw.slice(i, end + 1));
      if (Array.isArray(candidate)) {
        parsed = candidate;
        break;
      }
    } catch {
      // keep scanning for the real JSON array start
    }
  }
  if (!Array.isArray(parsed)) {
    throw new SyntaxError('未能从 shopify theme list 输出中解析主题 JSON 数组');
  }
  return parsed.map((item) => ({
    id: String(item.id || ''),
    name: String(item.name || ''),
    role: String(item.role || '').toLowerCase(),
  })).filter((item) => item.id);
}

export function authAliasForShop(shop) {
  return normalizeShop(shop).replace(/\.myshopify\.com$/i, '');
}

function npmShopifyEntry(searchPath) {
  if (existsSync(LOCAL_SHOPIFY_ENTRY)) return LOCAL_SHOPIFY_ENTRY;
  if (process.platform === 'win32') return windowsShopifyEntry(searchPath);
  for (const directory of searchPath.split(path.delimiter)) {
    const executable = path.join(directory, 'shopify');
    if (!directory || !existsSync(executable)) continue;
    const entry = realpathSync(executable);
    if (entry.endsWith('/@shopify/cli/bin/run.js')) return entry;
  }
  return '';
}

function pickAuthDebugPortSync() {
  const probe = spawnSync(
    process.execPath,
    ['-e', "const net=require('net');const s=net.createServer();s.listen(0,'127.0.0.1',()=>{console.log(s.address().port);s.close();});"],
    { encoding: 'utf-8', timeout: 3000, windowsHide: true },
  );
  const port = Number(String(probe.stdout || '').trim());
  return Number.isSafeInteger(port) && port > 1024 ? port : 0;
}

function runShopify(args, { cwd = ROOT, timeoutMs = 180000, profileDir = '', privateEntry = '', authShopProfileDir = '', shop = '' } = {}) {
  const env = buildAugmentedEnv();
  const entry = profileDir ? privateEntry : npmShopifyEntry(env.PATH);
  if (process.platform === 'win32' && !entry) {
    return { status: 1, stdout: '', stderr: '', error: '未找到 npm 安装的 Shopify CLI，请自动修复运行环境后重试' };
  }
  const profileArgs = profileDir ? ['--require', path.join(__dirname, 'shopify-cli-profile.cjs')] : [];
  if (profileDir) env.SHOPIFYAI_THEME_PROFILE_DIR = profileDir;
  let authMetaFile = '';
  const adminSessionScript = path.join(__dirname, 'admin-session.mjs');
  if (profileDir && authShopProfileDir && shop) {
    const sysBrowser = detectSystemBrowserPath();
    if (sysBrowser.executablePath) {
      // Stop ONLY THIS store's headless daemon (never other stores!) so its visible isolated
      // Chrome window opens cleanly with THIS store's already-logged-in Shopify cookies.
      if (existsSync(path.join(authShopProfileDir, '.daemon.json'))) {
        spawnSync(process.execPath, [adminSessionScript, 'daemon-stop', shop], {
          cwd: ROOT, env, encoding: 'utf-8', timeout: 12000, windowsHide: true,
        });
      }
      authMetaFile = path.join(profileDir, '.auth-chrome.json');
      env.SHOPIFYAI_AUTH_BROWSER_BIN = sysBrowser.executablePath;
      env.SHOPIFYAI_AUTH_PROFILE_DIR = authShopProfileDir;
      env.SHOPIFYAI_AUTH_META_FILE = authMetaFile;
      const debugPort = pickAuthDebugPortSync();
      if (debugPort > 0) env.SHOPIFYAI_AUTH_DEBUG_PORT = String(debugPort);
    }
  }
  try {
    const res = spawnSync(entry ? process.execPath : 'shopify', entry ? [...profileArgs, entry, ...args] : args, {
      cwd,
      env,
      encoding: 'utf-8',
      // Feed newline so "Press any key to open the login page on your browser" opens immediately without hanging
      input: '\n',
      timeout: timeoutMs,
      maxBuffer: 20 * 1024 * 1024,
      windowsHide: true,
    });
    return {
      status: res.status ?? 1,
      stdout: String(res.stdout || ''),
      stderr: String(res.stderr || ''),
      error: res.error ? String(res.error.message || res.error) : '',
    };
  } finally {
    if (authMetaFile && existsSync(authMetaFile)) {
      spawnSync(process.execPath, [adminSessionScript, 'close-auth-chrome', authMetaFile], {
        cwd: ROOT, env, encoding: 'utf-8', timeout: 10000, windowsHide: true,
      });
    }
  }
}

export function windowsShopifyEntry(searchPath) {
  for (const folder of String(searchPath || '').split(';').filter(Boolean)) {
    const entry = path.join(folder.replace(/^"|"$/g, ''), 'node_modules', '@shopify', 'cli', 'bin', 'run.js');
    if (existsSync(entry)) return entry;
  }
  return '';
}

export function runShopifyWithAuthRecovery(args, opts = {}, run = runShopify) {
  const shop = opts.shop ? normalizeShop(opts.shop) : '';
  if (!shop) throw new Error('主题操作需要明确绑定目标店铺');
  const storeIndex = args.indexOf('--store');
  if (storeIndex < 0 || normalizeShop(args[storeIndex + 1]) !== shop) throw new Error('主题操作的目标店铺与授权范围不符');
  const alias = authAliasForShop(shop);
  const shopDir = path.join(opts.privateRoot || PRIVATE_ROOT, shop);
  const profiles = path.join(shopDir, '.theme-cli-profile');
  const activeFile = path.join(profiles, 'active');
  const privateEntry = opts.privateEntry ?? npmShopifyEntry(buildAugmentedEnv().PATH);
  const permission = (result) => result.status !== 0 && isAuthOrPermissionError(`${result.stderr}\n${result.stdout}\n${result.error}`);
  const stripAuthAlias = (argv) => argv.filter((arg, index) => arg !== '--auth-alias' && argv[index - 1] !== '--auth-alias');
  const noInput = [...args, '--no-input'];
  const isolatedNoInput = [...stripAuthAlias(args), '--no-input'];
  const startIsolatedAuthorization = () => {
    mkdirSync(profiles, { recursive: true, mode: 0o700 });
    const profileDir = mkdtempSync(path.join(profiles, 'session-'));
    const authShopProfileDir = path.join(shopDir, '.chrome-profile');
    const result = run(stripAuthAlias(args), { ...opts, profileDir, privateEntry, authShopProfileDir, shop });
    if (result.status === 0) {
      writeFileSync(activeFile, path.basename(profileDir), { mode: 0o600 });
    } else {
      try { rmSync(profileDir, { recursive: true, force: true }); } catch { /* ignore cleanup error */ }
    }
    return { ...result, auth_recovered: result.status === 0 };
  };
  if (existsSync(activeFile) && privateEntry) {
    const active = readFileSync(activeFile, 'utf-8').trim();
    if (!/^session-[A-Za-z0-9_-]+$/.test(active)) throw new Error('本店主题授权目录记录无效');
    const profileDir = path.join(profiles, active);
    const reused = run(isolatedNoInput, { ...opts, profileDir, privateEntry });
    if (!permission(reused)) return { ...reused, auth_recovered: false };
    return startIsolatedAuthorization();
  }
  const aliased = run(args.includes('--auth-alias') ? noInput : [...noInput, '--auth-alias', alias], opts);
  if (!permission(aliased)) return { ...aliased, auth_recovered: false };
  const existing = args.includes('--auth-alias') ? aliased : run(noInput, opts);
  if (!permission(existing) || !privateEntry) return { ...existing, auth_recovered: false };
  return startIsolatedAuthorization();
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

const DAWN_CACHE_TTL_MS = 7 * 24 * 60 * 60 * 1000;

export function populateDawnFromCache(targetDir, privateRoot = PRIVATE_ROOT, { maxAgeMs = DAWN_CACHE_TTL_MS } = {}) {
  const cacheDir = path.join(privateRoot, '.dawn-cache');
  if (!isCompleteThemeDir(cacheDir)) return false;
  try {
    const info = statSync(path.join(cacheDir, 'layout', 'theme.liquid'));
    if (Date.now() - info.mtimeMs > maxAgeMs) return false;
    mkdirSync(path.dirname(targetDir), { recursive: true, mode: 0o700 });
    cpSync(cacheDir, targetDir, { recursive: true, filter: (src) => path.basename(src) !== '.git' });
    return isCompleteThemeDir(targetDir);
  } catch {
    return false;
  }
}

export function saveDawnToCache(sourceDir, privateRoot = PRIVATE_ROOT) {
  if (!isCompleteThemeDir(sourceDir)) return false;
  const cacheDir = path.join(privateRoot, '.dawn-cache');
  try {
    // Avoid racing concurrent multi-store builds if a fresh valid cache already exists.
    if (isCompleteThemeDir(cacheDir)) {
      const existing = statSync(path.join(cacheDir, 'layout', 'theme.liquid'));
      if (Date.now() - existing.mtimeMs <= DAWN_CACHE_TTL_MS) return true;
    }
    mkdirSync(privateRoot, { recursive: true, mode: 0o700 });
    const staging = mkdtempSync(path.join(privateRoot, '.dawn-cache-stage-'));
    try {
      cpSync(sourceDir, staging, { recursive: true, filter: (src) => path.basename(src) !== '.git' });
      if (existsSync(cacheDir)) rmSync(cacheDir, { recursive: true, force: true });
      renameSync(staging, cacheDir);
      return true;
    } catch {
      rmSync(staging, { recursive: true, force: true });
      return false;
    }
  } catch {
    return false;
  }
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
    // Store does not have Dawn installed yet -> reuse local `.dawn-cache` if fresh (avoids GitHub stalls
    // across Store #2/#3/#4/#5!), otherwise clone official Dawn once, cache it, and publish as live.
    const shopDir = path.join(privateRoot, cleanShop);
    const baseDir = dawnDir ? path.resolve(dawnDir) : path.join(shopDir, 'dawn-source');
    if (!dawnDir && !existsSync(path.join(baseDir, 'layout', 'theme.liquid'))) {
      await mkdir(shopDir, { recursive: true, mode: 0o700 });
      // Remove any stale/empty directory before copying/cloning
      if (existsSync(baseDir)) {
        await rm(baseDir, { recursive: true, force: true }).catch(() => null);
      }
      const reusedCache = populateDawnFromCache(baseDir, privateRoot);
      if (!reusedCache) {
        const env = { ...buildAugmentedEnv(), GIT_TERMINAL_PROMPT: '0', GIT_ASKPASS: '' };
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
        saveDawnToCache(baseDir, privateRoot);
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

const KNOWN_UPSTREAM_DAWN_CLI_LAG_FILTERS = new Set(['applicable_disclosures']);
const CRITICAL_GLOBAL_CHECKS = new Set(['LiquidSyntaxError', 'ValidJSON', 'ValidSchema', 'SyntaxError']);

function listRelativeFiles(dir, base = dir) {
  const out = [];
  if (!existsSync(dir)) return out;
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name.startsWith('.')) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...listRelativeFiles(full, base));
    } else if (entry.isFile()) {
      out.push(path.relative(base, full).split(path.sep).join('/'));
    }
  }
  return out.sort();
}

export function isCompleteThemeDir(dir) {
  return (
    existsSync(path.join(dir, 'layout', 'theme.liquid'))
    && existsSync(path.join(dir, 'locales'))
    && existsSync(path.join(dir, 'config', 'settings_schema.json'))
  );
}

export function resolveBaseThemeDirForPatch(shop, patchDir, privateRoot = PRIVATE_ROOT) {
  const cleanShop = normalizeShop(shop);
  const shopDir = path.join(privateRoot, cleanShop);
  const candidates = [];
  const manifestPaths = [
    path.join(path.dirname(patchDir), 'dawn-patch-manifest.json'),
    path.join(shopDir, 'dawn-patch-manifest.json'),
  ];
  for (const mp of manifestPaths) {
    if (existsSync(mp)) {
      try {
        const m = JSON.parse(readFileSync(mp, 'utf-8'));
        if (m.base_dir) candidates.push(path.resolve(m.base_dir));
      } catch { /* ignore malformed manifest */ }
    }
  }
  for (const name of ['dawn-base', 'dawn-live', 'dawn-source']) {
    candidates.push(path.join(path.dirname(patchDir), name));
    candidates.push(path.join(shopDir, name));
  }
  for (const cand of candidates) {
    if (cand && cand !== patchDir && isCompleteThemeDir(cand)) {
      return cand;
    }
  }
  return '';
}

export function stageThemeForPush(shop, themeDir, { privateRoot = PRIVATE_ROOT } = {}) {
  const resolvedDir = path.resolve(themeDir);
  if (isCompleteThemeDir(resolvedDir)) {
    return {
      pushDir: resolvedDir,
      isPartialPatch: false,
      onlyFiles: [],
      staged: false,
      baseDir: '',
    };
  }
  const baseDir = resolveBaseThemeDirForPatch(shop, resolvedDir, privateRoot);
  if (!baseDir) {
    throw new Error(
      `待推送目录为增量补丁目录（缺少 locales/ 或完整 Dawn 基线），且未找到本地 dawn-base/dawn-live 基线目录：${resolvedDir}`
    );
  }
  const patchFiles = listRelativeFiles(resolvedDir);
  if (!patchFiles.length) {
    throw new Error(`补丁目录为空，无文件可推送：${resolvedDir}`);
  }
  const shopDir = path.join(privateRoot, normalizeShop(shop));
  mkdirSync(shopDir, { recursive: true, mode: 0o700 });
  const stageDir = mkdtempSync(path.join(shopDir, '.theme-push-stage-'));
  try {
    cpSync(baseDir, stageDir, {
      recursive: true,
      filter: (src) => path.basename(src) !== '.git',
    });
    cpSync(resolvedDir, stageDir, { recursive: true, force: true });
  } catch (error) {
    rmSync(stageDir, { recursive: true, force: true });
    throw error;
  }
  return {
    pushDir: stageDir,
    isPartialPatch: true,
    onlyFiles: patchFiles,
    staged: true,
    baseDir,
  };
}

export function filterBlockingThemeCheckOffenses(jsonStdout, pushDir, onlyFiles = []) {
  const raw = String(jsonStdout || '').trim();
  if (!raw) return null;
  let parsed = null;
  for (let i = raw.indexOf('['); i >= 0; i = raw.indexOf('[', i + 1)) {
    const end = raw.lastIndexOf(']');
    if (end <= i) break;
    try {
      const cand = JSON.parse(raw.slice(i, end + 1));
      if (Array.isArray(cand)) {
        parsed = cand;
        break;
      }
    } catch { /* scan next */ }
  }
  if (!Array.isArray(parsed)) return null;
  const resolvedRoot = path.resolve(pushDir);
  const patchedSet = new Set(onlyFiles.map((f) => String(f).replace(/^\/+/, '')));
  const blocking = [];
  for (const fileEntry of parsed) {
    const relPath = path.relative(resolvedRoot, path.resolve(String(fileEntry.path || ''))).split(path.sep).join('/');
    const isPatched = !patchedSet.size || patchedSet.has(relPath);
    for (const off of fileEntry.offenses || []) {
      const sev = String(off.severity ?? '').toLowerCase();
      if (sev !== 'error' && sev !== '0') continue;
      const checkName = String(off.check || '');
      const msg = String(off.message || '');
      // Official Dawn 16.2+ uses `applicable_disclosures` in untouched upstream snippets, which Shopify CLI 4.9.4
      // Theme Check flags as UnknownFilter. Never block pushes on untouched upstream Dawn CLI schema lag.
      if (
        !patchedSet.has(relPath)
        && checkName === 'UnknownFilter'
        && [...KNOWN_UPSTREAM_DAWN_CLI_LAG_FILTERS].some((f) => msg.includes(f))
      ) {
        continue;
      }
      if (isPatched || CRITICAL_GLOBAL_CHECKS.has(checkName)) {
        blocking.push({ path: relPath, check: checkName, message: msg, line: off.start_row ?? 0 });
      }
    }
  }
  return blocking;
}

export function pushLiveTheme(shop, themeDir, { themeId = '', skipCheck = false, privateRoot = PRIVATE_ROOT } = {}) {
  const cleanShop = normalizeShop(shop);
  const resolvedDir = path.resolve(themeDir);
  if (!existsSync(resolvedDir)) {
    throw new Error(`待推送主题目录不存在：${resolvedDir}`);
  }
  const staged = stageThemeForPush(cleanShop, resolvedDir, { privateRoot });
  try {
    if (!skipCheck) {
      const check = runShopify(['theme', 'check', '--path', staged.pushDir, '--fail-level', 'error', '-o', 'json'], { timeoutMs: 120000 });
      if (check.status !== 0) {
        const blocking = filterBlockingThemeCheckOffenses(check.stdout, staged.pushDir, staged.onlyFiles);
        if (blocking === null) {
          const checkOutput = `${check.stdout}\n${check.stderr}`.trim().slice(0, 4000);
          throw new Error(`Shopify Theme Check 发现致命语法错误，已中止推送：\n${checkOutput}`);
        }
        if (blocking.length > 0) {
          const summary = blocking.slice(0, 10).map((b) => `- ${b.path}:${b.line} [${b.check}] ${b.message}`).join('\n');
          throw new Error(`Shopify Theme Check 发现 ${blocking.length} 个致命语法/补丁错误，已中止推送：\n${summary}`);
        }
      }
    }
    // The live role may change while Theme Check runs or while an employee is working in Shopify.
    const targetId = resolveLivePushTarget(listThemes(cleanShop), themeId);
    const pushArgs = [
      'theme', 'push', '--store', cleanShop, '--theme', targetId, '--allow-live', '--nodelete', '--path', staged.pushDir,
    ];
    if (staged.isPartialPatch && staged.onlyFiles.length > 0) {
      for (const rel of staged.onlyFiles) {
        pushArgs.push('--only', rel);
      }
    }
    const push = runShopifyWithAuthRecovery(pushArgs, { shop: cleanShop, timeoutMs: 240000 });
    if (push.status !== 0) {
      throw new Error(`推送到在线 Dawn 主题失败：${(push.stderr || push.stdout || push.error).trim()}`);
    }
    return {
      shop_domain: cleanShop,
      theme_id: targetId,
      role: 'main',
      path: resolvedDir,
      staged_from_patch: staged.staged,
      pushed_files_count: staged.isPartialPatch ? staged.onlyFiles.length : null,
      auth_recovered: push.auth_recovered,
      theme_check_passed: !skipCheck,
      pushed_at: new Date().toISOString(),
    };
  } finally {
    if (staged.staged) {
      rmSync(staged.pushDir, { recursive: true, force: true });
    }
  }
}

export function resolveLivePushTarget(info, expectedId = '') {
  const liveId = info.live_theme?.id;
  if (!liveId || !info.live_is_dawn) {
    throw new Error('当前在线主题未识别为 Dawn。请重新读取主题状态后继续装修。');
  }
  const requested = String(expectedId || '').trim();
  if (requested && requested !== liveId) {
    throw new Error(`在线主题已切换（原主题 ${requested}，当前 ${liveId}），请重新读取当前在线 Dawn 后继续装修。`);
  }
  return liveId;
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
  const output = await withAdminStartupLock(shop, PRIVATE_ROOT, 390000, () => {
    if (command === 'list') return listThemes(shop);
    if (command === 'ensure-dawn') return ensureLiveDawnTheme(shop, { dawnDir: flag('--dawn-dir') });
    if (command === 'pull-live') return pullLiveTheme(shop, rest[0], { themeId: flag('--theme') });
    if (command === 'push-live') return pushLiveTheme(shop, rest[0], { themeId: flag('--theme'), skipCheck: rest.includes('--skip-check') });
    throw new Error(`未知子命令：${command}`);
  });
  console.log(JSON.stringify(output, null, 2));
}
