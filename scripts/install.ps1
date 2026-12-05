<#
.SYNOPSIS
    ShopifyAI建站助手 — Windows 原生一键环境安装与自检脚本（无需 WSL / 无需重启电脑）
.DESCRIPTION
    自动检查并补齐原生 Windows 所需的 Python 3.10+、Node.js、Playwright 与 Shopify CLI。
    若电脑已安装 Google Chrome 或 Microsoft Edge，将自动复用本机浏览器，免去下载 300MB Chromium。
#>
param(
    [switch]$CleanLegacy,
    [switch]$NoUpdate
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

if (-not $NoUpdate -and (Test-Path -LiteralPath (Join-Path $ProjectRoot ".git")) -and (Get-Command git -ErrorAction SilentlyContinue)) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $env:GIT_TERMINAL_PROMPT = "0"
    try {
        $branch = & git branch --show-current 2>$null
        $status = & git status --porcelain 2>$null
        if ($LASTEXITCODE -eq 0 -and $branch -eq "main" -and -not $status) {
            Write-Host "[0/4] 正在同步 GitHub 最新版本（不触碰 stores-private 店铺数据）..." -ForegroundColor Yellow
            & git pull --ff-only origin main *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "[0/4] 已同步至最新代码。" -ForegroundColor Green
            } else {
                Write-Host "[0/4] GitHub 同步未完成，接下来检查本地版本。" -ForegroundColor Yellow
            }
        } else {
            Write-Host "[0/4] 当前分支或本地改动需要保留，接下来检查本地版本。" -ForegroundColor Yellow
        }
    } finally {
        Remove-Item Env:\GIT_TERMINAL_PROMPT -ErrorAction SilentlyContinue
        $ErrorActionPreference = $prevEap
    }
}

$CurrentVersion = if (Test-Path -LiteralPath (Join-Path $ProjectRoot "VERSION")) { (Get-Content -LiteralPath (Join-Path $ProjectRoot "VERSION") -Raw).Trim() } else { "unknown" }
Write-Host "=== ShopifyAI建站助手 v$CurrentVersion — Windows 原生环境安装与自检 ===" -ForegroundColor Cyan
Write-Host "项目目录: $ProjectRoot"

$legacyRuntime = Join-Path $ProjectRoot "output\shopifyai-runtime"
if (Test-Path -LiteralPath $legacyRuntime) {
    if ($CleanLegacy) {
        Write-Host "[清理] 正在移除旧版便携环境目录 output\shopifyai-runtime（不会触碰 stores-private）..." -ForegroundColor Yellow
        Remove-Item -LiteralPath $legacyRuntime -Recurse -Force
    } else {
        Write-Host "[提示] 检测到旧版便携环境 output\shopifyai-runtime；V10.7+ 已完全原生支持 Windows，请勿再激活它（可加 -CleanLegacy 参数自动清理）。" -ForegroundColor Yellow
    }
}

function Refresh-SessionPath {
    $machinePath = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machinePath;$userPath"
}

function Test-NodeReady {
    if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { return $false }
    & node -e 'const [major, minor] = process.versions.node.split(".").map(Number); process.exit(major > 22 || (major === 22 && minor >= 12) ? 0 : 1)'
    return ($LASTEXITCODE -eq 0)
}

function Find-Python {
    foreach ($candidate in @("python", "py", "python3")) {
        $cmds = Get-Command $candidate -All -ErrorAction SilentlyContinue
        foreach ($cmd in $cmds) {
            if (-not $cmd -or -not $cmd.Source) { continue }
            # Skip Microsoft Store stub, old portable runtime, and MSYS/Cygwin POSIX shims
            if ($cmd.Source -like "*WindowsApps*" -or $cmd.Source -like "*shopifyai-runtime*" -or $cmd.Source -like "*msys*" -or $cmd.Source -like "*cygwin*") { continue }
            try {
                $probe = "import sys, msvcrt; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
                $argsList = if ($candidate -eq "py") { @("-3", "-c", $probe) } else { @("-c", $probe) }
                $ver = (& $cmd.Source @argsList 2>$null).Trim()
                if ($ver -match "^(\d+)\.(\d+)$" -and ([int]$Matches[1] -gt 3 -or ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -ge 10))) {
                    return @{ Cmd = $cmd.Source; IsPy = ($candidate -eq "py"); Version = $ver }
                }
            } catch {}
        }
    }
    return $null
}

