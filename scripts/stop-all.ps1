<#
 .SYNOPSIS
 停止本项目启动的后端 java 进程与前端 vite/node 进程（按命令行匹配，不误杀其他 java/node 程序）。
#>

$ErrorActionPreference = "Continue"

$javaProcs = Get-CimInstance Win32_Process -Filter "Name='java.exe'" |
    Where-Object { $_.CommandLine -like "*historical-analysis-backend*" }
foreach ($p in $javaProcs) {
    Stop-Process -Id $p.ProcessId -Force
    Write-Host "已停止后端进程 PID $($p.ProcessId)"
}

$nodeProcs = Get-CimInstance Win32_Process -Filter "Name='node.exe'" |
    Where-Object { $_.CommandLine -like "*zhongyan*" -and ($_.CommandLine -like "*vite*" -or $_.CommandLine -like "*npm*") }
foreach ($p in $nodeProcs) {
    Stop-Process -Id $p.ProcessId -Force
    Write-Host "已停止前端进程 PID $($p.ProcessId)"
}

if (-not $javaProcs -and -not $nodeProcs) { Write-Host "未发现本项目在运行的进程。" }
