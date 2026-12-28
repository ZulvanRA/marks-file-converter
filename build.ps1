# Builds dist\Marks-Setup-1.0.0.exe
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Step { param([scriptblock]$Do) & $Do; if ($LASTEXITCODE) { throw "Step failed: $Do" } }
Invoke-Step { npm --prefix ui run build }
Invoke-Step { .\.venv\Scripts\python.exe packaging\make_icon.py }
Invoke-Step { .\.venv\Scripts\python.exe -m PyInstaller packaging\marks.spec --noconfirm --log-level ERROR }
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
Invoke-Step { & $iscc /Q packaging\marks.iss }
Get-Item dist\Marks-Setup-1.0.0.exe
