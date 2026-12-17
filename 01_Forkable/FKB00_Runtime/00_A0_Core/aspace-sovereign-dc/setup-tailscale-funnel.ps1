<#
.SYNOPSIS
  Configure Tailscale Funnel in front of the Sovereign DC authenticated relay (127.0.0.1:54300).
.DESCRIPTION
  Idempotent setup script:
  1. Verifies Tailscale CLI is installed and logged in.
  2. Enables `tailscale funnel --bg 54300` (HTTPS 443 -> 127.0.0.1:54300).
  3. Writes the resolved https://<host>.<tailnet>.ts.net/mcp URL into
     ~/.aspace/dc/run/relay_config.json so the Chrome AMF Dashboard displays it.
  4. Verifies public /health = 200 and public /mcp without token = 401.
#>
$ErrorActionPreference = 'Stop'

$ts = @(
  "C:\Program Files\Tailscale\tailscale.exe",
  "C:\Program Files\Tailscale IPN\tailscale.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $ts) {
  $cmd = Get-Command tailscale.exe -ErrorAction SilentlyContinue
  if ($cmd) { $ts = $cmd.Source }
}

if (-not $ts) {
  Write-Host "[ACTION REQUISE] tailscale.exe CLI introuvable." -ForegroundColor Yellow
  Write-Host "Installe Tailscale complet avec :" -ForegroundColor Cyan
  Write-Host "  winget install --id Tailscale.Tailscale -e"
  Write-Host "Puis connecte-toi (tailscale login) et relance ce script."
  exit 2
}

$statusJson = & $ts status --json 2>&1
if ($LASTEXITCODE -ne 0) {
  Write-Host "[ACTION REQUISE] Tailscale n'est pas connecte. Lance : & `"$ts`" login" -ForegroundColor Yellow
  exit 3
}

$st = $statusJson | ConvertFrom-Json
if ($st.BackendState -ne 'Running') {
  Write-Host "[ACTION REQUISE] Tailscale BackendState=$($st.BackendState). Lance : & `"$ts`" up" -ForegroundColor Yellow
  exit 3
}

$dns = ($st.Self.DNSName).TrimEnd('.')
if (-not $dns) { throw "MagicDNS non actif sur ce tailnet. Active MagicDNS + HTTPS dans la console Tailscale." }

Write-Host "[1/3] Activation Tailscale Funnel -> http://127.0.0.1:54300 ..." -ForegroundColor Cyan
& $ts funnel --bg 54300
if ($LASTEXITCODE -ne 0) {
  Write-Host "[ACTION REQUISE] Si Tailscale affiche un lien https://login.tailscale.com/f/funnel/..., clique dessus pour autoriser Funnel sur ton tailnet puis relance ce script." -ForegroundColor Yellow
  exit 4
}

$publicBase = "https://$dns"
$publicMcp = "$publicBase/mcp"
$cfgPath = Join-Path $HOME ".aspace\dc\run\relay_config.json"
$cfg = [ordered]@{
  public_url  = $publicMcp
  tunnel_mode = "tailscale-funnel"
  dns_name    = $dns
  updated_at  = (Get-Date).ToString("o")
}
$cfg | ConvertTo-Json -Depth 4 | Set-Content $cfgPath -Encoding UTF8
Write-Host "[2/3] Config ecrite : $cfgPath -> $publicMcp" -ForegroundColor Green

Write-Host "[3/3] Verification E2E publique..." -ForegroundColor Cyan
$h = Invoke-RestMethod "$publicBase/health" -TimeoutSec 10
Write-Host ("      GET /health -> " + ($h | ConvertTo-Json -Compress)) -ForegroundColor Green

try {
  Invoke-WebRequest "$publicMcp" -Method Post -ContentType "application/json" -Body '{"jsonrpc":"2.0","id":1,"method":"initialize"}' -TimeoutSec 10 | Out-Null
  throw "SECURITE: /mcp a repondu 200 sans token!"
} catch {
  $code = $_.Exception.Response.StatusCode.value__
  if ($code -ne 401) { throw "Attendu 401 sans token, recu HTTP $code" }
  Write-Host "      POST /mcp sans token -> HTTP 401 (PASS)" -ForegroundColor Green
}

Write-Host "`n[OK] Sovereign DC pret pour ChatGPT / Claude / Gemini / Muse : $publicMcp" -ForegroundColor Green
