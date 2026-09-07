[CmdletBinding()]
param([switch]$CheckOnly, [string]$WorkspaceRoot)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'WiseUi.Paths.ps1')

$workspace = Get-WiseUiWorkspaceRoot $WorkspaceRoot
$dependencies = Get-WiseUiDependencyRoot $workspace
$serverRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$docker = Require-WiseUiCommand 'docker.exe' 'Docker Desktop CLI'
$foundationRoot = Require-WiseUiDirectory (Join-Path $dependencies 'FoundationPose') 'FoundationPose checkout'
$entry = Require-WiseUiFile (Join-Path $serverRoot 'integrations\foundationpose\fp_server_gxr.py') 'FoundationPose service entry point'
$meshCandidate = $env:FP_MESH
if ([string]::IsNullOrWhiteSpace($meshCandidate)) { $meshCandidate = Join-Path $foundationRoot 'my_data\joke_book\textured_meshes\joke_book_hl2c.obj' }
$mesh = Require-WiseUiFile $meshCandidate 'FoundationPose book mesh'
$meta = Require-WiseUiFile ($mesh + '.meta') 'FoundationPose mesh metadata'
$rootPrefix = $foundationRoot.TrimEnd('\') + '\'
if (-not $mesh.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) { throw "FP_MESH must be inside FoundationPose: $mesh" }
$meshRelative = $mesh.Substring($rootPrefix.Length)
$mtlMatch = Select-String -LiteralPath $mesh -Pattern '^mtllib\s+(.+)$' | Select-Object -First 1
if ($null -eq $mtlMatch) { throw "Mesh does not declare mtllib: $mesh" }
$mtlName = $mtlMatch.Matches[0].Groups[1].Value.Trim()
$mtl = Require-WiseUiFile (Join-Path (Split-Path -Parent $mesh) $mtlName) 'FoundationPose material'
$textureMatch = Select-String -LiteralPath $mtl -Pattern '^map_Kd\s+(.+)$' | Select-Object -First 1
if ($null -eq $textureMatch) { throw "Material does not declare map_Kd: $mtl" }
$textureName = $textureMatch.Matches[0].Groups[1].Value.Trim()
$texture = Require-WiseUiFile (Join-Path (Split-Path -Parent $mtl) $textureName) 'FoundationPose texture'
$image = if ($env:FP_IMAGE) { $env:FP_IMAGE } else { 'foundationpose:latest' }
$container = if ($env:FP_CONTAINER_NAME) { $env:FP_CONTAINER_NAME } else { 'wiseui-hl2-foundationpose' }
$samAddress = if ($env:SAM3_SERVER_ADDR) { $env:SAM3_SERVER_ADDR } else { 'tcp://host.docker.internal:5556' }
$amp = if ($env:FP_AMP) { $env:FP_AMP } else { '0' }

Write-Output 'PORT=8000'
Write-Output "DOCKER=$docker"
Write-Output "ENTRY=$entry"
Write-Output "MESH=$mesh"
Write-Output "META=$meta"
Write-Output "MTL=$mtl"
Write-Output "TEXTURE=$texture"
Write-Output "IMAGE=$image"
if ($CheckOnly) { return }

$meshContainer = '/workspace/FoundationPose/' + $meshRelative.Replace('\', '/')
$arguments = @(
    'run', '--rm', '--gpus', 'all', '--name', $container,
    '-p', '8000:8000', '--add-host', 'host.docker.internal:host-gateway', '--ipc=host',
    '-e', 'NVIDIA_DISABLE_REQUIRE=1', '-e', "SAM3_SERVER_ADDR=$samAddress", '-e', "FP_AMP=$amp",
    '-e', 'PYTHONPATH=/workspace/FoundationPose',
    '--mount', "type=bind,source=$foundationRoot,target=/workspace/FoundationPose",
    '--mount', "type=bind,source=$entry,target=/workspace/wiseui/fp_server_gxr.py,readonly",
    '-w', '/workspace/FoundationPose', $image,
    'python', '/workspace/wiseui/fp_server_gxr.py', '--mesh', $meshContainer, '--port', '8000'
)
& $docker @arguments
if ($LASTEXITCODE -ne 0) { throw "FoundationPose server exited with code $LASTEXITCODE" }
