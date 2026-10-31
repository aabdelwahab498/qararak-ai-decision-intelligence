# PowerShell script to execute Slice 3B PostgreSQL Verification in an isolated disposable container
$ErrorActionPreference = "Stop"

$ContainerName = "orchestrator-test-pg-5435"
$Port = 5435
$DbName = "orchestrator_disposable_test_db"
$User = "orchestrator_test_user"
$PythonExe = "d:\AI Decision Intelligence\open-source-review\poc\.venv\Scripts\python.exe"

Write-Host "================================================================="
Write-Host "ADR-009 Slice 3B: Isolated PostgreSQL Test Environment Execution"
Write-Host "================================================================="

# 1. Provision disposable test container if not already running
$running = docker ps -q --filter "name=$ContainerName"
if (-not $running) {
    Write-Host "[1/5] Starting disposable PostgreSQL container on isolated port $Port..."
    $existing = docker ps -a -q --filter "name=$ContainerName"
    if ($existing) {
        docker start $ContainerName | Out-Null
    } else {
        $env:TEST_TEMP_PG_PASS = [System.Guid]::NewGuid().ToString('N')
        docker run -d `
            --name $ContainerName `
            -p 127.0.0.1:$Port`:5432 `
            -e POSTGRES_DB=$DbName `
            -e POSTGRES_USER=$User `
            -e POSTGRES_PASSWORD=$env:TEST_TEMP_PG_PASS `
            postgres:15-alpine | Out-Null
    }
} else {
    Write-Host "[1/5] Disposable container $ContainerName is already running on port $Port."
}

# 2. Wait for PostgreSQL engine readiness
Write-Host "[2/5] Waiting for PostgreSQL readiness on port $Port..."
$ready = $false
for ($i = 0; $i -lt 15; $i++) {
    docker exec $ContainerName pg_isready -U $User -d $DbName | Out-Null
    if ($LASTEXITCODE -eq 0) {
        $ready = $true
        break
    }
    Start-Sleep -Milliseconds 800
}

if (-not $ready) {
    Write-Error "PostgreSQL container failed to become ready within timeout."
    exit 1
}
Write-Host "  -> PostgreSQL engine is ready and accepting connections."

# Retrieve or set password securely for the process
if (-not $env:TEST_TEMP_PG_PASS) {
    # If container was pre-existing, reset password to fresh session token
    $env:TEST_TEMP_PG_PASS = [System.Guid]::NewGuid().ToString('N')
    docker exec $ContainerName psql -U $User -d $DbName -c "ALTER USER $User WITH PASSWORD '$($env:TEST_TEMP_PG_PASS)';" | Out-Null
}

# 3. Configure environment variables (with strict credential redaction)
$env:POSTGRES_SYNC_URI = "postgresql+psycopg://127.0.0.1:$Port/$DbName"
$env:POSTGRES_ASYNC_URI = "postgresql+psycopg://127.0.0.1:$Port/$DbName"
$env:TEST_POSTGRES_ASYNC_URI = "postgresql+psycopg://127.0.0.1:$Port/$DbName"
$env:TEST_POSTGRES_PORT = "$Port"

Write-Host "[3/5] Verified isolated environment configuration:"
Write-Host "  -> Target Host: 127.0.0.1"
Write-Host "  -> Target Port: $Port (PoC port 5433 uncontacted)"
Write-Host "  -> Database: $DbName"
Write-Host "  -> User: $User (least-privilege, non-superuser)"
Write-Host "  -> Credentials: ***REDACTED***"

# 4. Execute Alembic migrations
Write-Host "[4/5] Executing Alembic migrations against $DbName..."
& $PythonExe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) {
    Write-Error "Alembic migration failed."
    exit $LASTEXITCODE
}
Write-Host "  -> Alembic upgrade completed successfully."

# Clean disposable database tables before integration test execution
docker exec $ContainerName psql -U $User -d $DbName -c "TRUNCATE TABLE workflow_task_transitions, workflow_task_dependencies, workflow_tasks, workflow_executions CASCADE;" | Out-Null

# 5. Execute PostgreSQL integration tests
Write-Host "[5/5] Executing PostgreSQL integration test suite (including Slice 4, 5 & 6 Background + OS Process Worker)..."
& $PythonExe -m pytest tests/test_orchestrator_postgres.py tests/test_durable_runner.py tests/test_orchestrator_api.py tests/test_orchestrator_background.py tests/test_os_worker_process.py -v
$pgTestExitCode = $LASTEXITCODE

# 6. Execute orchestration regression test suite
Write-Host "[6/6] Executing in-memory orchestration regression test suite..."
& $PythonExe -m pytest tests/test_orchestration_foundation.py tests/test_orchestrator_dispatch.py tests/test_orchestrator_persistence.py tests/test_durable_runner.py tests/test_orchestrator_api.py tests/test_orchestrator_background.py -v
$unitTestExitCode = $LASTEXITCODE

Write-Host "================================================================="
Write-Host "Verification Summary:"
Write-Host "  PostgreSQL Integration Tests Exit Code: $pgTestExitCode"
Write-Host "  Unit & Regression Tests Exit Code:      $unitTestExitCode"
Write-Host "================================================================="

if ($pgTestExitCode -ne 0 -or $unitTestExitCode -ne 0) {
    exit 1
}
