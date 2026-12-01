<#
 .SYNOPSIS
 初始化襄阳项目正式库：创建 hbzy 库、清理旧演示表、应用 xiangyang_schema.sql 新表结构。
 .EXAMPLE
 .\scripts\init_xiangyang_db.ps1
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
        "C:\Program Files\PostgreSQL\16\bin\psql.exe"
    )
    foreach ($c in $candidates) { if (Test-Path -LiteralPath $c) { return $c } }
    $cmd = Get-Command psql.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "未找到 psql.exe。"
}

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$schemaSql = Join-Path $root "backend\src\main\resources\sql\postgresql\xiangyang_schema.sql"
$psql = Resolve-PsqlPath
$env:PGPASSWORD = $Password

# 1. 建库（不存在则创建）
$exists = & $psql -h $DbHost -p $DbPort -U $Username -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$Database';"
if ([string]::IsNullOrWhiteSpace("$exists")) {
    & $psql -h $DbHost -p $DbPort -U $Username -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $Database ENCODING 'UTF8';"
    Write-Host "数据库 $Database 已创建。"
} else {
    Write-Host "数据库 $Database 已存在。"
}

# 2. 清理早期演示表
$oldTables = @("process_info", "dim_process_metric", "ads_batch_metric_stat", "fact_process_metric_value",
                "stg_import_sensor_record", "import_task", "uploaded_file")
foreach ($t in $oldTables) {
    & $psql -h $DbHost -p $DbPort -U $Username -d $Database -v ON_ERROR_STOP=1 -c "DROP TABLE IF EXISTS $t CASCADE;"
}

# 3. 应用新表结构
& $psql -h $DbHost -p $DbPort -U $Username -d $Database -v ON_ERROR_STOP=1 -f $schemaSql
if ($LASTEXITCODE -ne 0) { throw "表结构脚本执行失败: $schemaSql" }

Write-Host "`n正式库结构初始化完成。"
