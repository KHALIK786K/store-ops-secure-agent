$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $repoRoot

$pythonCommand = Get-Command python -ErrorAction Stop
$pythonPath = $pythonCommand.Source
$envFile = Join-Path $repoRoot '.env'
if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath (Join-Path $repoRoot '.env.example') -Destination $envFile
}

& $pythonPath (Join-Path $repoRoot 'scripts\init_local_demo.py')
if ($LASTEXITCODE -ne 0) { throw 'Local demo initialization failed.' }
& $pythonPath (Join-Path $repoRoot 'scripts\load_seed.py')
if ($LASTEXITCODE -ne 0) { throw 'Dummy inventory seeding failed.' }

$ports = @(8000, 8001, 8002)
foreach ($port in $ports) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) { throw "Loopback port $port is already in use. Nothing was started." }
}

$localDirectory = Join-Path $repoRoot '.local'
$logDirectory = Join-Path $localDirectory 'logs'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$env:PYTHONPATH = Join-Path $repoRoot 'src'
$env:PYTHONUNBUFFERED = '1'

$services = @(
    @{ Name = 'agent'; Module = 'store_ops_agent.api:app'; Port = 8000 },
    @{ Name = 'inventory-mcp'; Module = 'inventory_mcp.server:app'; Port = 8001 },
    @{ Name = 'supplier-a2a'; Module = 'supplier_agent.server:app'; Port = 8002 }
)
$started = @()
try {
    foreach ($service in $services) {
        $stdout = Join-Path $logDirectory ($service.Name + '.out.log')
        $stderr = Join-Path $logDirectory ($service.Name + '.err.log')
        $arguments = @('-m', 'uvicorn', $service.Module, '--host', '127.0.0.1', '--port', [string]$service.Port)
        $process = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        $started += [pscustomobject]@{ Name = $service.Name; Module = $service.Module; Port = $service.Port; ProcessId = $process.Id }
    }

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 500
        try {
            $agent = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2
            $card = Invoke-RestMethod -Uri 'http://127.0.0.1:8002/.well-known/agent-card.json' -TimeoutSec 2
            $metadata = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/.well-known/oauth-protected-resource/mcp' -TimeoutSec 2
            if ($agent.status -eq 'ok' -and $card.skills.Count -gt 0 -and $metadata.authorization_servers.Count -gt 0) {
                $ready = $true
                break
            }
        } catch {
            # Give all three local servers time to bind before reporting a failure.
        }
    }
    if (-not $ready) { throw 'One or more demo services did not become healthy. Check .local\logs.' }

    $state = @{ Repository = $repoRoot; Python = $pythonPath; Services = $started }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $localDirectory 'demo-pids.json') -Encoding utf8
    Write-Output 'Demo services are running on loopback.'
    Write-Output 'Browser URL: http://127.0.0.1:8000'
    Write-Output "Workspace: $repoRoot"
    Write-Output 'Stop the services with .\scripts\stop_local_demo.ps1'
} catch {
    foreach ($service in $started) {
        Stop-Process -Id $service.ProcessId -ErrorAction SilentlyContinue
    }
    throw
}
