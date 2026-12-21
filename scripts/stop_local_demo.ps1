$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$statePath = Join-Path $repoRoot '.local\demo-pids.json'
if (-not (Test-Path -LiteralPath $statePath)) {
    Write-Output 'No local demo process record was found.'
    exit 0
}

$state = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
if ($state.Repository -ne $repoRoot) { throw 'The process record points outside this workspace. No process was stopped.' }
$expected = @{
    'agent' = @{ Module = 'store_ops_agent.api:app'; Port = 8000 }
    'inventory-mcp' = @{ Module = 'inventory_mcp.server:app'; Port = 8001 }
    'supplier-a2a' = @{ Module = 'supplier_agent.server:app'; Port = 8002 }
}

foreach ($service in $state.Services) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($service.ProcessId)" -ErrorAction SilentlyContinue
    if (-not $process) { continue }
    $target = $expected[$service.Name]
    $commandLine = [string]$process.CommandLine
    $moduleMatches = $commandLine.Contains($target.Module)
    $portMatches = $commandLine.Contains([string]$target.Port)
    $pythonMatches = $process.ExecutablePath -eq $state.Python
    if ($moduleMatches -and $portMatches -and $pythonMatches) {
        Stop-Process -Id $service.ProcessId -Force
        Write-Output "Stopped $($service.Name) on loopback port $($service.Port)."
    } else {
        Write-Warning "Process $($service.ProcessId) no longer matches the recorded demo service. It was left running."
    }
}
