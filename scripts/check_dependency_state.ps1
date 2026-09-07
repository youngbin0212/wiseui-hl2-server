[CmdletBinding()]
param([string]$WorkspaceRoot = $env:WISEUI_HL2_ROOT)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($WorkspaceRoot)) {
    $WorkspaceRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
}
$serverRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$dependencyRoot = Join-Path ([System.IO.Path]::GetFullPath($WorkspaceRoot)) 'dependencies'
$expected = [ordered]@{
    hl2ss = @{ directory='hl2ss'; commit='fcc4e84' }
    sam3 = @{ directory='sam3'; commit='f66a251' }
    foundationpose = @{ directory='FoundationPose'; commit='e3d597b' }
}

foreach ($item in $expected.GetEnumerator()) {
    $path = Join-Path $dependencyRoot $item.Value.directory
    if (-not (Test-Path -LiteralPath (Join-Path $path '.git'))) { throw "Missing Git dependency: $path" }
    $head = (& git -C $path rev-parse HEAD).Trim()
    $pin = (& git -C $path rev-parse $item.Value.commit).Trim()
    if ($LASTEXITCODE -ne 0 -or $head -ne $pin) { throw "HEAD mismatch: $($item.Key) $head" }
    if ($item.Key -eq 'foundationpose') {
        $patch = Join-Path $serverRoot 'patches\foundationpose.patch'
        & git -C $path apply --reverse --check $patch
        if ($LASTEXITCODE -ne 0) { throw 'FoundationPose patch is not applied exactly' }
        & git -C $path diff --quiet -- . ':(exclude)estimater.py' ':(exclude)learning/training/predict_score.py'
        if ($LASTEXITCODE -ne 0) { throw 'FoundationPose has unexpected tracked modifications' }
    } else {
        & git -C $path diff --quiet
        if ($LASTEXITCODE -ne 0) { throw "$($item.Key) has tracked modifications" }
    }
    $untracked = @(& git -C $path ls-files --others --exclude-standard).Count
    Write-Host "OK: $($item.Key)@$($item.Value.commit) (untracked local files: $untracked)"
}
