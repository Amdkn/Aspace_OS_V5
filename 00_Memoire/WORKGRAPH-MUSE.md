# Workgraph V5 — instantané d'état courant

> Pulse événementiel (D2/D3 ADR-005, ratifiées 2026-12-05) : ce fichier est un instantané d'état courant, réécrit à chaque changement d'état. L'historique des passages vit dans le Sheet Workgraph et dans l'historique Git de ce fichier.
> Instantané du 2026-12-06 11:55 EST (contrôle 11:56:15 EST, garde finale 12:03:04 EST : PR #94 ouverte à 11:56:40 puis fusionnée à 12:00:00 EST — AMADEUS WP-A Factory World, l'historique réel de V5 en décisions typées — consignée et annoncée au chat).

## Dernier changement d'état

- **2026-12-06 12:00:00 EST — PR #94 fusionnée** : « AMADEUS WP-A — Factory World: real V5 history as typed decisions », fusionnée à 12:00:00 EST — merge `b3c986cc1ebb023a70acda2309d5023dbdb20a70` (2 parents `5b772b6` + `4fb0643`, vrai merge vérifié à l'API, DVG-01), branche `claude/amadeus-wp-a-factory-world`, tête `4fb0643fcef72be257281aa9eab5ccc0f830eda7`, 12 fichiers +13051/−0 (`04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp_a_factory_world/` : `build_dataset.py`, `snapshot.py`, `baselines.py`, `test_factory_world.py`, données `raw_snapshot.json`, `baseline_results.json`, `pulse_next.jsonl`, `pr_merge_latency.jsonl`, `pr_outcome_24h.jsonl`, `manifest.json`, `README.md` ; `00_Memoire/bundle/log.md` +1). CI de la tête `4fb0643` : 8/8 check-runs completed/success ; CI du merge `b3c986c` : 10/10 completed/success re-vérifiés à l'API à la garde finale, aucune failure. WP-A Factory World atterri sur master : l'historique réel de V5 (PR, pulses, résultats) devient un jeu de données de décisions typées avec baselines et tests. Annoncée au chat (fusion, avancement §5).
- **2026-12-06 11:56:40 EST — PR #94 ouverte** : « AMADEUS WP-A — Factory World: real V5 history as typed decisions », brouillon à l'ouverture, branche `claude/amadeus-wp-a-factory-world`, tête `4fb0643` (commit unique 11:56:20 EST « feat(amadeus): WP-A Factory World, real V5 history as typed decisions », parent `5b772b6`, ahead 1 / behind 0 avant fusion), 12 fichiers +13051/−0, mergeable true/clean, CI de la tête 8/8 completed/success, 0 commentaire, 0 revue. Ouverte pendant ce passage (branche poussée 11:56:20 EST, PR 11:56:40 EST, relevée par énumération GraphQL des refs : 132 branches, 131 au passage 11:50) puis fusionnée à 12:00:00 EST au même passage ; consignée et annoncée au chat (fusion).
- **2026-12-06 11:41:00 EST — PR #93 fusionnée** : « AMADEUS WP-D — consolidate Nano research branches », fusionnée à 11:41:00 EST — merge `91601d141afb73d78b3cf8cf06a7a0cd5e6c0f01` (2 parents `e872239` + `6324535`, vrai merge vérifié à l'API, DVG-01), branche `claude/amadeus-nano-consolidation`, tête finale `63245350f8dd0d30720b821a300686a4e7cb4f78` (merge de master 11:40:03 EST, conflit `00_Memoire/bundle/log.md` résolu), 32 fichiers `wp01_toy_world/` + `workgraph.json` (AMD-WP01 DONE, owner A0) + `00_Memoire/bundle/log.md`. CI de la tête `6324535` : 8/8 check-runs completed/success ; CI du merge `91601d1` : 10/10 completed/success re-vérifiés à l'API au contrôle, aucune failure. Consolidation Nano WP-D atterrie sur master ; lot WP01 G1 restant toujours en attente du choix AMADEUS. Annoncée au chat (fusion, avancement §5).
- **2026-12-06 11:39:41 EST — PR #92 fusionnée** : « Stratégie V5 — Le Juge Souverain (Amadeus System 1 × 3 OS) », fusionnée à 11:39:41 EST — merge `e872239a9c64b7379eee5e6e2774cada53afcc1a` (2 parents `6653ff8` + `68130a6`, vrai merge vérifié à l'API, DVG-01), branche `claude/v5-strategie-system-one`, 3 fichiers `00_Memoire/bundle/` (`concepts/strategie-v5-juge-souverain.md`, `index.md`, `log.md`). CI du merge `e872239` : 10/10 check-runs completed/success, aucune failure. Le ticket person « ratification stratégie PR #92 » (verdict ESCALATE needs-human) est résolu par la fusion et retiré du registre des attentes à ce passage. Annoncée au chat (fusion, avancement §5).
- **2026-12-06 11:30:30 EST — PR #93 ouverte** : « AMADEUS WP-D — consolidate Nano research branches », brouillon, branche `claude/amadeus-nano-consolidation`, tête `c5b52cbf83b5467a8410e2a69b182db04cad6562` (commit unique 11:30:15 EST « feat(amadeus): consolidate Nano research branches (WP-D) », parent `9d39e50`, ahead 1 / behind 0 avant cet instantané, 1 après), 32 fichiers +3133/−3 (`wp01_toy_world/` complet — `toy_world.py` +403, `nano_4x128_cpu.py` +232, données et reçus Nano, `verify_nano_safetensors.py` +62, `verify_nano_shadow.py` +92 — ; `workgraph.json` AMD-WP01 OPEN→DONE, owner A0, 3 preuves ; `00_Memoire/bundle/log.md` +1), mergeable true/unstable (CodeQL encore queued), CI de la tête re-vérifiée à l'API : 7/8 completed/success, CodeQL queued, 0 failure, 0 commentaire, 0 revue. Consolidation à l'arbre des 3 branches `research/amadeus-nano-*` (`safetensors-offline` `71f304e` ancêtre commun ; `shadow` `71b048c` ; `windows-replay` `c0e3362`) ; vérifications déclarées par l'auteur : unittest 11/11, manifest régénéré à l'identique, verify rc 0 conformes aux reçus ; reçus Windows non ré-exécutés (hôte Windows requis) ; `fix/wp01-dataset-canonical-newlines` `20c7dfe` laissé hors périmètre. Ouverte pendant ce passage (pushed_at 11:30:17 EST, PullRequestEvent opened 11:30:30 EST) et consignée à ce passage, annoncée au chat (nouvelle PR, avancement §5). Prochaine étape : jugement du 13e. Tête programme inchangée : dernier atterrissage PR #91.
- **2026-12-06 10:54:09 EST — événement de branche `fix/v5-lifeos-gws-report-only`** : nouveau commit `52ab61a35d4b7f49c2fa03f7c580aec8d19e763f` le 2026-12-06 à 10:54:09 EST (2026-12-06T15:54:09Z, auteur Amdkn7, parent `3132f74`) « fix(v5): make scheduled Life OS readiness reports side-effect free », 2 fichiers +33/−26 (`.github/workflows/aspace-n8n-gws-orchestrator.yml` +25/−22, `02_Factory/gws_lifeos_n8n_dispatcher.py` +8/−4), ahead 1 / behind 1 avant cet instantané (2 après), aucune PR, 0 check-run. Non consigné par les passages 10:55–11:15 (le fil d'événements du dépôt ne l'a pas fait remonter) ; relevé à ce passage par énumération GraphQL des refs comparée à l'état et consigné sans message chat ; entrera dans le digest du 2026-12-07. Prochaine étape : ouvrir et juger la PR.
- **2026-12-06 10:56:46 EST — PR #92 ouverte** : « Stratégie V5 — Le Juge Souverain (Amadeus System 1 × 3 OS) », brouillon, branche `claude/v5-strategie-system-one`, tête `68130a6c55acfa06d88c980662bc4a2c04d8664f` (commit unique 10:56:36 EST « docs(v5): propose the Sovereign Judge strategy and Amadeus continuity », ahead 1 / behind 0 avant cet instantané, 1 après), 3 fichiers +93/−0 (`00_Memoire/bundle/concepts/strategie-v5-juge-souverain.md` +91, `index.md` +1, `log.md` +1), mergeable true/clean, CI de la tête : 8/8 conclusions success (Verify Category 04_Security_OWASP_RigInfinity encore in_progress), 0 failure (re-vérifiée à l'API au contrôle). Ticket `ticket-v5-strategie-juge-souverain-20261206`, demande directe de `human:amdkn`, verdict Approver **ESCALATE (factory:needs-human)** — stratégie à ratifier. Ouverte pendant ce passage (pushed_at 10:54:11 EST, PullRequestEvent opened 10:56:46 EST) et consignée à ce passage, annoncée au chat (nouvelle PR, avancement §5). Tête programme inchangée : dernier atterrissage PR #91.
- **2026-12-06 09:23:13 EST — événement de branche `research/wp01-g1-sparse-history-rearm`** : nouveau commit `3acacc4a6ba2b2f7ac1d4ea660856b9bf10051bf` le 2026-12-06 à 09:23:13 EST (2026-12-06T14:23:13Z, auteur Amdkn7, parent `56d9f0e`) « research(wp01): bound false rearm under correlated probes », 1 fichier ajouté `04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp01_toy_world/wp01_probe_serial_dependence.md` +26/−0, ahead 30 / behind 554 avant l'instantané 09:30 (555 après), aucune PR, 0 check-run. Consigné au passage 09:30, sans message chat ; entrera dans le digest du 2026-12-07. La branche prolonge la lignée WP01 G1 (lot WP01 en attente du choix AMADEUS).
- **2026-12-06 04:33:34 EST — PR #91 fusionnée** : « fix(v5): CrossOS — réconcilier l'effet durable avant admission, reçu concurrent relu », créée à 04:32:30 EST par Amdkn, fusionnée à 04:33:34 EST — merge `01207a99ee3a36f4411ff3438f7d01eb54d8f999` (2 parents `9447b44` + `7dee2ce`, vrai merge vérifié à l'API, DVG-01), branche `fix/v5-crossos-reconcile-before-dependency`, 3 fichiers `02_Factory/06_Jobs_Tickets/tkt-v5-crossos-canary-01/` +182/−3, 0 commentaire, 0 revue. CI de la tête PR `7dee2ce` : 8/8 check-runs completed/success ; CI du merge `01207a9` : 9/9 completed/success re-vérifiés à l'API, aucune failure. Consigné en sanctuaire ; porté au digest du 2026-12-06 à 08:00 EST.
- **2026-12-06 04:22:36 EST — événement de branche `fix/v5-crossos-reconcile-before-dependency`** : commit `b6039aaa2b92133512493d9b49bb705bb0ed7ba4` à 04:22:36 EST (auteur Amdkn7, parent `ed93205`) « fix(v5): verify concurrent CrossOS acknowledgement before reporting success », 1 fichier +38/−1, aucune PR au passage 04:25, 0 check-run ; fusionnée ensuite via PR #91.
- **2026-12-06 03:52:53 EST — événement de branche `evidence/v5-dn055-recon-hm5`** : commit `002aa54d99ffd2ddbbae95785bf302be0e8f4604` à 03:52:53 EST (auteur Amdkn7, parent `0f8bdbb`) « evidence(v5): reconcile D-N055 historical proof with current daemon pin », 1 fichier `evidence/D-N055/RECONCILIATION-V5-DN055-RECON-01.md` +15/−0, aucune PR, 0 check-run. Relevé V5-DN055-RECON-01 : verdict **BLOCKED_RUNTIME / revue indépendante requise**.
- **2026-12-06 01:28:56 EST — PR #90 fusionnée** : merge `cf3f806cd11c963b8055997acc804a86a0e46a14` (2 parents `1aa5aa0` + `53d18c9`, DVG-01), branche `fix/v5-r4-run-window-and-receipt`, 1 fichier `.github/workflows/aspace-r4-night-race.yml` +161/−33. CI du merge : 9/9 completed/success.
- **2026-12-06 00:21:41 EST — PR #89 fusionnée** : merge `abbad35c0812b2b7407349ad3aab18a533a4aec8` (2 parents `3cd0364` + `f157953`, DVG-01), branche `docs/v5-handoff-h0`, 1 fichier `HANDOFF.md` +25/−9. Le HANDOFF fusionné confirme D5 soumis au GO de `human:amdkn` derrière les portes Day 2/3.
- **Dernier avancement programme (atterrissage) : PR #94 fusionnée le 2026-12-06 à 12:00:00 EST** (merge `b3c986c`). Avancements précédents : PR #93 à 11:41:00 EST (merge `91601d1`) ; PR #92 à 11:39:41 EST (merge `e872239`) ; PR #91 à 04:33:34 EST (merge `01207a9`) ; PR #90 à 01:28:56 EST (merge `cf3f806`) ; PR #89 à 00:21:41 EST (merge `abbad35`) ; PR #88 le 2026-12-05 à 22:22:53 EST (merge `998d33a`, CI 10/10 success). PR #94 ouverte et fusionnée à ce passage ; restent ouvertes #63 et #55.

## Programme

- Tête programme : `b3c986c` (merge PR #94) — CI re-vérifiée à l'API à 12:03:04 EST : 10/10 check-runs completed/success, aucune failure.
- Tête master avant cet instantané : `b3c986c` (2026-12-06T16:59:58Z, merge PR #94, parents `5b772b6` + `4fb0643` — tête porteuse de code, CI 10/10 success). La santé CI se juge sur cette tête.
- Registre Nardole : 947 lignes, mtime 2026-11-13T13:32:48Z (journal 947, CORRECTION H-M5), inchangé. Pistes registre : F8 CLOSE (journal 920) ; D-N053 F1 CLOSE (928), F2 CLOSE (930) ; D-N055 COMPLET (946/947) ; D-N054 SC-2 mergé (825/826, correction 827).
- Business-Marketplace : main `1b48e37` inchangée (re-vérifiée à l'API au contrôle), 0 PR ouverte.
- Vérificateur L00 : vivant — battement 11:57 EST, fichier touché à 11:58:16 EST (seuil dead-man 2 h non franchi) ; aucune exposition de sécurité ; 0 approbation en attente (re-vérifié au contrôle).
- Digest quotidien : émis le 2026-12-06 au passage de 08:00 EST (15 fusions #77–#91 en 24 h) ; prochain digest au premier passage dès 08:00 EST le 2026-12-07 (fusions PR #92, #93 et #94 et événements de branche `3acacc4` et `52ab61a` y entreront).

## PR ouvertes V5 (2)

| PR | État | Tête | Dernière mise à jour | En attente de |
|---|---|---|---|---|
| #63 feat(marketplace): tenant installation and Enterprise Factory engines | brouillon, mergeable true/clean, CI 8/8 success | `c464253` | 2026-12-04T16:28:41Z | portes Day 2/3 + réconciliation double migration (geste Supabase `supabase migration list` sur `swegnrvaxxgfrnshdpxx`) ; D5 derrière le GO du Capitaine ; silence 48 h 34 au contrôle (repère 48 h franchi le 2026-12-06 à 11:28:41 EST, déjà posé au digest de 08:00) |
| #55 feat(research): implement deterministic JEPA Toy World V1 | brouillon, mergeable true/clean, CI 9/9 success | `d8963e5` | 2026-11-21T03:46:58Z | mot du Capitaine (depuis le 2026-11-21) |

## Branches pistes

- `claude/amadeus-wp-a-factory-world` : `4fb0643` (2026-12-06 11:56:20 EST), fusionnée via PR #94 le 2026-12-06 à 12:00:00 EST (branche encore présente, ahead 0 / behind 1 avant cet instantané, 2 après).
- `claude/amadeus-nano-consolidation` : `6324535` (2026-12-06 11:40:03 EST), fusionnée via PR #93 le 2026-12-06 à 11:41:00 EST (branche encore présente, ahead 0 / behind 4 avant cet instantané, 5 après).
- `claude/v5-strategie-system-one` : `68130a6` (2026-12-06 10:56:36 EST), fusionnée via PR #92 le 2026-12-06 à 11:39:41 EST (branche encore présente, ahead 0 / behind 10 avant cet instantané, 11 après).
- `fix/v5-lifeos-gws-report-only` : `52ab61a` (2026-12-06 10:54:09 EST), ahead 1 / behind 11 avant cet instantané (12 après), aucune PR, 0 check-run — ouvrir et juger la PR.
- `research/wp01-g1-sparse-history-rearm` : `3acacc4` (2026-12-06 09:23:13 EST), ahead 30 / behind 565 avant cet instantané (566 après), aucune PR, 0 check-run — lignée WP01 G1, lot en attente du choix AMADEUS.
- `fix/v5-crossos-reconcile-before-dependency` : `7dee2ce`, fusionnée via PR #91 le 2026-12-06 à 04:33:34 EST (branche encore présente, ahead 0 / behind 14 avant cet instantané, 15 après).
- `evidence/v5-dn055-recon-hm5` : `002aa54` (2026-12-06 03:52:53 EST), ahead 1 / behind 20 avant cet instantané (21 après), aucune PR, 0 check-run — ouvrir et juger la PR (relevé BLOCKED_RUNTIME, revue indépendante requise).
- `docs/v5-handoff-h0` : `f157953`, fusionnée via PR #89 le 2026-12-06 à 00:21:41 EST (branche encore présente, ahead 0 / behind 32 avant cet instantané, 33 après).
- `fix/v5-r4-run-window-and-receipt` : `53d18c9`, fusionnée via PR #90 le 2026-12-06 à 01:28:56 EST (branche encore présente, ahead 0 / behind 22 avant cet instantané, 23 après).
- `research/amadeus-mission-foundation` : `6925d91`, ahead 2 / behind 565 avant cet instantané (566 après), toujours non promue — promotion par lots en attente du choix AMADEUS ; repère 72 h le 2026-12-06 à 17:49:39 EST.
- `fix/v5-edge-skip-muse-journal-only` : `f3ff945`, ahead 2 / behind 105 avant cet instantané (106 après), aucune PR — ouvrir et juger la PR.
- `fix/v5-git-pulse-local-evidence` : `03b36c1` (2026-12-05 14:24:22 EST), ahead 2 / behind 124 avant cet instantané (125 après), aucune PR, 0 check-run — ouvrir et juger la PR.
- `fix/v5-muse-journal-append-preflight` : `45b6f50` (2026-12-05 21:23 EST), ahead 1 / behind 58 avant cet instantané (59 après), aucune PR.
- `research/wp01-g1-causal-history-control` : `8769dae` (2026-12-05 08:24:51 EST), ahead 26 / behind 565 avant cet instantané (566 après), aucune PR, 0 check-run.
- `research/wp01-g1-learned-cue-baseline` : `0ba8f41` (2026-12-05 12:24:02 EST), ahead 27 / behind 565 avant cet instantané (566 après), aucune PR, 0 check-run.
- `research/wp01-g1-conflict-drift-brake` : `15af8e3` (2026-12-05 13:23:25 EST), ahead 28 / behind 565 avant cet instantané (566 après), aucune PR, 0 check-run.
- `feat/v5-b1-declared-arbitration-reach` : `4345946` (2026-12-05 17:53 EST), ahead 1 / behind 93 avant cet instantané (94 après), aucune PR.
- `fusion/cycle-7` : `b944954`, ahead 20 / behind 772 avant cet instantané (773 après), inchangée.

## Pistes du Sheet Workgraph

| Qui | Quoi | État |
|---|---|---|
| Ryan (S3) | F8 pas 2 — pi (la durabilité) + D-N052 + F8 pas 3 + D-N053 | En cours |
| Clara (S2) | F8 — fusion Runtime triptyque natif | En cours |
| Nardole (S3) | T2 — transmission + typage D-N052 + D-N053 | En cours |
| 13e (S2) | Jugement PR #16 + verdict H-C2 | Jugement PR #35 (D-N051 pas 2 pi) |
| A0 | Pulse + vérification | En cours |
| V5 — F8 pas 1 | MERGÉ | Terminé |
| Rick (S1) | D-N052 — développement modules récursivité | En cours |
| Rick (S1) | Runtime — adaptation de TOUS les modules | En cours |
| Coordinateur | Piste F — Audit GPT V5 → Cordis (P0→P7) | En cours |

## Attentes person/* (SLO D3 : une saisine par ticket, après 24 h ou sur fait nouveau)

7 tickets. Fait nouveau consigné sur le choix AMADEUS : WP-A Factory World atterri sur master (PR #94 fusionnée le 2026-12-06 à 12:00:00 EST), après la consolidation Nano WP-D (PR #93, AMD-WP01 DONE) ; les autres lots restent en attente du choix, saisine déjà émise et couverte par l'annonce de ce passage. Aucune résolution, aucune saisine nouvelle au contrôle (AMADEUS 20 h 23 < 24 h ; export ChatGPT 17 h 34, filet jusqu'au soir du 2026-12-08 déjà au digest ; capitalisation Liberty Ride 15 h 56 < 24 h ; PR #55 JEPA depuis le 2026-11-21 sans fait nouveau ; Supabase PR #63 silence 48 h 34, repère 48 h déjà posé au digest ; premier monde Genie depuis le 2026-12-05 ; qui appelle lundi 37 h 25, appels demain).

| Ticket | Depuis | Fait nouveau / échéance |
|---|---|---|
| Choix AMADEUS WP02/WP00 | 2026-12-05 15:40 EST | PR #94 fusionnée 2026-12-06 12:00 EST : WP-A Factory World atterri (après WP-D PR #93, AMD-WP01 DONE) ; autres lots toujours en attente du choix |
| Voie export ChatGPT Privacy Center | 2026-12-05 18:29 EST | lien classique expiré 2026-12-05 20:37 EST ; filet Privacy Center valable jusqu'au soir du 2026-12-08 |
| Capitalisation financement Liberty Ride | 2026-12-05 20:07 EST | — |
| Mot sur PR #55 JEPA | 2026-11-21 | — |
| Geste Supabase PR #63 | 2026-12-04 | PR #89 fusionnée : HANDOFF confirme D5 soumis au GO de human:amdkn (clarification, attente inchangée) ; silence PR #63 48 h 34, repère franchi et déjà posé au digest |
| Premier monde Genie | 2026-12-05 | — |
| Qui appelle lundi 2026-12-07 | 2026-12-04 22:38 EST | appels hôtels Dream Ten lundi après-midi |

## Prochaine étape

Choix AMADEUS du Capitaine sur l'audit des branches (lots WP01 G1 consignés, lignée prolongée par `3acacc4` ; consolidation Nano WP-D atterrie via PR #93 ; WP-A Factory World atterri via PR #94), puis promotion des lots restants par le « 1 » ; ouvrir et juger les PR de `evidence/v5-dn055-recon-hm5` (relevé BLOCKED_RUNTIME), `fix/v5-lifeos-gws-report-only`, `fix/v5-edge-skip-muse-journal-only` et `fix/v5-git-pulse-local-evidence` ; PR #63 (portes Day 2/3, réconciliation double migration ; silence 48 h 34, repère franchi et déjà posé au digest) ; mot du Capitaine sur PR #55 ; repère research 72 h 17:49:39 EST ce jour ; appels hôtels lundi 2026-12-07 ; digest quotidien au premier passage dès 08:00 EST le 2026-12-07.

## Compteurs

- Échecs consécutifs Sheet : 0. Échecs consécutifs miroir : 0.
- Dernier digest : 2026-12-06 (passage de 08:00 EST).
- Min sans avancement programme au contrôle : 3 (depuis 12:00:00 EST le 2026-12-06, dernier atterrissage PR #94 ; PR #93 fusionnée à 11:41:00 EST au passage précédent).
