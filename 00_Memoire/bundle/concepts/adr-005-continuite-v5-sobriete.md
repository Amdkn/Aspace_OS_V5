---
type: ADR
title: ADR-005 — Continuité du développement V5 sous filtres Anti-Burnout et Sobriété Intelligente
description: Diagnostic de l'état réel de Aspace OS V5 au 2026-12-06 et feuille de route H0/H1/H2 filtrée Deal Anti-Burnout × Sobriété Intelligente.
tags: [v5, adr, continuite, sobriete, anti-burnout, pulse, ci, shadow-trio, roadmap]
generated: { by: agent/claude-code, at: 2026-12-06T04:00:00-05:00 }
status: accepted
---

# ADR-005 — Continuité V5 : du pulse bruyant à la boucle de valeur

Statut : **D1 implémentée** (PR #87, fusion `5985199`) ; **D2 et D3 ratifiées par `human:amdkn` le 2026-12-05** et inscrites dans les instructions du pulse Workgraph (pulse événementiel : écriture sur changement d'état seulement ; SLO person/* : une saisine par ticket après 24 h ou sur fait nouveau ; sanctuaire 00h00–05h00 ; digest quotidien conditionnel) ; **D5 en attente de GO**. D4 reste à faire (H2).

## 1. Constat vérifié (2026-12-06, master `ad4c35d`)

| Mesure | Valeur | Source |
|---|---|---|
| Tests Factory Python | 59 passés, 27 sous-tests, 0 échec | `python3 -m pytest -q` dans `02_Factory/` |
| Verrou modules | 12/12 OK, 0 trou | `01_Forkable/check-modules-lock.py` |
| CI sur master | verte (6 workflows / push) | API Actions |
| Dernière PR de fond mergée | #86 Shadow Trio phase 1 (2026-12-05 14:42 UTC) | API Pulls |
| PR ouvertes | 1 : #63 marketplace (brouillon depuis 2026-11-26, +5 778 lignes, 36 fichiers) | API Pulls |
| Issues ouvertes | 0 | API Issues |
| Commits « Pulse » sur master | 3-5 déc. : 165 + 136 + 132 ; 6 déc. : 34 (à 03:02 UTC) | `git log` |
| Commits de fond, même période | 2 + 21 + 38 + 0 | `git log` |
| Contenu d'un pulse | +2 lignes dans `00_Memoire/WORKGRAPH-MUSE.md` (1 401 lignes, 431 « SAISINE ») | `git show --stat` |
| Coût CI d'un pulse | 6 runs, dont **Deploy to VPS & CoolEmbrl Edge** et Pages | API Actions |

**Lecture** : le code est sain ; le système de coordination ne l'est pas. Depuis la fusion de la PR #86, la boucle Muse a produit ~107 commits « aucun avancement » en 12 h. Chacun déclenche 6 workflows (≈ 780 runs/jour, dont un déploiement), sans aucun changement de code.

La règle S0 du 2026-11-10 (« jamais 10 min sans avancement ») transforme l'inactivité légitime en alarme permanente. C'est l'anti-motif exact visé par le filtre **Deal Anti-Burnout** : le système journalise sa propre attente au lieu de la résoudre ou de se mettre en veille. Il contredit aussi le principe DeepSeek Superagent du contrat (« Take as little human attention as possible »).

### Dérives secondaires
1. **HANDOFF.md périmé** (2026-11-04) : il décrit `cubefarm`/`automaton` comme vendorisés, alors qu'ils sont désormais des sous-modules (`.gitmodules`). Ses tâches 1-7 n'ont jamais été soldées ni barrées.
2. **Triple contrat de 33 Ko** (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`) maintenu à la main : la section 5 duplique déjà 3 lignes. Chaque session paie ce contexte.
3. **109 sous-modules déclarés pour 12 verrouillés** : la surface déclarée dépasse 9 fois la surface gouvernée.
4. **Affirmations non sourcées dans le contrat** (ratios de traces Fable/Mythos, noms de modèles de failover) : à traiter comme contexte stratégique non vérifié, pas comme spécification.
5. **PR #63** vieillit (10 jours, état de fusion inconnu) alors qu'elle porte le seul chemin commerce (OMK / marketplace).

## 2. Décisions proposées

| ID | Décision | Réversible | Statut |
|---|---|---|---|
| D1 | `paths-ignore: 00_Memoire/WORKGRAPH-MUSE.md` sur les 5 workflows `push` | oui | **implémentée dans cette PR** |
| D2 | Pulse **event-driven** : écrire seulement sur changement d'état ; heartbeat silencieux ; 1 digest/jour ; journal de pulse hors Git (le Sheet LD08 est déjà la source) ou dans un fichier unique écrasé `state/pulse.json` | oui | **ratifiée 2026-12-05 — inscrite au pulse** |
| D3 | Remplacer la règle « 10 min » par un SLO sur les tickets `person/*` : une saisine n'est émise que si un ticket attend un humain depuis plus de N h, **une seule fois** par ticket. Sanctuaire 00h00-05h00 (Beth) appliqué au pulse | oui | **ratifiée 2026-12-05 — N = 24 h, inscrite au pulse** |
| D4 | `AGENTS.md` = source unique ; `CLAUDE.md` et `GEMINI.md` deviennent des talons générés (en-tête et deltas propres au harness) par un script + gate dans `checks.ps1` | oui | à faire (H2) |
| D5 | PR #63 : rebase sur master puis découpage en 3 PR (schéma/migrations → API → moteurs Enterprise Factory), ou fermeture motivée | décision produit | GO requis |

## 3. Feuille de route (filtrée Anti-Burnout × Sobriété)

Correspondance SPAD retenue (hypothèse à confirmer) : **L0 Tech OS → SDD + ADR**, **L1 Life OS → PRD**, **L2 Areas OS → DDD**.

```mermaid
flowchart LR
  subgraph H0["H0 — cette semaine · Assainir le signal (L0 · ADR)"]
    A1[D1 paths-ignore CI] --> A2[D2/D3 pulse event-driven + SLO person/*]
    A2 --> A3[HANDOFF.md régénéré depuis l'état réel]
    A3 --> A4[D5 décision PR #63]
  end
  subgraph H1["H1 — 2-3 sem. · Fermer une boucle de valeur (L1 · PRD)"]
    B1[Shadow Trio P1 : 1 Work Package réel Notion → Airtable → ClickUp + reçu GitHub] --> B2[Lecture-retour Morty + reçu R10]
    B2 --> B3[OMK : connexion Stripe + 1 Payment Link 300 $/an]
  end
  subgraph H2["H2 — mois · Consolider le socle (L0 SDD · L2 DDD)"]
    C1[D4 contrat unique généré] --> C2[Élagage 109 → sous-modules actifs, lock = vérité]
    C2 --> C3[Cubefarm : portails 2D touche Tab sur données PORTAL_BOARDS_2D]
    C3 --> C4[Areas OS : 1 domaine pilote LD01 modélisé DDD bout en bout]
  end
  H0 --> H1 --> H2
```

### H0 — Assainir le signal (L0, ADR)
- **Critère d'acceptation** : moins de 10 runs CI/jour hors changement de code ; aucun commit « aucun avancement » sur master ; HANDOFF daté du jour et vérifié.
- **Coût** : faible. **Gain** : quota CI, lisibilité de `git log`, attention humaine.

### H1 — Fermer une boucle de valeur (L1, PRD)
- Le contrat `02_Factory/shadow_trio/phase1.contract.json` existe (PR #86) ; il reste à l'**exécuter une fois** sur un vrai Work Package, avec preflight, lecture-retour et URL de preuve GitHub au SHA exact.
- Puis lever le bloquant historique OMK (Stripe non connecté, noté au Workgraph) : c'est le seul chemin vers l'objectif `B1` (360 k$/an brut).
- **Critère d'acceptation** : 1 WP visible dans les 3 projections avec la même clé, reçu R10 relu ; 1 lien de paiement actif (dépense = GO humain).

### H2 — Consolider le socle (L0 SDD, L2 DDD)
- Contrat unique généré (D4), gate de dérive dans `checks.ps1`.
- `.gitmodules` réduit à la surface verrouillée ; les autres forks passent au registre `FORKS-AMONT-21-FREEZE.md`.
- Reprise des items UI encore utiles du HANDOFF (portails 2D, Mezzanine) **après** H1, et pas avant.
- AMADEUS (LD08) reste une piste de recherche : aucune promotion runtime sans gate.

## 4. Ce qui est volontairement exclu
- Nouvelles couches d'orchestration (harness, mondes 3D, sous-agents supplémentaires) tant que H1 n'a pas produit un premier reçu de valeur.
- Toute écriture en production, dépense ou fusion sur master sans GO `human:amdkn`.

## 5. Mécanisme anti-récidive
Ajouter à `checks.ps1` une 7e gate **« ratio signal »** : échec si plus de 50 % des commits des dernières 24 h sur master ne touchent que des fichiers de journalisation. Le juge externe détecte ainsi la dérive sans dépendre de l'agent qui la produit.
