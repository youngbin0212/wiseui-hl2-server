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
$condaExecutable = $env:SAM3_CONDA_EXE

Write-Output 'PORT=5556'
Write-Output "WSL=$wsl"
Write-Output "SAM3_ROOT=$samRoot"
Write-Output "ENTRY=$entry"
Write-Output "CHECKPOINT=$checkpoint"
Write-Output "BIND=$bindAddress"
Write-Output "CONDA=$(if ($condaExecutable) { $condaExecutable } else { 'auto ($HOME/miniconda3/bin/conda fallback)' })"
if ($CheckOnly) { return }

if ([string]::IsNullOrWhiteSpace($condaExecutable)) {
    $resolveConda = 'if command -v conda >/dev/null 2>&1; then command -v conda; elif [ -x "$HOME/miniconda3/bin/conda" ]; then echo "$HOME/miniconda3/bin/conda"; else exit 127; fi'
    $condaExecutable = (& $wsl -e bash -lc $resolveConda).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($condaExecutable)) {
        throw 'Could not find conda in WSL2; set SAM3_CONDA_EXE to its Linux path'
    }
}
foreach ($value in @($samRoot, $entry, $checkpoint, $bindAddress, $condaEnvironment, $condaExecutable)) {
    if ($value.Contains("'")) { throw "A WSL launch value contains an unsupported apostrophe: $value" }
}
function ConvertTo-WiseUiWslPath([string]$Path) {
    $converted = & $wsl -e wslpath -a -u $Path
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($converted)) {
        throw "Could not convert Windows path for WSL2: $Path"
    }
    return $converted.Trim()
}
$samWsl = ConvertTo-WiseUiWslPath $samRoot
$entryWsl = ConvertTo-WiseUiWslPath $entry
$checkpointWsl = ConvertTo-WiseUiWslPath $checkpoint
$command = "cd '$samWsl' && SAM3_CHECKPOINT='$checkpointWsl' SAM3_BIND_ADDR='$bindAddress' '$condaExecutable' run --no-capture-output -n '$condaEnvironment' python '$entryWsl'"
& $wsl -e bash -lc $command
if ($LASTEXITCODE -ne 0) { throw "SAM3 server exited with code $LASTEXITCODE" }
