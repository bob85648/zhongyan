<#
 .SYNOPSIS
 本机一键启动：初始化本地 PostgreSQL 库 -> 启动后端 -> 等待健康检查 -> 启动前端 -> 打开浏览器。
 前置条件：PostgreSQL 18 服务已启动（端口 5434，账号 postgres，口令通过环境变量 HBZY_DB_PASSWORD 提供）；JDK17、Maven、Node 已安装。
#>

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:HBZY_DB_PASSWORD) -and [string]::IsNullOrWhiteSpace($env:PGPASSWORD)) {
    throw "请先设置环境变量 HBZY_DB_PASSWORD（数据库口令）后再启动。"
}

Write-Host "===== 1/4 初始化本地数据库 hbzy ====="
& (Join-Path $PSScriptRoot "init_local_db.ps1")

Write-Host "`n===== 2/4 启动后端服务（8080） ====="
& (Join-Path $PSScriptRoot "start-backend.ps1")

Write-Host "`n===== 3/4 等待后端健康检查 ====="
$up = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:8080/api/health" -TimeoutSec 3
        if ($resp.data.status -eq "UP") { $up = $true; break }
    } catch { }
}
if (-not $up) { throw "后端 60 秒内未就绪，请查看后端窗口日志排查。" }
Write-Host "后端已就绪：http://localhost:8080/api/health"

Write-Host "`n===== 4/4 启动前端服务（5173） ====="
& (Join-Path $PSScriptRoot "start-frontend.ps1")
Start-Sleep -Seconds 3

Start-Process "http://localhost:5173/"
Write-Host "`n全部启动完成：前端 http://localhost:5173/  后端 http://localhost:8080/"
