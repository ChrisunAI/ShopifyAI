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

# 若当前目录是 Git 克隆且工作区干净，自动拉取最新 origin/main（绝不触碰 .gitignore 内的 stores-private）
if [ "$NO_UPDATE" -eq 0 ] && [ -d "$PROJECT_ROOT/.git" ] && command -v git >/dev/null 2>&1; then
  if git diff --quiet 2>/dev/null && git diff --cached --quiet 2>/dev/null; then
    echo "[0/5] 正在同步 GitHub 最新版本（不触碰 stores-private 店铺数据）..."
    if GIT_TERMINAL_PROMPT=0 git pull --ff-only origin main >/dev/null 2>&1; then
      echo "[0/5] 已同步至最新代码。"
    else
      echo "[0/5] 跳过在线同步（离线、未认证或当前分支未跟踪 origin/main），继续使用本地版本。"
    fi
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
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:$HOME/.volta/bin:$HOME/.fnm/current/bin:$HOME/.npm-global/bin:${NVM_BIN}$PATH"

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

# 2. 检查 Node.js 18+
if ! command -v node >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "[2/5] 正在通过 Homebrew 安装 Node.js LTS..."
    brew install node
  else
    echo "错误：未检测到 Node.js（需要 Node.js 18+），请安装 Node.js LTS。" >&2
    exit 1
  fi
fi
echo "[2/5] Node.js 已就绪: $(node -v) ($(command -v node))"

# 3. 检查本机 Google Chrome（优先固定使用本机 Chrome，避免 Keychain Cookie 加密错位）
HAS_CHROME=0
if [ -f "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ] || command -v google-chrome >/dev/null 2>&1; then
  HAS_CHROME=1
  echo "[3/5] 检测到本机 Google Chrome：后台静默登录与无头巡检将固定复用本机 Chrome（免下 300MB Chromium 且登录态稳固）。"
else
  echo "[3/5] 提示：未检测到 /Applications/Google Chrome.app，建议安装 Google Chrome 以获得最稳定的单次登录持久化。"
fi

# 4. 在项目内安装 Playwright（落地到 node_modules，杜绝依赖临时 ~/.npm/_npx 缓存）
if [ ! -f "$PROJECT_ROOT/node_modules/playwright/index.mjs" ]; then
  echo "[4/5] 正在项目内安装 Playwright..."
  if [ "$HAS_CHROME" -eq 1 ]; then
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --no-save --no-package-lock playwright
  else
    npm install --no-save --no-package-lock playwright
    npx playwright install chromium
  fi
else
  echo "[4/5] 项目内 Playwright 已就绪。"
fi

# 5. 检查 / 安装 Shopify CLI（若全局目录无写权限则自动落到 $HOME/.npm-global，避免需要 sudo）
if ! command -v shopify >/dev/null 2>&1; then
  echo "[5/5] 正在安装 Shopify CLI..."
  if ! npm install -g @shopify/cli 2>/dev/null; then
    mkdir -p "$HOME/.npm-global"
    npm install --prefix "$HOME/.npm-global" -g @shopify/cli
  fi
fi
echo "[5/5] Shopify CLI 已就绪: $(shopify version 2>/dev/null | head -n 1 || echo installed)"

echo ""
echo "=== 运行环境自检 (factory.py doctor) ==="
python3 scripts/factory.py doctor
python3 scripts/factory.py menu
echo ""
echo "安装与自检完成！在 Codex 打开本文件夹，直接输入「开始建站」即可使用。"
