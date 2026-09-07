[CmdletBinding()]
param([switch]$CheckOnly, [string]$WorkspaceRoot)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'WiseUi.Paths.ps1')

$workspace = Get-WiseUiWorkspaceRoot $WorkspaceRoot
$dependencies = Get-WiseUiDependencyRoot $workspace
$serverRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonCandidate = $env:WISEUI_WINDOWS_PYTHON
if ([string]::IsNullOrWhiteSpace($pythonCandidate)) { $pythonCandidate = Require-WiseUiCommand 'python.exe' 'Windows Python' }
$python = Require-WiseUiFile $pythonCandidate 'Windows Python'
$entry = Require-WiseUiFile (Join-Path $serverRoot 'init_server.py') 'Initialization server'
$viewerCandidate = $env:HL2SS_VIEWER
if ([string]::IsNullOrWhiteSpace($viewerCandidate)) { $viewerCandidate = Join-Path $dependencies 'hl2ss\viewer' }
$viewer = Require-WiseUiDirectory $viewerCandidate 'hl2ss viewer'
$calibrationCandidate = $env:HL2_CALIBRATION_DIR
if ([string]::IsNullOrWhiteSpace($calibrationCandidate)) { $calibrationCandidate = Join-Path $workspace 'artifacts\calibration\hololens2' }
$calibration = Require-WiseUiDirectory $calibrationCandidate 'HoloLens calibration cache'
$hostAddress = $env:HL2_HOST
if ([string]::IsNullOrWhiteSpace($hostAddress)) { throw 'HL2_HOST is required' }
$port = if ($env:INIT_PORT) { [int]$env:INIT_PORT } else { 8002 }
$fpUrl = if ($env:FP_URL) { $env:FP_URL } else { 'http://127.0.0.1:8000' }
$samAddress = if ($env:SAM3_ADDR) { $env:SAM3_ADDR } else { 'tcp://127.0.0.1:5556' }

Write-Output "PORT=$port"
Write-Output "HL2_HOST=$hostAddress"
Write-Output "PYTHON=$python"
Write-Output "HL2SS_VIEWER=$viewer"
Write-Output "CALIBRATION=$calibration"
Write-Output "FP_URL=$fpUrl"
Write-Output "SAM3_ADDR=$samAddress"
if ($CheckOnly) { return }

$env:HL2SS_VIEWER = $viewer
$env:HL2_CALIBRATION_DIR = $calibration
$env:HL2_HOST = $hostAddress
$env:FP_URL = $fpUrl
$env:SAM3_ADDR = $samAddress
$env:INIT_PORT = [string]$port
Push-Location $serverRoot
try { & $python $entry; if ($LASTEXITCODE -ne 0) { throw "Initialization server exited with code $LASTEXITCODE" } }
finally { Pop-Location }
