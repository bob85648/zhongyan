<#
 .SYNOPSIS
 启动后端 Spring Boot 服务（local 配置，连接本机 PostgreSQL 5434/hbzy）。
 端口 8080 已被占用时自动跳过；找不到可执行 jar 时先执行 Maven 打包。
#>
param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$backend = Join-Path $root "backend"

# 1. 端口已监听则不重复启动
$busy = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "[backend] 8080 端口已在监听，跳过启动。"
    return
}

# 2. 定位可执行 jar；不存在则打包
$jar = Get-ChildItem (Join-Path $backend "target\*.jar") -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -notlike "*sources*" -and $_.Name -notlike "*javadoc*" } |
    Select-Object -First 1

if ($null -eq $jar) {
    if ($SkipBuild) { throw "未找到后端 jar，且指定了 -SkipBuild。" }
    Push-Location $backend
    try { mvn -DskipTests package } finally { Pop-Location }
    $jar = Get-ChildItem (Join-Path $backend "target\*.jar") |
        Where-Object { $_.Name -notlike "*sources*" } | Select-Object -First 1
}

# 3. 优先使用 JDK17（与项目 java.version=17 一致），找不到则回退 PATH 上的 java
$java = "D:\jdk17\bin\java.exe"
if (-not (Test-Path $java)) { $java = "java" }

Write-Host "[backend] 启动 jar: $($jar.FullName)"
Start-Process -FilePath $java -ArgumentList @("-jar", $jar.FullName, "--spring.profiles.active=local") -WorkingDirectory $backend
