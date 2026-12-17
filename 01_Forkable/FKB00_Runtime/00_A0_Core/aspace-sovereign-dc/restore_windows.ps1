param([switch]$InstallChrome)
$ErrorActionPreference = 'Stop'
$pin = '207c788513a09c20be2f6cf753777823acfb5072'
$repo = Join-Path $HOME '.aspace\sources\Aspace_OS_V3'
$root = Join-Path $HOME '.aspace\dc'
$control = Join-Path $root 'dc.ps1'
if (-not (Test-Path $repo)) {
  New-Item -ItemType Directory -Force (Split-Path $repo) | Out-Null
  git clone --depth 1 --filter=blob:none --sparse --branch main https://github.com/Amdkn/Aspace_OS_V3.git $repo
  if ($LASTEXITCODE -ne 0) { throw 'V3 clone failed' }
  git -C $repo fetch --depth 1 origin $pin
  if ($LASTEXITCODE -ne 0) { throw 'V3 pin fetch failed' }
  git -C $repo checkout --detach $pin
  if ($LASTEXITCODE -ne 0) { throw 'V3 pin checkout failed' }
  git -C $repo sparse-checkout set 10_Tech_OS/machine_fabric 10_Tech_OS/reports
  if ($LASTEXITCODE -ne 0) { throw 'V3 sparse checkout failed' }
}
$head = (git -C $repo rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $head -ne $pin) { throw "Unexpected source checkout: $head" }
$source = Join-Path $repo '10_Tech_OS\machine_fabric'
if (-not (Test-Path $control)) {
  & (Join-Path $source 'runtime\dc.ps1') install -RepoRoot $repo -NoAutostart
}
$configPath = Join-Path $root 'config.json'
$config = Get-Content $configPath -Raw | ConvertFrom-Json
if ($config.repo_root -ne $repo) { throw 'Existing runtime belongs to a different checkout; refusing takeover' }
# The upstream launcher may reach its 20-second deadline before the daemon
# finishes starting. Patch only this known installed launcher, never V3.
$content = Get-Content $control -Raw
if ($content.Contains('AddSeconds(20)')) {
  Copy-Item $control ($control+'.pre-recovery-timeout.bak') -ErrorAction Stop
  [IO.File]::WriteAllText($control,$content.Replace('AddSeconds(20)','AddSeconds(60)'),(New-Object Text.UTF8Encoding($false)))
}
# GENESIS 2026-12-17: the autostart launcher runs Windows PowerShell 5.1, where
# $IsWindows is undefined, so the upstream Run-key branches were silently skipped.
# Patch only the installed control script, idempotently, with a backup.
$content = Get-Content $control -Raw
$shim = 'if($null -eq $IsWindows){ $IsWindows = ($env:OS -eq ''Windows_NT'') } # genesis-ps51-shim'
if (-not $content.Contains('genesis-ps51-shim')) {
  Copy-Item $control ($control+'.pre-genesis-ps51.bak') -Force -ErrorAction Stop
  $content = $content.Replace('$ErrorActionPreference="Stop"', '$ErrorActionPreference="Stop"' + "`n" + $shim)
  if (-not $content.Contains('genesis-ps51-shim')) { throw 'PS 5.1 shim anchor not found in installed dc.ps1' }
  [IO.File]::WriteAllText($control,$content,(New-Object Text.UTF8Encoding($false)))
}
# GENESIS 2026-12-17: the supervisor published ONLINE even when the browser
# worker never reached UP. Keep core ONLINE semantics (bridge contract) but
# record the truthful worker state in the manifest. Installed copy only.
$sup = Join-Path $root 'supervisor.py'
$s = Get-Content $sup -Raw
if (-not $s.Contains('browser_worker')) {
  $a1 = 'deadline=time.time()+12'
  $a2 = 'if h.get("worker")=="UP":break'
  $a3 = '"state":"ONLINE",'
  if (-not ($s.Contains($a1) -and $s.Contains($a2) -and $s.Contains($a3))) { throw 'Supervisor anchors not found; refusing blind patch' }
  Copy-Item $sup ($sup+'.pre-genesis-worker.bak') -Force -ErrorAction Stop
  $s = $s.Replace($a1, 'worker_up=False; ' + $a1)
  $s = $s.Replace($a2, 'if h.get("worker")=="UP": worker_up=True; break')
  $s = $s.Replace($a3, $a3 + '"browser_worker":("UP" if worker_up else "NOT_CONFIRMED"),')
  [IO.File]::WriteAllText($sup,$s,(New-Object Text.UTF8Encoding($false)))
  python -m py_compile $sup
  if ($LASTEXITCODE -ne 0) { Copy-Item ($sup+'.pre-genesis-worker.bak') $sup -Force; throw 'Supervisor patch failed to compile; restored backup' }
}
$status = & $control status | ConvertFrom-Json
if ($status.state -eq 'STOPPED') {
  & $control start
  $status = & $control status | ConvertFrom-Json
}
if ($status.state -ne 'ONLINE') { throw "Sovereign DC is not ONLINE: $($status.state)" }
# Keep an already-working hosted transport available during cutover.
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$name = 'ASpace Sovereign DC'
$fallback = 'ASpace Hosted DC Fallback'
$expected = '"' + (Join-Path $root 'launch.cmd') + '"'
$old = (Get-ItemProperty $key -Name $name -ErrorAction SilentlyContinue).$name
if ($old -and $old -ne $expected) {
  if ($old -notmatch 'desktop-commander-device') { throw 'Unexpected existing autostart; refusing overwrite' }
  $saved = (Get-ItemProperty $key -Name $fallback -ErrorAction SilentlyContinue).$fallback
  if ($saved -and $saved -ne $old) { throw 'Fallback entry already differs' }
  New-ItemProperty $key -Name $fallback -Value $old -PropertyType String -Force | Out-Null
}
if ($old -ne $expected) { New-ItemProperty $key -Name $name -Value $expected -PropertyType String -Force | Out-Null }
if (-not $config.autostart) {
  $config.autostart = $true
  $config | ConvertTo-Json -Depth 8 | Set-Content $configPath -Encoding UTF8
}
if ($InstallChrome) {
  $env:CI_TESTING_INSTALLER = ''
  python (Join-Path $source 'm1\installer.py') install
  if ($LASTEXITCODE -ne 0) { throw 'Chrome native host install failed' }
}
[pscustomobject]@{state=$status.state; gateway=$status.gateway_url; source=$pin; autostart=$true} | ConvertTo-Json -Compress
