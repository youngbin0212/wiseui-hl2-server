[CmdletBinding()]
param(
    [string]$WorkspaceRoot = $env:WISEUI_HL2_ROOT,
    [string]$Hl2ssSource,
    [string]$Sam3Source,
    [string]$FoundationPoseSource,
    [switch]$SkipRemoteUrlCheck
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($WorkspaceRoot)) {
    $WorkspaceRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
}
$WorkspaceRoot = [System.IO.Path]::GetFullPath($WorkspaceRoot)
$serverRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$lockPath = Join-Path $serverRoot 'config\dependencies.lock.yaml'
$dependencyRoot = Join-Path $WorkspaceRoot 'dependencies'

function Read-DependencyLock([string]$Path) {
    $entries = [ordered]@{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -match '^([a-z0-9]+):\s*\{url:\s*([^,]+),\s*commit:\s*([^,}\s]+)(?:,\s*patch:\s*([^}\s]+))?\}') {
            $entries[$Matches[1]] = [pscustomobject]@{
                name = $Matches[1]
                url = $Matches[2].Trim()
                commit = $Matches[3].Trim()
                patch = if ($Matches[4]) { $Matches[4].Trim() } else { '' }
            }
        }
    }
    if ($entries.Count -ne 3) { throw "Could not parse dependency lock: $Path" }
    return $entries
}

function Invoke-Git([string]$Repository, [string[]]$Arguments) {
    $output = & git -C $Repository @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "git -C $Repository $($Arguments -join ' ') failed:`n$($output -join "`n")"
    }
    return ($output -join "`n").Trim()
}

function Normalize-Remote([string]$Value) {
    return $Value.Trim().TrimEnd('/').ToLowerInvariant() -replace '\.git$', ''
}

$lock = Read-DependencyLock $lockPath
$specs = @(
    [pscustomobject]@{ key='hl2ss'; directory='hl2ss'; source=$Hl2ssSource },
    [pscustomobject]@{ key='sam3'; directory='sam3'; source=$Sam3Source },
    [pscustomobject]@{ key='foundationpose'; directory='FoundationPose'; source=$FoundationPoseSource }
)
New-Item -ItemType Directory -Path $dependencyRoot -Force | Out-Null

foreach ($spec in $specs) {
    $entry = $lock[$spec.key]
    $destination = Join-Path $dependencyRoot $spec.directory
    $exists = Test-Path -LiteralPath $destination -PathType Container
    if ($exists) {
        if (-not (Test-Path -LiteralPath (Join-Path $destination '.git'))) {
            throw "Existing dependency is not a Git checkout: $destination"
        }
        $dirty = Invoke-Git $destination @('status', '--porcelain')
        if ($dirty) { throw "Dirty checkout: $destination`n$dirty" }
    } else {
        $source = if ([string]::IsNullOrWhiteSpace($spec.source)) { $entry.url } else { $spec.source }
        & git clone --no-checkout $source $destination
        if ($LASTEXITCODE -ne 0) { throw "Clone failed: $source -> $destination" }
        if (-not [string]::IsNullOrWhiteSpace($spec.source)) {
            Invoke-Git $destination @('remote', 'set-url', 'origin', $entry.url) | Out-Null
        }
    }

    if (-not $SkipRemoteUrlCheck) {
        $remote = Invoke-Git $destination @('remote', 'get-url', 'origin')
        if ((Normalize-Remote $remote) -ne (Normalize-Remote $entry.url)) {
            throw "Remote mismatch for $($spec.key): $remote"
        }
    }

    if ($exists) {
        $head = Invoke-Git $destination @('rev-parse', 'HEAD')
        $resolvedPin = Invoke-Git $destination @('rev-parse', $entry.commit)
        if ($head -ne $resolvedPin) {
            throw "HEAD mismatch for $($spec.key): $head, expected $resolvedPin"
        }
    } else {
        Invoke-Git $destination @('checkout', '--detach', $entry.commit) | Out-Null
    }

    if ($entry.patch) {
        $patchPath = Join-Path $serverRoot $entry.patch.Replace('/', '\')
        & git -C $destination apply --check $patchPath
        if ($LASTEXITCODE -ne 0) { throw "Patch check failed: $patchPath" }
        & git -C $destination apply $patchPath
        if ($LASTEXITCODE -ne 0) { throw "Patch apply failed: $patchPath" }
    }
    Write-Host "Ready: $($spec.key)@$($entry.commit)"
}
