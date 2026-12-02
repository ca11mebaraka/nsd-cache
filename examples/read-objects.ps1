param([string]$Entity = 'requests')
if (-not $env:NAUMEN_CACHE_TOKEN) { throw 'Set NAUMEN_CACHE_TOKEN in the current process' }
$encoded = [Uri]::EscapeDataString($Entity)
Invoke-RestMethod -Uri "http://127.0.0.1:8876/api/v1/entities/$encoded/objects?limit=50" `
    -Headers @{ Authorization = "Bearer $env:NAUMEN_CACHE_TOKEN" } `
    -MaximumRedirection 0 -TimeoutSec 10
