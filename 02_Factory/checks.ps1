# 02_Factory/checks.ps1 — Gate déterministe Aspace Software Factory ("Agent proposes, code disposes")
param([string]$AppendOnlyBase = 'HEAD')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$pythonCmd = if (Test-Path ".venv/Scripts/python.exe") { ".venv/Scripts/python.exe" } elseif (Test-Path "00_Memoire/.venv/Scripts/python.exe") { "00_Memoire/.venv/Scripts/python.exe" } elseif (Get-Command python3 -ErrorAction SilentlyContinue | Where-Object Source -notmatch "WindowsApps") { "python3" } elseif (Get-Command python -ErrorAction SilentlyContinue | Where-Object Source -notmatch "WindowsApps") { "python" } else { $null }

$failures = @()
$total = 8
Write-Host "=== ASPACE FACTORY — DETERMINISTIC GATE ===" -ForegroundColor Cyan

# Chaque étape a son propre drapeau $ok : PASS/FAIL ne dépend jamais du compteur cumulatif.
function Write-Step([bool]$ok, [string]$extra = "") {
  if ($ok) { Write-Host " PASS$extra" -ForegroundColor Green } else { Write-Host " FAIL$extra" -ForegroundColor Red }
}

# 1. Vérifier que l'environnement et les 26 outils sont intacts (sortie conservée, code de sortie vérifié)
Write-Host "[1/$total] Doctor & Tools Check..." -NoNewline
$doctorOut = pwsh -NoProfile -ExecutionPolicy Bypass -File "$root\.vscode\doctor.ps1" 2>&1
$ok = ($LASTEXITCODE -eq 0)
if (-not $ok) { $failures += "doctor.ps1 failed (exit $LASTEXITCODE)" }
Write-Step $ok
if (-not $ok) { $doctorOut | Select-Object -Last 20 | ForEach-Object { Write-Host "    $_" } }

# 2. Vérifier l'absence de résidus OpenWiki
Write-Host "[2/$total] OpenWiki Purge Check..." -NoNewline
$ok = $true
if ((Test-Path "$root\.github\workflows\openwiki-update.yml") -or (Test-Path "$root\00_Memoire\openwiki")) {
  $failures += "OpenWiki residue found"
  $ok = $false
}
Write-Step $ok

# 3. Vérifier la validité de tous les fichiers JSON critiques
Write-Host "[3/$total] JSON Schema & Config Check..." -NoNewline
$ok = $true
foreach ($jf in @(".claude\settings.json", ".claude\settings.local.json", ".mcp.json", ".vscode\settings.json", ".vscode\tasks.json", ".vscode\mcp.json", "02_Factory\config.json")) {
  $p = Join-Path $root $jf
  if (-not (Test-Path $p)) { $failures += "Missing JSON: $jf"; $ok = $false; continue }
  try { Get-Content $p -Raw | ConvertFrom-Json | Out-Null } catch { $failures += "Invalid JSON: $jf"; $ok = $false }
}
Write-Step $ok

# 4. Vérifier le contrat DOX + WikiLLM + OKF v0.2
Write-Host "[4/$total] DOX & OKF v0.2 Bundle Check..." -NoNewline
$ok = $true
foreach ($cf in Get-ChildItem "$root\00_Memoire\bundle\concepts" -Filter *.md) {
  $raw = Get-Content $cf.FullName -Raw
  if ($raw -notmatch '(?s)^---\r?\n.*?\btype:\s*\S+.*?\r?\n---') {
    $failures += "Invalid OKF frontmatter in $($cf.Name)"
    $ok = $false
  }
}
Write-Step $ok

# 5. Valider le journal en HEAD, dans l'index et dans le répertoire de travail.
# Passer -AppendOnlyBase <commit> pour inclure les commits d'une branche.
Write-Host "[5/$total] Append-Only Log Guard..." -NoNewline
if (-not $pythonCmd) {
  $failures += "python absent - Append-Only Log Guard not executed"
  Write-Step $false " (python absent)"
} else {
  & $pythonCmd 02_Factory/verify_append_only_log.py --base $AppendOnlyBase
  $ok = ($LASTEXITCODE -eq 0)
  if (-not $ok) { $failures += "Append-Only Log Guard failed" }
  Write-Step $ok
}

# 6. Scan anti-fuite de secrets dans les fichiers suivis par Git
Write-Host "[6/$total] Secret Scanning Guard..." -NoNewline
$tracked = git ls-files 2>$null | Where-Object { ($_ -notmatch '(\.test\.(ts|js)|_test\.(ts|js)|test-fixtures)') -and (Test-Path $_ -PathType Leaf) }
if ($tracked) {
  $leaks = Select-String -Path $tracked -Pattern '(ghp_[A-Za-z0-9]{30,}|sk-ant-[A-Za-z0-9\-_]{20,}|AIza[0-9A-Za-z\-_]{35}|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY)' -EA SilentlyContinue
  $ok = -not $leaks
  if ($leaks) { $failures += "Secret leak detected in: $($leaks.Filename -join ', ')" }
  Write-Step $ok
} else { Write-Host " PASS (no tracked files yet)" -ForegroundColor Green }

# 7. Level 5 Semantic Gate (deterministic, fail-closed - D-N044 A2)
Write-Host "[7/$total] Level 5 Semantic Gate..." -NoNewline
if (-not $pythonCmd) {
  $failures += "python absent - Level 5 Semantic Gate not executed"
  Write-Step $false " (python absent)"
} else {
  & $pythonCmd 02_Factory/semantic_gate.py
  $ok = ($LASTEXITCODE -eq 0)
  if (-not $ok) { $failures += "Level 5 Semantic Gate failed" }
  Write-Step $ok
}

# 8. Tests unitaires (Factory + pont sovereign-dc) : une régression fait échouer le gate
Write-Host "[8/$total] Unit Tests..." -NoNewline
if (-not $pythonCmd) {
  $failures += "python absent - Unit Tests not executed"
  Write-Step $false " (python absent)"
} else {
  $ok = $true
  $testOut = & $pythonCmd -m unittest discover -s 02_Factory/tests 2>&1
  if ($LASTEXITCODE -ne 0) { $failures += "02_Factory/tests failed"; $ok = $false; $testOut | Select-Object -Last 20 | ForEach-Object { Write-Host "    $_" } }
  # Tests historiques à plat dans 02_Factory/ (test_*.py)
  $testOut = & $pythonCmd -m unittest discover -s 02_Factory -p "test_*.py" 2>&1
  if ($LASTEXITCODE -ne 0) { $failures += "02_Factory/test_*.py failed"; $ok = $false; $testOut | Select-Object -Last 20 | ForEach-Object { Write-Host "    $_" } }
  # Pont sovereign-dc : unittest simple, imports relatifs au dossier => on s'y place (start-dir)
  $testOut = & $pythonCmd -m unittest discover -s 01_Forkable/FKB00_Runtime/00_A0_Core/aspace-sovereign-dc -p "test_*.py" 2>&1
  if ($LASTEXITCODE -ne 0) { $failures += "aspace-sovereign-dc tests failed"; $ok = $false; $testOut | Select-Object -Last 20 | ForEach-Object { Write-Host "    $_" } }
  Write-Step $ok
}
if ($failures.Count -gt 0) {
  Write-Host "=== GATE RESULT: FAIL ===" -ForegroundColor Red
  $failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
  exit 1
}
Write-Host "=== GATE RESULT: PASS (Ready for Independent Reviewers) ===" -ForegroundColor Green
exit 0
