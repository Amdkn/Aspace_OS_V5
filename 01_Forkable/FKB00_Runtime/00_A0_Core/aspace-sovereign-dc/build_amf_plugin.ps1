$ErrorActionPreference = 'Stop'
$src = Join-Path $PSScriptRoot "amf-plugin"
$dist = Join-Path $PSScriptRoot "dist"
$zip = Join-Path $dist "aspace-amf-plugin-v1.1.0.zip"

# Strict secret scan before packaging
$hits = Select-String -Path (Get-ChildItem $src -Recurse -File).FullName -Pattern '(amf_[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9]{16,}|rt_[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,})' -ErrorAction SilentlyContinue
if ($hits) {
  $hits | Format-Table Path, LineNumber, Line
  throw "ABORT: Secret pattern detected inside amf-plugin!"
}

New-Item -ItemType Directory -Force $dist | Out-Null
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "$src\*" -DestinationPath $zip -CompressionLevel Optimal
$sha = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
Write-Host "PLUGIN_BUILT_OK: $zip (SHA256=$sha, 0 secrets)" -ForegroundColor Green
