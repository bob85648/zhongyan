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
    return $null
}

function Resolve-MavenPath {
    $candidates = @()
    if ($env:HBZY_MAVEN) { $candidates += $env:HBZY_MAVEN }
    $candidates += "E:\shixun2\maven\apache-maven-3.9.10\bin\mvn.cmd"
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    $fromPath = Get-Command mvn -ErrorAction SilentlyContinue
    if ($fromPath) { return $fromPath.Source }
    return $null
}

function Test-PortListening([int]$PortNumber) {
    return [bool](Get-NetTCPConnection -LocalPort $PortNumber -State Listen -ErrorAction SilentlyContinue)
}

function Invoke-Psql([string]$TargetDb, [string[]]$ExtraArgs) {
    if ($script:UseDockerPsql) {
        $dockerArgs = @($ExtraArgs)
        $fileIndex = [Array]::IndexOf([string[]]$dockerArgs, "-f")
        if ($fileIndex -ge 0 -and $fileIndex + 1 -lt $dockerArgs.Count) {
            $localFile = $dockerArgs[$fileIndex + 1]
            $containerFile = "/tmp/" + [System.IO.Path]::GetFileName($localFile)
            docker cp $localFile "hbzy-postgres:$containerFile" | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "Failed to copy SQL migration into hbzy-postgres: $localFile" }
            $dockerArgs[$fileIndex + 1] = $containerFile
        }
        & docker exec hbzy-postgres psql -U $Username -d $TargetDb -v ON_ERROR_STOP=1 @dockerArgs
    } else {
        & $script:Psql -h $DbHost -p $Port -U $Username -d $TargetDb -v ON_ERROR_STOP=1 @ExtraArgs
    }
}

# ---------- 0. Tooling checks ----------
foreach ($tool in @("java", "npm", "python")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Fail "$tool not found in PATH."
    }
}
$script:Maven = Resolve-MavenPath
if (-not $script:Maven) { Fail "Maven not found. Set HBZY_MAVEN or install Maven." }
Say "Using Maven: $script:Maven"
$script:Psql = Resolve-PsqlPath
$script:UseDockerPsql = $false
if (-not $script:Psql) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Fail "psql not found and Docker is unavailable. Install PostgreSQL client tools or Docker."
    }
    $dockerDb = docker ps --filter "name=^hbzy-postgres$" --filter "status=running" --format "{{.Names}}"
    if ($dockerDb -notcontains "hbzy-postgres") {
        Fail "psql not found and running Docker container hbzy-postgres was not found."
    }
    $script:UseDockerPsql = $true
    Say "Local psql not found; using psql inside Docker container hbzy-postgres."
}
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

$migration = Join-Path $Root "backend\src\main\resources\sql\postgresql\20260905_forecast_migration.sql"
if (Test-Path -LiteralPath $migration) {
    Say "Applying non-destructive database migrations..."
    Invoke-Psql $Database @("-q", "-f", $migration) | Out-Null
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
        $mavenArgs = @()
        $mavenSettings = Join-Path $Root "backend\maven-settings-local.xml"
        if (Test-Path -LiteralPath $mavenSettings) {
            $mavenArgs += @("-s", $mavenSettings)
        }
        & $script:Maven @mavenArgs "-Dmaven.repo.local=.mvn-repo" package -DskipTests -q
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
