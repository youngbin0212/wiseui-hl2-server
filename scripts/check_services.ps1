[CmdletBinding()]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$samEndpoint = 'tcp://127.0.0.1:5556'
$foundationHealth = 'http://127.0.0.1:8000/health'
$initHealth = 'http://127.0.0.1:8002/health'

Write-Output $samEndpoint
Write-Output $foundationHealth
Write-Output $initHealth
if ($CheckOnly) { return }

if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 5556 -InformationLevel Quiet)) {
    throw "SAM3 is not listening at $samEndpoint"
}
$foundation = Invoke-RestMethod -Uri $foundationHealth -TimeoutSec 10
if (-not $foundation.ok -or -not $foundation.initialized) { throw 'FoundationPose is not initialized' }
$init = Invoke-RestMethod -Uri $initHealth -TimeoutSec 10
if (-not $init.ok) { throw 'Initialization server health check failed' }
Write-Output 'All WISEUI HoloLens services are healthy.'
