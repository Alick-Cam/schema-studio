param([string]$DistPath = 'dist')

$ErrorActionPreference = 'Stop'

if (-not $IsWindows -and $PSVersionTable.PSEdition -eq 'Core') {
    throw 'Build the Windows executable on Windows.'
}

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot
$venvPython = Join-Path $repoRoot '.venv/Scripts/python.exe'
$python = if (Test-Path $venvPython) { $venvPython } else { 'python' }
$licenseData = (Join-Path $repoRoot 'LICENSE') + ':.'

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name SchemaStudio --add-data $licenseData --distpath $DistPath --workpath build/pyinstaller --specpath build app.py
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller build failed.'
}

Write-Host "Built $DistPath/SchemaStudio.exe"