# 1. Check / Install Python 3.10+
$pyInfo = Find-Python
if (-not $pyInfo) {
    Write-Host "[1/4] 未检测到 Python 3.10+，尝试通过 winget 安装 Python 3.12..." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        Refresh-SessionPath
        $pyInfo = Find-Python
    }
    if (-not $pyInfo) {
        Write-Error "自动安装 Python 失败，请手动安装 Python 3.10+ (https://www.python.org/downloads/windows/) 并勾选 'Add python.exe to PATH' 后重试。"
    }
}
Write-Host "[1/4] Python 已就绪: $($pyInfo.Version) ($($pyInfo.Cmd))" -ForegroundColor Green
$pythonArgs = @()
if ($pyInfo.IsPy) { $pythonArgs += "-3" }
$timezoneProbe = @'
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
try:
    ZoneInfo("America/Los_Angeles")
except ZoneInfoNotFoundError:
    raise SystemExit(1)
'@
& $pyInfo.Cmd @pythonArgs -c $timezoneProbe
if ($LASTEXITCODE -ne 0) {
    Write-Host "[1/4] 正在安装目标市场所需的 IANA 时区数据..." -ForegroundColor Yellow
    & $pyInfo.Cmd @pythonArgs -m pip install --disable-pip-version-check tzdata
    if ($LASTEXITCODE -ne 0) { throw "IANA 时区数据安装失败。" }
    & $pyInfo.Cmd @pythonArgs -c $timezoneProbe
    if ($LASTEXITCODE -ne 0) { throw "IANA 时区数据校验失败。" }
}

# 2. Shopify CLI 4 requires Node.js 22.12+
if (-not (Test-NodeReady)) {
    Write-Host "[2/4] 需要 Node.js 22.12 或更新版本，正在尝试通过 winget 准备环境..." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id OpenJS.NodeJS.LTS -e --source winget --accept-package-agreements --accept-source-agreements
        Refresh-SessionPath
    }
    if (-not (Test-NodeReady)) {
        throw "需要 Node.js 22.12 或更新版本与 npm，请由管理员补齐本机环境。"
    }
}
Write-Host "[2/4] Node.js 已就绪: $(& node -v)" -ForegroundColor Green

# 3. Install both dependencies in the project so global CLI upgrades do not change runtime
$localPw = Join-Path $ProjectRoot "node_modules\playwright\index.mjs"
$cliVersionFile = Join-Path $ProjectRoot "node_modules\@shopify\cli\package.json"
$shopifyPinned = (Test-Path -LiteralPath $cliVersionFile) -and ((Get-Content -LiteralPath $cliVersionFile -Raw | ConvertFrom-Json).version -eq "4.9.4")
if (-not (Test-Path -LiteralPath $localPw) -or -not $shopifyPinned) {
    Write-Host "[3/4] 安装项目内 Playwright 和 Shopify CLI 4.9.4..." -ForegroundColor Yellow
    & npm.cmd install --no-save --no-package-lock --no-audit --no-fund playwright "@shopify/cli@4.9.4"
    if ($LASTEXITCODE -ne 0) { throw "项目内浏览器和 Shopify 依赖安装失败。" }
}

$hasSystemBrowser = (
    (Test-Path "C:\Program Files\Google\Chrome\Application\chrome.exe") -or
    (Test-Path "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") -or
    (Test-Path "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") -or
    (Test-Path "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe") -or
    (Test-Path "C:\Program Files\Microsoft\Edge\Application\msedge.exe")
)
if ($hasSystemBrowser) {
    Write-Host "[3/4] Playwright 已安装，检测到本机 Chrome/Edge，巡检将自动复用本机浏览器（无需额外下载 Chromium）。" -ForegroundColor Green
} else {
    Write-Host "[3/4] 未检测到本机 Chrome/Edge，正在安装 Playwright Chromium..." -ForegroundColor Yellow
    & (Join-Path $ProjectRoot "node_modules\.bin\playwright.cmd") install chromium
    if ($LASTEXITCODE -ne 0) { throw "Chromium 安装失败。" }
}

# 4. Verify the installed CLI executable
$ShopifyVersion = & node (Join-Path $ProjectRoot "node_modules\@shopify\cli\bin\run.js") version
if ($LASTEXITCODE -ne 0) { throw "项目内 Shopify CLI 运行失败。" }
Write-Host "[4/4] Shopify CLI 已就绪: $ShopifyVersion" -ForegroundColor Green

# 5. Run factory doctor & menu verification
Write-Host "`n=== 运行环境自检 (factory.py doctor) ===" -ForegroundColor Cyan
& $pyInfo.Cmd @pythonArgs "scripts/factory.py" doctor --require-ready
if ($LASTEXITCODE -ne 0) { throw "安装自检未通过。" }
& $pyInfo.Cmd @pythonArgs "scripts/factory.py" menu
if ($LASTEXITCODE -ne 0) { throw "员工入口自检未通过。" }
Write-Host "`n安装与自检完成！现在在 Codex 中打开本文件夹，直接输入「开始建站」即可使用。" -ForegroundColor Green
