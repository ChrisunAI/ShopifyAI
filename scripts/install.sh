#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=== ShopifyAI建站助手 — macOS/Linux 一键环境检查与安装 ==="
echo "项目目录: $PROJECT_ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未检测到 python3（需要 Python 3.10+）。" >&2
  exit 1
fi

if ! command -v node >/dev/null 2>&1; then
  echo "错误：未检测到 Node.js（需要 Node.js 18+）。" >&2
  exit 1
fi

if [ ! -f "$PROJECT_ROOT/node_modules/playwright/index.mjs" ]; then
  echo "正在项目内安装 Playwright..."
  PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --no-save --no-package-lock playwright
fi

if ! command -v shopify >/dev/null 2>&1; then
  echo "正在全局安装 Shopify CLI..."
  npm install -g @shopify/cli
fi

python3 scripts/factory.py doctor
python3 scripts/factory.py menu
echo "安装与自检完成！在 Codex 打开本文件夹，输入「开始建站」即可使用。"
