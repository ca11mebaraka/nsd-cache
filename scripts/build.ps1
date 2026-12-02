param([string]$Bundle = "dist/offline")
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Bundle)
    New-Item -ItemType Directory -Force $out | Out-Null
    npm --prefix frontend ci
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
    npm --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw 'web build failed' }
    uv sync --locked --python 3.12
    if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }
    $staging = Join-Path ([System.IO.Path]::GetTempPath()) ([System.Guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Force $staging | Out-Null
    try {
        Copy-Item -Recurse src $staging
        Copy-Item pyproject.toml $staging
        Copy-Item -Recurse frontend/dist (Join-Path $staging 'src/naumen_cache/web')
        uv run --locked python -m build --wheel --outdir $out $staging
        if ($LASTEXITCODE -ne 0) { throw 'Python build failed' }
        $requirements = Join-Path $out 'runtime-requirements.txt'
        uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file $requirements
        if ($LASTEXITCODE -ne 0) { throw 'requirements export failed' }
        py -3.12 -m pip download --only-binary=:all: --require-hashes --dest $out -r $requirements
        if ($LASTEXITCODE -ne 0) { throw 'wheel download failed' }
        Copy-Item scripts/install.ps1 $out
    } finally {
        Remove-Item -Recurse -Force $staging
    }
} finally {
    Pop-Location
}
