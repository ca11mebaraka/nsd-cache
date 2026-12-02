param([string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'NaumenCacheApp'))
$ErrorActionPreference = 'Stop'
$venv = Join-Path $InstallDir '.venv'
py -3.12 -m venv $venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 venv creation failed' }
$python = Join-Path $venv 'Scripts/python.exe'
$requirements = Join-Path $PSScriptRoot 'runtime-requirements.txt'
$wheel = @(Get-ChildItem (Join-Path $PSScriptRoot 'naumen_cache-*.whl'))
if ($wheel.Count -ne 1) { throw 'Expected one Naumen Cache wheel' }
& $python -m pip install --no-index --only-binary=:all: --require-hashes --find-links $PSScriptRoot -r $requirements
if ($LASTEXITCODE -ne 0) { throw 'offline dependency installation failed' }
& $python -m pip install --no-index --no-deps $wheel[0].FullName
if ($LASTEXITCODE -ne 0) { throw 'offline application installation failed' }
& $python -m naumen_cache --version
if ($LASTEXITCODE -ne 0) { throw 'installation verification failed' }
