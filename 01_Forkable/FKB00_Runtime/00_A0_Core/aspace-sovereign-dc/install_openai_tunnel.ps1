<#
.SYNOPSIS
  Idempotent installer & configurator for OpenAI Secure MCP Tunnel (openai/tunnel-client v0.0.23).
.DESCRIPTION
  - Pins openai/tunnel-client v0.0.23 and verifies SHA256SUMS.
  - Protects ~/.aspace/dc/secrets with current-user-only NTFS ACLs.
  - Connects to the local authenticated AMF relay (http://127.0.0.1:54300/mcp), never the raw gateway.
  - Wires openai_tunnel_supervisor.py with backoff, /readyz healthcheck, and Windows autostart.
#>
param(
  [string]$TunnelId = "",
  [switch]$RotateApiKey,
  [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'

$tag = "v0.0.23"
$asset = "tunnel-client-$tag-windows-amd64.zip"
$expectedSha = "9a6916c05318ec1eca4caeb2b1706e6f888560476633784aa93b887519bc5e36"

$dcRoot = Join-Path $HOME ".aspace\dc"
$binDir = Join-Path $dcRoot "bin"
$secretsDir = Join-Path $dcRoot "secrets"
$logsDir = Join-Path $dcRoot "logs"
$binExe = Join-Path $binDir "tunnel-client.exe"
$keyFile = Join-Path $secretsDir "openai_tunnel_key.txt"
$cfgFile = Join-Path $dcRoot "openai-tunnel.yaml"
$launchCmd = Join-Path $dcRoot "launch-openai-tunnel.cmd"
$supScript = Join-Path $PSScriptRoot "openai_tunnel_supervisor.py"

if ($CheckOnly) {
  $hasBin = Test-Path $binExe
  $hasKey = Test-Path $keyFile
  $hasCfg = Test-Path $cfgFile
  $ready = $false
  try { $r = Invoke-WebRequest "http://127.0.0.1:54301/readyz" -TimeoutSec 2; $ready = ($r.StatusCode -eq 200) } catch {}
  [pscustomobject]@{
    version    = $tag
    binary     = $hasBin
    secret_key = $hasKey
    config     = $hasCfg
    readyz     = $ready
  } | ConvertTo-Json -Compress
  exit 0
}

New-Item -ItemType Directory -Force $binDir, $secretsDir, $logsDir | Out-Null

# Protect secrets directory: current user only
icacls $secretsDir /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F" | Out-Null

# 1. Install pinned binary if missing
if (-not (Test-Path $binExe)) {
  $tmp = Join-Path $dcRoot "tmp-tc-install"
  New-Item -ItemType Directory -Force $tmp | Out-Null
  gh release download $tag -R openai/tunnel-client -p $asset -p "SHA256SUMS.txt" -D $tmp --clobber | Out-Null
  $actual = (Get-FileHash (Join-Path $tmp $asset) -Algorithm SHA256).Hash.ToLower()
  if ($actual -ne $expectedSha) { throw "SHA256 mismatch for $asset ($actual != $expectedSha)" }
  Expand-Archive -Path (Join-Path $tmp $asset) -DestinationPath $tmp -Force
  $exe = Get-ChildItem $tmp -Recurse -Filter "tunnel-client.exe" | Select-Object -First 1
  Copy-Item $exe.FullName $binExe -Force
  Remove-Item $tmp -Recurse -Force
}
Write-Host "[1/5] tunnel-client $tag verifie : $binExe" -ForegroundColor Green

# 2. Prompt for runtime API key (Tunnels Read + Use) securely if missing or rotating
if ($RotateApiKey -or -not (Test-Path $keyFile)) {
  Write-Host "[2/5] Cle runtime OpenAI requise (permissions minimales : Tunnels Read + Use)." -ForegroundColor Cyan
  Write-Host "      Cree-la ici : https://platform.openai.com/settings/organization/api-keys" -ForegroundColor DarkGray
  $sec = Read-Host -Prompt "Colle CONTROL_PLANE_API_KEY (masque)" -AsSecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
  try { $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr).Trim() }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
  if (-not $plain) { throw "Cle vide refusee." }
  [System.IO.File]::WriteAllText($keyFile, $plain + "`n", (New-Object Text.UTF8Encoding($false)))
  icacls $keyFile /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
}
Write-Host "[2/5] Secret protege (ACL utilisateur uniquement) : $keyFile" -ForegroundColor Green

# 3. Write YAML config referencing file: secret (never literal key)
if (-not $TunnelId -and (Test-Path $cfgFile)) {
  $m = Select-String -Path $cfgFile -Pattern 'tunnel_id:\s*"([^"]+)"'
  if ($m) { $TunnelId = $m.Matches[0].Groups[1].Value }
}
if (-not $TunnelId) {
  Write-Host "[3/5] Tunnel ID requis (cree sur https://platform.openai.com/settings/organization/tunnels)." -ForegroundColor Cyan
  $TunnelId = (Read-Host -Prompt "Entre CONTROL_PLANE_TUNNEL_ID (ex: tunnel_...)").Trim()
}
if ($TunnelId -notmatch '^tunnel_[a-zA-Z0-9_-]{8,}$') {
  throw "Format TunnelId invalide: '$TunnelId' (attendu: tunnel_...)"
}

$keyFileFwd = $keyFile -replace '\\','/'
$yaml = @"
config_version: 1
control_plane:
  base_url: "https://api.openai.com"
  tunnel_id: "$TunnelId"
  api_key: "file:$keyFileFwd"
health:
  listen_addr: "127.0.0.1:54301"
admin_ui:
  open_browser: false
  enabled: false
log:
  level: info
  format: json
harpoon:
  allow_plaintext_http: true
mcp:
  server_urls:
    - channel: main
      url: "http://127.0.0.1:54300/mcp"
"@
[System.IO.File]::WriteAllText($cfgFile, $yaml, (New-Object Text.UTF8Encoding($false)))
Write-Host "[3/5] Config ecrite : $cfgFile (cible: http://127.0.0.1:54300/mcp)" -ForegroundColor Green

# 4. Run doctor check
Write-Host "[4/5] Execution de tunnel-client doctor..." -ForegroundColor Cyan
& $binExe doctor --config $cfgFile
if ($LASTEXITCODE -ne 0) { throw "tunnel-client doctor a echoue (code $LASTEXITCODE)" }

# 5. Wire launcher, autostart Run key, and detached supervisor
$cmd = "@echo off`r`n`"C:\Python314\pythonw.exe`" `"$supScript`"`r`n"
[System.IO.File]::WriteAllText($launchCmd, $cmd, [System.Text.Encoding]::ASCII)
New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'ASpace Sovereign DC OpenAI Tunnel' -Value "`"$launchCmd`"" -PropertyType String -Force | Out-Null

# Stop previous supervisor/tunnel-client cleanly
Get-CimInstance Win32_Process | Where-Object { ($_.Name -match '^python' -and $_.CommandLine -match 'openai_tunnel_supervisor\.py') -or $_.Name -eq 'tunnel-client.exe' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue }
Start-Sleep -Milliseconds 600

$spawn = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine="`"C:\Python314\pythonw.exe`" `"$supScript`""}
Write-Host "[5/5] Superviseur OpenAI Tunnel lance (PID=$($spawn.ProcessId)), attente /readyz..." -ForegroundColor Cyan

$ready = $false
for ($i=0; $i -lt 25; $i++) {
  Start-Sleep -Milliseconds 600
  try {
    $r = Invoke-WebRequest "http://127.0.0.1:54301/readyz" -TimeoutSec 2
    if ($r.StatusCode -eq 200) { $ready = $true; break }
  } catch {}
}
if (-not $ready) { throw "tunnel-client /readyz non pret apres 15s. Voir $logsDir\openai-tunnel.log" }
Write-Host "[OK] OpenAI Secure MCP Tunnel READY (127.0.0.1:54301/readyz = 200) -> $TunnelId" -ForegroundColor Green
