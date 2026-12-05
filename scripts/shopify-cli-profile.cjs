// Isolate Shopify CLI's own persisted authentication in the child process.
// Shopify CLI currently derives this preferences directory with node:path.join.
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
syncBuiltinESMExports();
