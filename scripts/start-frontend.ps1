<#
 .SYNOPSIS
 启动前端 Vite 开发服务（端口 5173，代理 /api 到 8080）。
 未安装 node_modules 时先执行 npm install。
#>

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$frontend = Join-Path $root "frontend"

# 1. 端口已监听则不重复启动
$busy = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "[frontend] 5173 端口已在监听，跳过启动。"
    return
}

# 2. 依赖缺失则安装
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Push-Location $frontend
    try { npm install --no-audit --no-fund } finally { Pop-Location }
}

$npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
if (-not $npm) { $npm = "npm" }

Write-Host "[frontend] 启动 Vite 开发服务..."
Start-Process -FilePath $npm -ArgumentList "run dev" -WorkingDirectory $frontend
