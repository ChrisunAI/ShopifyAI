// Isolate Shopify CLI's own persisted authentication in the child process, AND when
// SHOPIFYAI_AUTH_BROWSER_BIN + SHOPIFYAI_AUTH_PROFILE_DIR are provided, route Shopify's
// device-code OAuth link straight into THIS store's own isolated Chrome profile (never the
// shared system browser that may be signed into another store's Shopify account!).
const childProcess = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { syncBuiltinESMExports } = require('node:module');
const { createHash } = require('node:crypto');

const root = process.env.SHOPIFYAI_THEME_PROFILE_DIR;
if (!root || !path.isAbsolute(root)) throw new Error('Missing private theme authorization directory');
process.umask(0o077);
const join = path.join;
path.join = (...parts) => {
  const value = join(...parts);
  const preferencePackage = 'shopify-cli-kit-nodejs';
  const isVendorPath = parts.at(-1) === preferencePackage
    || (parts.at(-2) === preferencePackage && parts.at(-1) === 'Config');
  if (!isVendorPath) return value;
  const location = createHash('sha256').update(value).digest('hex').slice(0, 16);
  return join(root, location);
};

const authBrowserBin = (process.env.SHOPIFYAI_AUTH_BROWSER_BIN || '').trim();
const authProfileDir = (process.env.SHOPIFYAI_AUTH_PROFILE_DIR || '').trim();
const authMetaFile = (process.env.SHOPIFYAI_AUTH_META_FILE || '').trim();

function extractShopifyAuthUrl(command, args) {
  const cmdBase = path.basename(String(command || '')).toLowerCase();
  const isOpener = cmdBase === 'open' || cmdBase === 'xdg-open'
    || cmdBase === 'cmd' || cmdBase === 'cmd.exe'
    || cmdBase === 'powershell' || cmdBase === 'powershell.exe';
  if (!isOpener || !Array.isArray(args)) return '';
  for (const item of args) {
    const clean = String(item || '').replace(/\^&/g, '&').replace(/^"|"$/g, '');
    if (/^https:\/\/accounts\.shopify\.com\//i.test(clean)) return clean;
  }
  return '';
}

function buildIsolatedAuthBrowserArgs(profileDir, port, targetUrl) {
  const browserArgs = [
    `--user-data-dir=${profileDir}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--window-size=1280,880',
  ];
  if (port > 0) {
    browserArgs.push('--remote-debugging-address=127.0.0.1', `--remote-debugging-port=${port}`);
  }
  if (process.platform === 'darwin' || process.platform === 'linux') {
    // Match admin-session.mjs keychain flags so THIS store's already-logged-in Shopify cookies decrypt cleanly!
    browserArgs.push('--password-store=basic', '--use-mock-keychain', '--disable-sync');
  }
  browserArgs.push(targetUrl);
  return browserArgs;
}

if (authBrowserBin && authProfileDir && path.isAbsolute(authProfileDir)) {
  const origSpawn = childProcess.spawn;
  childProcess.spawn = function patchedSpawn(command, args, options) {
    const authUrl = extractShopifyAuthUrl(command, Array.isArray(args) ? args : []);
    if (!authUrl) {
      return origSpawn.apply(this, arguments);
    }
    try {
      fs.mkdirSync(authProfileDir, { recursive: true, mode: 0o700 });
    } catch { /* ignore */ }
    const debugPort = Number(process.env.SHOPIFYAI_AUTH_DEBUG_PORT || 0);
    const chromeArgs = buildIsolatedAuthBrowserArgs(authProfileDir, debugPort, authUrl);
    const chromeOpts = { detached: true, stdio: 'ignore' };
    const child = origSpawn.call(this, authBrowserBin, chromeArgs, chromeOpts);
    if (authMetaFile && child && child.pid) {
      try {
        fs.writeFileSync(
          authMetaFile,
          JSON.stringify({ pid: child.pid, port: debugPort, profile_dir: authProfileDir, url: authUrl }, null, 2),
          { mode: 0o600 },
        );
      } catch { /* ignore */ }
    }
    return child;
  };
}

syncBuiltinESMExports();
