<#
 .SYNOPSIS
 One-command startup for the hbzy development stack (Windows).

 .DESCRIPTION
 File: start-all.ps1
 Purpose: Start the three services of the historical analysis system, each in
          its own window: Python clean-predict service (8001), Java backend
          (8080) and the Vite front-end dev server (5173).
 Responsibilities:
 1. Verify java/mvn/npm/python are available and PostgreSQL is reachable.
 2. First-run bootstrap: install pip requirements, install npm modules,
    build the backend jar and create the hbzy schema when missing.
 3. Skip services whose port is already listening, then launch the rest.
 Usage:   powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1
 Stop:    powershell -ExecutionPolicy Bypass -File scripts\stop-all.ps1
 Developer: czd
 #>

param(
    [string]$DbHost = $(if ($env:HBZY_DB_HOST) { $env:HBZY_DB_HOST } else { "localhost" }),
    [int]$Port = $(if ($env:HBZY_DB_PORT) { [int]$env:HBZY_DB_PORT } else { 5432 }),
    [string]$Database = $(if ($env:HBZY_DB_NAME) { $env:HBZY_DB_NAME } else { "hbzy" }),
    [string]$Username = $(if ($env:HBZY_DB_USERNAME) { $env:HBZY_DB_USERNAME } else { "postgres" }),
    [string]$Password = $(if ($env:HBZY_DB_PASSWORD) { $env:HBZY_DB_PASSWORD } else { "123456" })
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Say([string]$Message) { Write-Host "[start-all] $Message" }
function Fail([string]$Message) { Write-Error "[start-all] $Message"; exit 1 }

function Resolve-PsqlPath {
    $candidates = @(
        "C:\Program Files\PostgreSQL\17\bin\psql.exe",
        "C:\Program Files\PostgreSQL\16\bin\psql.exe",
        "C:\Program Files\PostgreSQL\15\bin\psql.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    $fromPath = Get-Command psql -ErrorAction SilentlyContinue
    if ($fromPath) { return $fromPath.Source }
    Fail "psql not found. Install PostgreSQL or add psql to PATH."
}

function Test-PortListening([int]$PortNumber) {
    return [bool](Get-NetTCPConnection -LocalPort $PortNumber -State Listen -ErrorAction SilentlyContinue)
}

function Invoke-Psql([string]$TargetDb, [string[]]$ExtraArgs) {
    & $script:Psql -h $DbHost -p $Port -U $Username -d $TargetDb -v ON_ERROR_STOP=1 @ExtraArgs
}

# ---------- 0. Tooling checks ----------
foreach ($tool in @("java", "mvn", "npm", "python")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Fail "$tool not found in PATH."
    }
}
$script:Psql = Resolve-PsqlPath
$env:PGPASSWORD = $Password

# ---------- 1. PostgreSQL: database and schema ----------
Invoke-Psql "postgres" @("-tAc", "SELECT 1") | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "PostgreSQL is not reachable at ${DbHost}:${Port}." }

$dbExists = Invoke-Psql "postgres" @("-tAc", "SELECT 1 FROM pg_database WHERE datname='$Database'")
if ($dbExists -notmatch "1") {
    Say "Creating database $Database..."
    Invoke-Psql "postgres" @("-c", "CREATE DATABASE $Database") | Out-Null
}
# hbzy_schema.sql is the single schema source (forecast table included) and it
# DROP-recreates tables: run it only on a completely fresh database. A partially
# initialized database needs manual review instead of a destructive auto-rebuild.
Invoke-Psql $Database @("-c", "SELECT 1 FROM dim_process_metric LIMIT 1") 2>$null | Out-Null
$hasDim = ($LASTEXITCODE -eq 0)
Invoke-Psql $Database @("-c", "SELECT 1 FROM ads_metric_forecast LIMIT 1") 2>$null | Out-Null
$hasForecast = ($LASTEXITCODE -eq 0)
if (-not $hasDim -and -not $hasForecast) {
    Say "Initializing tables (hbzy_schema.sql)..."
    Invoke-Psql $Database @("-q", "-f", (Join-Path $Root "backend\src\main\resources\sql\postgresql\hbzy_schema.sql")) | Out-Null
} elseif (-not $hasDim -or -not $hasForecast) {
    Say "WARNING: schema is partially initialized. Review manually and run hbzy_schema.sql yourself (it DROP-recreates tables)."
}

# ---------- 2. Python clean-predict service (8001) ----------
if (Test-PortListening 8001) {
    Say "Python service already running, skipped."
} else {
    python -c "import fastapi, uvicorn, sklearn, pandas, openpyxl" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Say "Installing Python requirements..."
        python -m pip install -q -r (Join-Path $Root "ml\requirements.txt")
        if ($LASTEXITCODE -ne 0) { Fail "pip install failed." }
    }
    Say "Starting Python clean-predict service (8001)..."
    Start-Process powershell -WorkingDirectory $Root -ArgumentList @(
        "-NoExit", "-Command", "python -m uvicorn ml.service:app --port 8001")
}

# ---------- 3. Java backend (8080) ----------
if (Test-PortListening 8080) {
    Say "Java backend already running, skipped."
} else {
    $jar = Get-ChildItem (Join-Path $Root "backend\target") -Filter "historical-analysis-backend-*.jar" -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $jar) {
        Say "Building backend jar (first run may take a few minutes)..."
        Push-Location (Join-Path $Root "backend")
        mvn "-Dmaven.repo.local=.mvn-repo" package -DskipTests -q
        $buildOk = ($LASTEXITCODE -eq 0)
        Pop-Location
        if (-not $buildOk) { Fail "Backend build failed." }
        $jar = Get-ChildItem (Join-Path $Root "backend\target") -Filter "historical-analysis-backend-*.jar" |
            Select-Object -First 1
    }
    Say "Starting Java backend (8080)..."
    Start-Process powershell -WorkingDirectory $Root -ArgumentList @(
        "-NoExit", "-Command", "java -jar '$($jar.FullName)'")
}

# ---------- 4. Front-end Vite dev server (5173) ----------
if (Test-PortListening 5173) {
    Say "Front-end already running, skipped."
} else {
    if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
        Say "Installing front-end dependencies..."
        Push-Location (Join-Path $Root "frontend")
        # replace-registry-host: lockfile pins npmmirror URLs; rewrite them to the
        # locally configured registry so installs also work where the mirror is blocked.
        npm ci --no-audit --no-fund --replace-registry-host=always
        $npmOk = ($LASTEXITCODE -eq 0)
        Pop-Location
        if (-not $npmOk) { Fail "npm ci failed." }
    }
    Say "Starting Vite dev server (5173)..."
    Start-Process powershell -WorkingDirectory (Join-Path $Root "frontend") -ArgumentList @(
        "-NoExit", "-Command", "npm run dev")
}

Say "All set. Open http://localhost:5173 (backend 8080, Python service 8001)."
