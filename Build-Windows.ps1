param([string]$Version = "2.0.0")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version" }
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed: $LASTEXITCODE" }
}
Invoke-Checked "py" @("-3.12","-m","venv",".build-venv")
$python = Join-Path $PSScriptRoot ".build-venv\Scripts\python.exe"
Invoke-Checked $python @("-m","pip","install","torch","torchvision","--index-url","https://download.pytorch.org/whl/cpu")
Invoke-Checked $python @("-m","pip","install","-r","requirements.txt","pyinstaller","pytest")
Invoke-Checked $python @("-m","pytest","-q")
$name = "ImageSorter-v$Version-Windows"
Invoke-Checked $python @("-m","PyInstaller","--noconfirm","--clean","--onefile","--console","--name",$name,"--collect-all","transformers","--collect-all","torch","--collect-all","torchvision","--collect-all","safetensors","--collect-all","pillow_heif","--collect-all","cv2","--recursive-copy-metadata","transformers","--hidden-import","PIL.ImageQt","gui.py")
$exe = Join-Path $PSScriptRoot "dist\$name.exe"
Invoke-Checked $exe @("--engine","--help")
"$((Get-FileHash $exe -Algorithm SHA256).Hash.ToLower())  $name.exe" | Set-Content "dist\SHA256SUMS.txt" -Encoding ascii
Write-Host "Build complete. Test the GUI and real scans before publishing."
