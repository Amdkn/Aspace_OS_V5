# `02_Factory` — A'Space OS V5 Software, Security & Edge Deployment Factory (7 Catégories)

Ce répertoire contient l'usine logicielle autonome d'**A'Space OS V5**, organisée en **7 catégories spécialisées** tout en conservant à la racine les 4 points d'entrée constitutionnels (`factory.ps1`, `checks.ps1`, `semantic_gate.py`, `config.json`).

---

## Matrice des 5 Catégories Natives GitHub Actions (`.github/workflows/`)

| Catégorie GitHub Actions | Workflow Actif | Cible dans `02_Factory/` |
|---|---|---|
| **Deployment** | [`.github/workflows/aspace-v5-deploy-edge.yml`](../.github/workflows/aspace-v5-deploy-edge.yml) | [`07_Edge_CoolEmbrl_VPS/`](./07_Edge_CoolEmbrl_VPS) |
| **Continuous Integration** | [`.github/workflows/aspace-factory-ci-matrix.yml`](../.github/workflows/aspace-factory-ci-matrix.yml) | [`01_Kernel_Gates/`](./01_Kernel_Gates) & [`02_Holons_578_QualityControl/`](./02_Holons_578_QualityControl) |
| **Automation** | [`.github/workflows/aspace-egm-jules-dispatcher.yml`](../.github/workflows/aspace-egm-jules-dispatcher.yml) | [`03_Submodules_EGM_Harvester/`](./03_Submodules_EGM_Harvester) |
| **Security** | [`.github/workflows/aspace-security-owasp-codeql.yml`](../.github/workflows/aspace-security-owasp-codeql.yml) | [`04_Security_OWASP_RigInfinity/`](./04_Security_OWASP_RigInfinity) |
| **Pages / Telemetry** | [`.github/workflows/aspace-v5-pages-cockpit.yml`](../.github/workflows/aspace-v5-pages-cockpit.yml) | [`05_3DWorlds_Fractal_Deploy/`](./05_3DWorlds_Fractal_Deploy) |

---

## Architecture par Catégories (`01` à `07`)

### 1. [`01_Kernel_Gates/`](./01_Kernel_Gates) — Hyperviseur de Daemons (`Cordis × Automaton`) & Gates Noyau
* [`daemon_supervisor_cordis.py`](./01_Kernel_Gates/daemon_supervisor_cordis.py) — Hyperviseur unique résolvant le *Daemon Sprawl* : `Cordis` en Daemon Maître (`PID 1`), `Automaton` en Runtime de baux, et tous les sous-daemons (`RigInfinity`, `dsh`, `openclaw`, `agent-zero`) gérés comme Fibers paresseuses avec emprunt exclusif de style Rust (`borrow_fiber_rust_style`) et nettoyage réversible (`release_and_dispose_fiber`).

### 2. [`02_Holons_578_QualityControl/`](./02_Holons_578_QualityControl) — Standard Quality Control des 578 Holons (`OpenRig Demo × Rust`)
* [`openrig_demo_qc_578.py`](./02_Holons_578_QualityControl/openrig_demo_qc_578.py) — Applique la méthodologie Quality Control des agents Demo d'`OpenRig` et le déterminisme algorithmique de style Rust (`RigInfinityQualityContract`, `FencingToken`, `context_pack_sha256`, `leak_guard`) aux 578 Holons d'`Areas OS`.
* [`scaffold-578-holons.py`](./02_Holons_578_QualityControl/scaffold-578-holons.py) — Générateur déterministe des 8 fichiers canoniques et du plan `jules-burst-100-missions.md`.

### 3. [`03_Submodules_EGM_Harvester/`](./03_Submodules_EGM_Harvester) — Mutation `aspace-v5-native` & Synchronisation des Forks `Amdkn/*`
* [`mutate-and-push-forks.py`](./03_Submodules_EGM_Harvester/mutate-and-push-forks.py) — Sort les sous-modules du mode `detached HEAD`, injecte `aspace-plugin.json` sur la branche `aspace-v5-native` et pousse vers `Amdkn/*`.
* [`sync-a0-sovereign-factory.ps1`](./03_Submodules_EGM_Harvester/sync-a0-sovereign-factory.ps1) & [`sync-wargame-forks.ps1`](./03_Submodules_EGM_Harvester/sync-wargame-forks.ps1).

### 4. [`04_Security_OWASP_RigInfinity/`](./04_Security_OWASP_RigInfinity) — Triage Autonome `reviewer-security` & OWASP Top 10
* [`reviewer_security_harness.py`](./04_Security_OWASP_RigInfinity/reviewer_security_harness.py) — Agent autonome déclenché par Dependabot, CodeQL et Secret Scanning (Audit OWASP Top 10 + worktree isolé `sec-<id>` + PR `factory:security`).

### 5. [`05_3DWorlds_Fractal_Deploy/`](./05_3DWorlds_Fractal_Deploy) — Déploiement Spatial 3D & Montage Fractal
* [`deploy-city-orbit-and-fractal.ps1`](./05_3DWorlds_Fractal_Deploy/deploy-city-orbit-and-fractal.ps1), [`mount-fractal.ps1`](./05_3DWorlds_Fractal_Deploy/mount-fractal.ps1) & [`dashboard.html`](./05_3DWorlds_Fractal_Deploy/dashboard.html).

