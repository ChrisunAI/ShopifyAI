#!/usr/bin/env bash
set -euo pipefail

# ShopifyAI建站助手 — Mac mini M4 (Apple Silicon macOS) / Linux 一键环境检查与安装脚本
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

NO_UPDATE=0
for arg in "$@"; do
  if [ "$arg" = "--no-update" ]; then
    NO_UPDATE=1
  fi
done

if [ "$NO_UPDATE" -eq 0 ] && [ -e "$PROJECT_ROOT/.git" ] && command -v git >/dev/null 2>&1; then
  if [ "$(git branch --show-current)" = "main" ] && [ -z "$(git status --porcelain)" ]; then
    echo "[0/5] 正在同步 GitHub 最新版本（不触碰 stores-private 店铺数据）..."
    if GIT_TERMINAL_PROMPT=0 git pull --ff-only origin main >/dev/null 2>&1; then
      echo "[0/5] 已同步至最新代码。"
    else
      echo "[0/5] GitHub 同步未完成，接下来检查本地版本。"
    fi
  else
    echo "[0/5] 当前分支或本地改动需要保留，接下来检查本地版本。"
  fi
fi

CURRENT_VERSION="$(cat "$PROJECT_ROOT/VERSION" 2>/dev/null | tr -d '[:space:]' || echo unknown)"

# 自动补齐 Apple Silicon Homebrew 与常见 Node 版本管理器路径（含 nvm）
NVM_BIN=""
if [ -d "$HOME/.nvm/versions/node" ]; then
  LATEST_NVM="$(ls -1 "$HOME/.nvm/versions/node" 2>/dev/null | sort -V | tail -n 1 || true)"
  if [ -n "$LATEST_NVM" ] && [ -d "$HOME/.nvm/versions/node/$LATEST_NVM/bin" ]; then
    NVM_BIN="$HOME/.nvm/versions/node/$LATEST_NVM/bin:"
  fi
fi
export PATH="/opt/homebrew/opt/node@22/bin:/usr/local/opt/node@22/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:$HOME/.volta/bin:$HOME/.fnm/current/bin:$HOME/.npm-global/bin:${NVM_BIN}$PATH"

echo "=== ShopifyAI建站助手 v${CURRENT_VERSION} — Mac mini M4 (macOS) 一键环境检查与安装 ==="
echo "项目目录: $PROJECT_ROOT"
echo "系统架构: $(uname -s) $(uname -m)"

# 1. 检查 Python 3.10+
if ! command -v python3 >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "[1/5] 正在通过 Homebrew 安装 Python 3..."
    brew install python
  else
    echo "错误：未检测到 python3（需要 Python 3.10+），请先安装 Homebrew 或 Python 3。" >&2
    exit 1
  fi
fi
python3 -c 'import sys; assert sys.version_info >= (3, 10), f"Python 过低: {sys.version}"'
echo "[1/5] Python 已就绪: $(python3 --version) ($(command -v python3))"

# 2. Shopify CLI 4 需要 Node.js 22.12+
node_ready() {
  command -v npm >/dev/null 2>&1 && node -e 'const [major, minor] = process.versions.node.split(".").map(Number); process.exit(major > 22 || (major === 22 && minor >= 12) ? 0 : 1)' 2>/dev/null
}
if ! node_ready; then
  if command -v brew >/dev/null 2>&1; then
    echo "[2/5] 正在通过 Homebrew 准备 Node.js 22..."
    brew install node@22
    export PATH="$(brew --prefix node@22)/bin:$PATH"
    hash -r
  else
    echo "需要 Node.js 22.12 或更新版本与 npm，请由管理员补齐本机环境。" >&2
    exit 1
  fi
fi
if ! node_ready; then
  echo "Node.js 或 npm 环境校验未通过。" >&2
  exit 1
fi
echo "[2/5] Node.js 已就绪: $(node -v) ($(command -v node))"

# 3. 检查本机 Google Chrome（优先固定使用本机 Chrome，避免 Keychain Cookie 加密错位）
HAS_CHROME=0
if [ -f "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ] || [ -f "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" ] || command -v google-chrome >/dev/null 2>&1; then
  HAS_CHROME=1
  echo "[3/5] 检测到本机浏览器，跳过下载 Chromium。"
else
  echo "[3/5] 提示：未检测到 /Applications/Google Chrome.app，建议安装 Google Chrome 以获得最稳定的单次登录持久化。"
fi

# 4. 两个依赖在同一次 npm 安装中写入项目，避免全局版本或缓存影响
if [ ! -f "$PROJECT_ROOT/node_modules/playwright/index.mjs" ] || ! node -e 'process.exit(require("./node_modules/@shopify/cli/package.json").version === "4.9.4" ? 0 : 1)' 2>/dev/null; then
  echo "[4/5] 安装项目内 Playwright 和 Shopify CLI 4.9.4..."
  PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --no-save --no-package-lock --no-audit --no-fund playwright @shopify/cli@4.9.4
fi
if [ "$HAS_CHROME" -eq 0 ]; then
  "$PROJECT_ROOT/node_modules/.bin/playwright" install chromium
fi
echo "[4/5] 项目内 Playwright 已就绪。"

# 5. 实际执行项目安装的 Shopify CLI
SHOPIFY_VERSION="$(node "$PROJECT_ROOT/node_modules/@shopify/cli/bin/run.js" version)"
echo "[5/5] Shopify CLI 已就绪: $SHOPIFY_VERSION"

echo ""
echo "=== 运行环境自检 (factory.py doctor) ==="
python3 scripts/factory.py doctor --require-ready
python3 scripts/factory.py menu
echo ""
echo "安装与自检完成！在 Codex 打开本文件夹，直接输入「开始建站」即可使用。"
