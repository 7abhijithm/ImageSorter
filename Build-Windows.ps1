param(
    [string]$Version = "2.2.0",
    [switch]$TestModels
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version" }

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed: $LASTEXITCODE" }
}

# Release artifacts must correspond to one committed source snapshot.
$dirty = @(Invoke-Checked "git" @("status", "--porcelain"))
if ($dirty.Count -ne 0) { throw "Commit or otherwise resolve all repository changes before a release build." }
$commit = (Invoke-Checked "git" @("rev-parse", "HEAD")).Trim()
$tree = (Invoke-Checked "git" @("rev-parse", "HEAD^{tree}")).Trim()
$sourceVersion = (Invoke-Checked "py" @("-3.12", "-c", "from app_version import __version__; print(__version__)")).Trim()
if ($sourceVersion -ne $Version) { throw "Requested version $Version does not match source version $sourceVersion." }

$runId = [Guid]::NewGuid().ToString("N").Substring(0, 12)
$name = "ImageSorter-v$Version-Windows"
$distPath = Join-Path $PSScriptRoot "dist\v$Version"
$buildPath = Join-Path $PSScriptRoot "build\v$Version-$runId"
$venvPath = Join-Path $PSScriptRoot ".build-venv\v$Version-$runId"
if (Test-Path -LiteralPath $distPath) {
    throw "Release output already exists: $distPath. Preserve/rename it before rebuilding."
}
New-Item -ItemType Directory -Path (Split-Path $distPath -Parent), (Split-Path $buildPath -Parent) -Force | Out-Null
New-Item -ItemType Directory -Path $distPath, $buildPath -ErrorAction Stop | Out-Null
$specPath = Join-Path $buildPath "spec"
$workPath = Join-Path $buildPath "work"
New-Item -ItemType Directory -Path $specPath, $workPath -ErrorAction Stop | Out-Null
New-Item -ItemType Directory -Path (Split-Path $venvPath -Parent) -Force | Out-Null

Write-Host "Creating a fresh CPU-only build environment: $venvPath"
Invoke-Checked "py" @("-3.12", "-m", "venv", $venvPath)
$python = Join-Path $venvPath "Scripts\python.exe"
Invoke-Checked $python @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Checked $python @("-m", "pip", "install", "torch>=2.6", "torchvision", "--index-url", "https://download.pytorch.org/whl/cpu")
Invoke-Checked $python @("-m", "pip", "install", "-r", "requirements.txt", "pyinstaller", "pytest")
Invoke-Checked $python @("-m", "pip", "check")
Invoke-Checked $python @("-c", "import torch; assert torch.version.cuda is None, 'Expected a CPU-only PyTorch build'; print('PyTorch:', torch.__version__)")

$previousQt = [Environment]::GetEnvironmentVariable("QT_QPA_PLATFORM", "Process")
try {
    $env:QT_QPA_PLATFORM = "offscreen"
    Invoke-Checked $python @("-m", "pytest", "-q")
    Invoke-Checked $python @("scripts\release_smoke.py")
} finally {
    [Environment]::SetEnvironmentVariable("QT_QPA_PLATFORM", $previousQt, "Process")
}

Invoke-Checked $python @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--console",
    "--name", $name, "--distpath", $distPath, "--workpath", $workPath, "--specpath", $specPath,
    "--collect-all", "transformers", "--collect-all", "torch", "--collect-all", "torchvision",
    "--collect-all", "safetensors", "--collect-all", "pillow_heif", "--collect-all", "cv2",
    "--recursive-copy-metadata", "transformers", "--hidden-import", "PIL.ImageQt", "gui.py"
)
$exe = Join-Path $distPath "$name.exe"
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Executable was not produced." }
$reportedVersion = (Invoke-Checked $exe @("--engine", "--version")).Trim()
if ($reportedVersion -ne "ImageSorter $Version") { throw "Built executable reports unexpected version: $reportedVersion" }
$smokeArgs = @("scripts\release_smoke.py", "--exe", $exe)
if ($TestModels) { $smokeArgs += @("--visual-device", "cpu", "--person") }
Invoke-Checked $python $smokeArgs

# Preserve dependency versions and source provenance alongside the executable.
$deps = Join-Path $distPath "build-dependencies.txt"
Invoke-Checked $python @("-m", "pip", "freeze") | Set-Content -LiteralPath $deps -Encoding UTF8
$info = Join-Path $distPath "build-info.json"
$pythonVersion = (Invoke-Checked $python @("-c", "import platform; print(platform.python_version())")).Trim()
$torchVersion = (Invoke-Checked $python @("-c", "import torch; print(torch.__version__)")).Trim()
[ordered]@{
    version = $Version
    source_commit = $commit
    source_tree = $tree
    built_utc = [DateTime]::UtcNow.ToString("o")
    python = $pythonVersion
    pytorch = $torchVersion
    compute = "cpu"
    model_smoke_performed = [bool]$TestModels
    executable = "$name.exe"
} | ConvertTo-Json | Set-Content -LiteralPath $info -Encoding UTF8

$notices = Join-Path $buildPath "ThirdPartyNotices"
$noticeZip = Join-Path $distPath "ImageSorter-v$Version-ThirdPartyNotices.zip"
Invoke-Checked $python @("scripts\collect_notices.py", "--output", $notices)
Compress-Archive -LiteralPath $notices -DestinationPath $noticeZip -ErrorAction Stop

$assets = @($exe, $deps, $info, $noticeZip)
$hashes = foreach ($asset in $assets) {
    "$((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash.ToLowerInvariant())  $([IO.Path]::GetFileName($asset))"
}
$hashes | Set-Content -LiteralPath (Join-Path $distPath "SHA256SUMS.txt") -Encoding ASCII
Write-Host "Build and requested smoke tests completed: $distPath" -ForegroundColor Green
Write-Host "Before publishing: manually test the GUI, review third-party redistribution requirements and generated notices, then verify checksums."
Write-Host "The standalone Windows build uses CPU PyTorch; model files are downloaded on first use."
Write-Host "Build environment retained for inspection: $venvPath"
