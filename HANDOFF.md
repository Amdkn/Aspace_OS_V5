# HANDOFF — Continuité A’Space OS V5 (2026-12-06 UTC)

État contrôlé sur `master` à [`28d948e`](https://github.com/Amdkn/Aspace_OS_V5/commit/28d948eca82cfb63824f40b4c541176e7b9828b7). Ce point de reprise ne remplace ni les mandats, ni les critères de clôture.

Commencer par [AGENTS.md](AGENTS.md), l’[index OKF](00_Memoire/bundle/index.md), l’[ADR-005](00_Memoire/bundle/concepts/adr-005-continuite-v5-sobriete.md) et le [Workgraph](00_Memoire/WORKGRAPH-MUSE.md). Vérifier les références actuelles et les propriétaires avant toute reprise.

## Reprise H0 — vérifiée le 12 décembre 2026 (UTC)

Base relue : [`bfc82ce`](https://github.com/Amdkn/Aspace_OS_V5/commit/bfc82ce007c103874d2733b42c13cf77950a4efb). La tête programme reste [`cacf6e8`](https://github.com/Amdkn/Aspace_OS_V5/commit/cacf6e8af15fd4ce363fd1064e4c32ae8ef5c772) (PR #115). Le commit suivant ne modifie que le miroir Workgraph.

- **Mesure H0.** Sur la journée complète du 11 décembre en heure de New York, GitHub liste **8 exécutions** rattachées à des commits qui ne modifient que `00_Memoire/WORKGRAPH-MUSE.md` (diff au premier parent). Le découpage UTC du même 11 décembre en donne **15** : ces fenêtres ne sont pas interchangeables. Ce relevé isole le coût des écritures Pulse ; il ne couvre pas tous les déclenchements possibles hors code et ne clôture pas H0.
- Les exécutions de ces écritures sont classées `dynamic` / « Push on master », et non Edge ou Pages (exemples : [dernier run local du 11](https://github.com/Amdkn/Aspace_OS_V5/actions/runs/48916624740), [run précédent](https://github.com/Amdkn/Aspace_OS_V5/actions/runs/48902338916)). Ne pas attribuer ce bruit à une régression des filtres de chemins.
- Le prochain contrôle doit distinguer runs planifiés, contrôles dynamiques et CI réellement déclenchée par les changements. Vérifier aussi l’absence d’écritures sans changement d’état, séparément du plafond. Conserver le registre d’événements et ne pas affaiblir les contrôles obligatoires.

## État vérifié (6 décembre, historique)

- **H0 / Signal CI :** [#87](https://github.com/Amdkn/Aspace_OS_V5/pull/87) est fusionnée. La modification du journal seule à [`e12e901`](https://github.com/Amdkn/Aspace_OS_V5/commit/e12e90112b137a30663c95e5d2000730c2d2f2d2) a déclenché [un seul workflow](https://github.com/Amdkn/Aspace_OS_V5/actions/runs/47602649535), sans Edge ni Pages. Un événement n’établit pas le seuil journalier H0.
- **Continuité :** [#88](https://github.com/Amdkn/Aspace_OS_V5/pull/88) a inscrit la ratification D2/D3 de l’ADR. Les [dix checks](https://github.com/Amdkn/Aspace_OS_V5/commit/998d33acffdebed3c762afe007a192c0c43fa390/checks) observés sur cette fusion ont réussi. Le comportement de Muse sur la durée reste à vérifier séparément.
- **H1 / Shadow Trio :** [#86](https://github.com/Amdkn/Aspace_OS_V5/pull/86) est fusionnée. Le pilote `V5-SHADOW-TRIO-P1` a vérifié la lecture sans écriture ; il ne prouve pas l’exécution d’un Work Package réel et son reçu R10.
- **PR ouvertes :** [#55 — JEPA Toy World](https://github.com/Amdkn/Aspace_OS_V5/pull/55) et [#63 — intégration Marketplace dans V5](https://github.com/Amdkn/Aspace_OS_V5/pull/63). Pour #63, D5 reste soumis au GO de `human:amdkn` (le Capitaine), derrière les portes Day 2/3. Ne pas le confondre avec le dépôt produit [Business-Marketplace](https://github.com/Amdkn/Business-Marketplace).
- **Sous-modules :** [`.gitmodules`](.gitmodules) déclare 109 entrées ; [`MODULES-LOCK.json`](01_Forkable/MODULES-LOCK.json) porte 12 entrées. Sur ce SHA, `cubefarm` et `codex-chatgpt-web` sont des gitlinks, pas des copies vendorisées. L’entrée logique `automaton` du verrou ne matérialise pas le chemin du module : le chemin actuel **et** l’ancien renvoient 404 pour ce SHA. Ne pas lancer les anciennes commandes comme si le dossier était présent.
- **Topologie :** la [carte Areas OS](00_Memoire/bundle/areas_os/README.md) décrit 522 holons dont 448 spécialistes ; 578 pour les trois OS. Ce décompte ne prouve pas la présence d’équipes opérationnelles. Côté Business OS, B1 est la vue CEO qui arbitre les huit domaines en parallèle ; B2 traduit les décisions en travail, B3 exécute et les preuves remontent vers B1.

## Reprendre sans doublon

1. **H0 :** vérifier le signal en conditions réelles (moins de dix runs CI/jour hors changement de code, aucun commit « aucun avancement »). Comparer les effets à la ratification, sans modifier les cadences en vigueur.
2. **H1 :** reprendre un Work Package V5 réel déjà mandaté ; contrôler sa même clé dans Notion, Airtable et ClickUp, sa lecture-retour et le reçu R10 au SHA exact. Le pilote lecture seule ne clôture pas ce lot.
3. **H2 :** retrouver le statut de D4 et le périmètre des modules verrouillés avant de modifier contrats ou sous-modules. Pour AMADEUS LD08, distinguer preuve de recherche et promotion dans le runtime.
4. Si une porte A0 bloque, poursuivre les lots indépendants. Pas de fusion sur master, de changement en production ni de dépense sans l’autorisation applicable.

## Historique conservé

Reprise du handoff du 4 novembre. Ces éléments ne sont pas des preuves actuelles ni des consignes à relancer. Vérifier leur état au SHA concerné avant de reprendre. [Note Sakana Fugu](00_Memoire/bundle/concepts/sakana-fugu-inference.md) et [journal append-only](00_Memoire/bundle/log.md).

### Résultats historiques du 4 novembre (non rejoués)
- `pwsh -NoProfile -File 02_Factory/checks.ps1` → 6/6 PASS.
- Étage 3 de Cube Farm = `Areas OS` (522 Holons), total 3 OS = 578. Modules `holon-topology.ts` et `aspaceHolons.ts` importables sous Node 24 (578 ok).
- `codex-chatgpt-web` : bouclier télémétrie branché, MAJ GitHub off, `start-aspace-codex-web.ps1 -VerifyOnly` OK.
- Source brute : `00_Memoire/raw/sakana-fugu-10d-architecture-2026.md`.

### Pistes historiques (ni validées ni à lancer automatiquement)
1. `cd 01_Forkable/FKB00_Runtime/automaton; npm i; npx vitest run src/__tests__/aspace-ceo-holon.test.ts` (vitest absent → ERR_MODULE_NOT_FOUND).
2. `cd 01_Forkable/FKB03_3DWorlds/cubefarm; npm i; npx vitest run server/aspaceHolons.test.ts`.
3. UI : touche `Tab` 2D en Tableaux-Portails dans `01_Forkable/FKB03_3DWorlds/cubefarm/client/src/ui/` (données prêtes : `PORTAL_BOARDS_2D`, `LOOP_HIERARCHY` dans `shared/aspaceHolons.ts`) + Mezzanine `agent-office`.
4. Terminologie et décompte des concepts : réconciliés avec la [carte Areas OS](00_Memoire/bundle/areas_os/README.md). Areas OS compte 522 holons, dont 448 spécialistes ; 578 est le total des trois OS. Cela ne valide ni le runtime ni la vue 3D.
5. `00_Memoire\.venv\Scripts\graphify.exe update .`
6. Wire `ASPACE_DOM_TELEMETRY_SHIELD_SCRIPT` aussi dans `markTurnTabSurface` si absent des onglets manuels.
7. Brancher Sakana Fugu (`AspaceFuguRouter`) sur le routeur réel (`freellmapi` :31415, LFM3 :9931).
