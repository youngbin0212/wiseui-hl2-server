[CmdletBinding()]
param([switch]$CheckOnly, [string]$WorkspaceRoot)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'WiseUi.Paths.ps1')

$workspace = Get-WiseUiWorkspaceRoot $WorkspaceRoot
$dependencies = Get-WiseUiDependencyRoot $workspace
$serverRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$wsl = Require-WiseUiCommand 'wsl.exe' 'WSL2'
$samRoot = Require-WiseUiDirectory (Join-Path $dependencies 'sam3') 'SAM3 checkout'
$entry = Require-WiseUiFile (Join-Path $serverRoot 'integrations\sam3\sam3_server.py') 'SAM3 service entry point'
$checkpointCandidate = $env:SAM3_CHECKPOINT
if ([string]::IsNullOrWhiteSpace($checkpointCandidate)) { $checkpointCandidate = Join-Path $workspace 'artifacts\models\sam3\sam3.1_multiplex.pt' }
$checkpoint = Require-WiseUiFile $checkpointCandidate 'SAM3 checkpoint'
$bindAddress = if ($env:SAM3_BIND_ADDR) { $env:SAM3_BIND_ADDR } else { 'tcp://0.0.0.0:5556' }
$condaEnvironment = if ($env:SAM3_CONDA_ENV) { $env:SAM3_CONDA_ENV } else { 'sam3' }

Write-Output 'PORT=5556'
Write-Output "WSL=$wsl"
Write-Output "SAM3_ROOT=$samRoot"
Write-Output "ENTRY=$entry"
Write-Output "CHECKPOINT=$checkpoint"
Write-Output "BIND=$bindAddress"
if ($CheckOnly) { return }

foreach ($value in @($samRoot, $entry, $checkpoint, $bindAddress, $condaEnvironment)) {
    if ($value.Contains("'")) { throw "A WSL launch value contains an unsupported apostrophe: $value" }
}
$samWsl = (& $wsl wslpath -a -u $samRoot).Trim()
$entryWsl = (& $wsl wslpath -a -u $entry).Trim()
$checkpointWsl = (& $wsl wslpath -a -u $checkpoint).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not convert Windows paths for WSL2' }
$command = "cd '$samWsl' && SAM3_CHECKPOINT='$checkpointWsl' SAM3_BIND_ADDR='$bindAddress' conda run --no-capture-output -n '$condaEnvironment' python '$entryWsl'"
& $wsl -e bash -lc $command
if ($LASTEXITCODE -ne 0) { throw "SAM3 server exited with code $LASTEXITCODE" }
