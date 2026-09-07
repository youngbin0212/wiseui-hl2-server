function Get-WiseUiWorkspaceRoot([string]$RequestedRoot) {
    $value = $RequestedRoot
    if ([string]::IsNullOrWhiteSpace($value)) { $value = $env:WISEUI_HL2_ROOT }
    if ([string]::IsNullOrWhiteSpace($value)) {
        $value = Join-Path $PSScriptRoot '..\..\..'
    }
    return [System.IO.Path]::GetFullPath($value)
}

function Get-WiseUiDependencyRoot([string]$WorkspaceRoot) {
    $value = $env:WISEUI_HL2_DEPENDENCY_ROOT
    if ([string]::IsNullOrWhiteSpace($value)) { $value = Join-Path $WorkspaceRoot 'dependencies' }
    return [System.IO.Path]::GetFullPath($value)
}

function Require-WiseUiFile([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "$Label is missing: $Path" }
    return (Resolve-Path -LiteralPath $Path).Path
}

function Require-WiseUiDirectory([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) { throw "$Label is missing: $Path" }
    return (Resolve-Path -LiteralPath $Path).Path
}

function Require-WiseUiCommand([string]$Name, [string]$Label) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($null -eq $command) { throw "$Label is not available: $Name" }
    return $command.Source
}