### 6. [`06_Jobs_Tickets/`](./06_Jobs_Tickets) — Historique des Tickets & Mandats d'Exécution
* Contient les traces et artefacts des tickets traités par l'usine (`tkt-*`).

### 7. [`07_Edge_CoolEmbrl_VPS/`](./07_Edge_CoolEmbrl_VPS) — Synchronisation CoolEmbrl (WSL2) & VPS via GitHub Actions
* [`sync_coolembrl_and_vps.py`](./07_Edge_CoolEmbrl_VPS/sync_coolembrl_and_vps.py) — Orchestrateur de synchronisation et d'audit des 5 catégories de workflows GitHub Actions vers CoolEmbrl WSL et le VPS distant.

---

## État réel de `factory.ps1 subagents` (honnêteté)

* `run`, `chain`, `send`, `resume` **n'exécutent rien** : aucun exécuteur n'est branché. `run`/`chain` enregistrent des étapes `queued` dans `factory.sqlite` (`{previous}` reste non résolu) ; `send` stocke seulement le message (`queued: true`, `delivered: false`) ; `resume` liste les étapes en attente sans changer leurs statuts.
* `run -Writer` pose un verrou dans `writer_locks` ; `release -Worktree <chemin> [-Wid <wid>]` le libère, et un verrou plus vieux que `-LockTtlHours` (6 h par défaut) est considéré périmé et remplacé.
* Reçu commun : [`schemas/receipt.schema.json`](./schemas/receipt.schema.json) (JSON Schema 2020-12) + [`receipt.py`](./receipt.py) (`validate(receipt) -> list[str]`, stdlib seule). Règle : `verdict: "verified"` exige au moins un check et tous les `exit_code == 0`.
* Tests : `python -m unittest discover -s 02_Factory/tests` (lancés aussi par l'étape 8 de `checks.ps1`).

## Dispatch réel (`dispatch.py`)

Contrairement à `factory.ps1 subagents` (qui n'enregistre que des étapes `queued`), `dispatch.py` **lance vraiment** des agents CLI, chacun dans son worktree git (`.worktrees/<wid>-<agent>`, branche `dispatch/<wid>-<agent>`), en parallèle, puis juge le résultat par des vérifications indépendantes.

Commandes (Windows, depuis la racine du dépôt) :

```powershell
# Voir ce qui serait lancé, sans rien créer
python 02_Factory/dispatch.py --agent codex --agent gemini --task "..." --verify "python -m unittest discover -s 02_Factory/tests" --dry-run
# Lancer pour de vrai
python 02_Factory/dispatch.py --agent codex --agent gemini --task "..." --verify "python -m unittest discover -s 02_Factory/tests"
# Options : --repo <chemin> --base <ref> --timeout 1800 --keep-worktree (--verify est répétable et obligatoire hors --dry-run)
```

Exécuteurs : section `executors` de `config.json` (`cmd` avec `{prompt}` / `{worktree}`, `cwd`, `timeout_s`, `env`). Défauts, flags vérifiés dans la doc officielle (via Context7, 2026-12-10) :
* `codex exec --sandbox workspace-write --cd {worktree} {prompt}` — source : `openai/codex` (`shared_options.rs`) ; `--full-auto` n'existe plus dans les sources courantes.
* `gemini --approval-mode yolo --skip-trust -p {prompt}` — source : `google-gemini/gemini-cli` (`docs/cli/cli-reference.md`) ; `--yolo` est déprécié.

Sorties par agent dans `02_Factory/jobs/<wid>/<agent>/` : `agent.log`, `diff.patch`, `check-N.log`, `receipt.json` (schéma commun, validé par `receipt.py`) et `result.json` (raison du verdict, PID, code de sortie). Si `factory.sqlite` et la table `durable_steps` existent, l'intention (`queued`), le PID réel (`running`) puis `done`/`failed` y sont consignés ; sinon le journal est ignoré sans erreur.

Pour une mission appelée depuis un ordonnanceur, conserver le même `--wid` et le même dossier de jobs. Si la réservation existe déjà, examiner `python 02_Factory/dispatch.py --inspect-wid <wid>` plutôt que relancer. Cette commande n'exécute rien et indique seulement la présence de fichiers. Pour contrôler leur intégrité, utiliser `verify_dispatch_bundle.py` avec l'empreinte SHA-256 du reçu conservée séparément ; la présence seule ne vaut pas preuve.

**Vérifié par le code** : le processus agent a réellement été lancé (PID, code de sortie, timeout avec arrêt forcé) ; le diff (fichiers nouveaux inclus) est capturé et hashé ; chaque `--verify` s'exécute dans le worktree et son code de sortie est celui du reçu. `verified` = code agent 0 + diff non vide + au moins 1 check + tous les checks à 0 ; sinon `rejected` avec la raison. Binaire absent : aucun lancement, `rejected` « exécuteur introuvable ». Les worktrees des agents rejetés sont retirés (branche et `diff.patch` conservés) ; ceux des agents vérifiés restent pour relecture/fusion par le propriétaire.

**Non vérifié** : la qualité du diff au-delà de vos `--verify` ; le modèle réellement utilisé et le coût (`null` / « inconnu » dans le reçu) ; la sécurité du sandbox de l'agent (c'est celui du CLI). Les flags Codex/Gemini viennent de la doc, non d'un essai sur les vrais binaires. Les commandes `--verify` s'exécutent avec `shell=True` : elles viennent du propriétaire, jamais de l'agent. Rien n'est fusionné automatiquement.
