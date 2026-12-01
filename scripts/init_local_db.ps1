<#
 .SYNOPSIS
 初始化本机开发用 PostgreSQL 数据库 hbzy（创建库、建表、写入演示种子数据）。

 .DESCRIPTION
 适配本机环境：PostgreSQL 18 安装在 D:\PostSQL18，监听 5434，账号 postgres（口令通过环境变量 HBZY_DB_PASSWORD 或 -Password 参数提供）。
 若本机 PostgreSQL 路径或端口不同，可通过下面参数覆盖。

 .EXAMPLE
 .\scripts\init_local_db.ps1
#>
param(
    [string]$DbHost = "localhost",
    [int]$DbPort = 5434,
    [string]$Database = "hbzy",
    [string]$Username = "postgres",
    [string]$Password = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Password)) { $Password = $env:HBZY_DB_PASSWORD }
if ([string]::IsNullOrWhiteSpace($Password)) { $Password = $env:PGPASSWORD }
if ([string]::IsNullOrWhiteSpace($Password)) {
    throw "请通过 -Password 参数或环境变量 HBZY_DB_PASSWORD 提供数据库口令。"
}

function Resolve-PsqlPath {
    $candidates = @(
        "D:\PostSQL18\bin\psql.exe",
        "C:\Program Files\PostgreSQL\17\bin\psql.exe",
        "C:\Program Files\PostgreSQL\16\bin\psql.exe",
        "C:\Program Files\PostgreSQL\15\bin\psql.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    $command = Get-Command psql.exe -ErrorAction SilentlyContinue
    if ($null -ne $command) { return $command.Source }
    throw "未找到 psql.exe，请先安装 PostgreSQL 客户端工具。"
}

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$schemaSql = Join-Path $root "backend\src\main\resources\sql\postgresql\hbzy_schema.sql"
$seedSql = Join-Path $PSScriptRoot "local\seed_demo.sql"

foreach ($file in @($schemaSql, $seedSql)) {
    if (-not (Test-Path -LiteralPath $file)) { throw "SQL 文件不存在: $file" }
}

$psql = Resolve-PsqlPath
$env:PGPASSWORD = $Password

# 1. 数据库不存在则创建
$dbExists = & $psql -h $DbHost -p $DbPort -U $Username -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$Database';"
if ($LASTEXITCODE -ne 0) { throw "无法连接 PostgreSQL，请检查服务、端口与账号密码。" }
if ([string]::IsNullOrWhiteSpace("$dbExists")) {
    & $psql -h $DbHost -p $DbPort -U $Username -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $Database ENCODING 'UTF8';"
    if ($LASTEXITCODE -ne 0) { throw "创建数据库 $Database 失败。" }
    Write-Host "数据库 $Database 已创建。"
} else {
    Write-Host "数据库 $Database 已存在，跳过创建。"
}

# 2. 正式表结构（DROP + CREATE）
& $psql -h $DbHost -p $DbPort -U $Username -d $Database -v ON_ERROR_STOP=1 -f $schemaSql
if ($LASTEXITCODE -ne 0) { throw "执行表结构脚本失败: $schemaSql" }

# 3. 演示种子数据（幂等：主键/唯一键冲突跳过）
& $psql -h $DbHost -p $DbPort -U $Username -d $Database -v ON_ERROR_STOP=1 -f $seedSql
if ($LASTEXITCODE -ne 0) { throw "执行种子数据脚本失败: $seedSql" }

# 4. 核对行数
$summary = & $psql -h $DbHost -p $DbPort -U $Username -d $Database -tAc "
SELECT 'process_info' AS t, COUNT(*) FROM process_info
UNION ALL SELECT 'dim_process_metric', COUNT(*) FROM dim_process_metric
UNION ALL SELECT 'ads_batch_metric_stat', COUNT(*) FROM ads_batch_metric_stat
UNION ALL SELECT 'fact_process_metric_value', COUNT(*) FROM fact_process_metric_value
ORDER BY t;"
Write-Host "`n本地数据库初始化完成："
$summary | ForEach-Object { Write-Host "  $_" }
