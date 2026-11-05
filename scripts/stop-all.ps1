<#
 .SYNOPSIS
 Stop the services started by start-all.ps1 (Windows).

 .DESCRIPTION
 File: stop-all.ps1
 Purpose: Stop the Vite dev server (5173), Java backend (8080) and Python
          clean-predict service (8001) by their listening ports. PostgreSQL
          itself is left untouched.
 Usage: powershell -ExecutionPolicy Bypass -File scripts\stop-all.ps1
 Developer: czd
 #>

$targets = @(
    @{ Name = "Front-end Vite"; Port = 5173 },
    @{ Name = "Java backend"; Port = 8080 },
    @{ Name = "Python service"; Port = 8001 }
)

foreach ($target in $targets) {
    $connections = Get-NetTCPConnection -LocalPort $target.Port -State Listen -ErrorAction SilentlyContinue
    if (-not $connections) {
        Write-Host "[stop-all] $($target.Name) is not running."
        continue
    }
    $connections | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    }
    Write-Host "[stop-all] Stopped $($target.Name) (port $($target.Port))."
}
