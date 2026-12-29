# Builds dist\Marks-Setup-<version>.exe. The version stands only in marks\__init__.py.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$version = (Select-String -Path marks\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
function Invoke-Step { param([scriptblock]$Do) & $Do; if ($LASTEXITCODE) { throw "Step failed: $Do" } }
Invoke-Step { npm --prefix ui run build }
Invoke-Step { .\.venv\Scripts\python.exe packaging\make_icon.py }
Invoke-Step { .\.venv\Scripts\python.exe -m PyInstaller packaging\marks.spec --noconfirm --log-level ERROR }
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
Invoke-Step { & $iscc /Q "/DVersion=$version" packaging\marks.iss }
Get-Item "dist\Marks-Setup-$version.exe"
