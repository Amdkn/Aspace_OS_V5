# AMADEUS WP-A — Factory World (histoire réelle de V5 → décisions typées)

Lot WP-A de la [stratégie « Juge Souverain »](../../../../00_Memoire/bundle/concepts/strategie-v5-juge-souverain.md) (§4).
Objectif : remplacer, à terme, l'oracle écrit à la main du Toy World (WP01) par
des **décisions de mission réelles**, typées selon AMD-S06 (`DecisionQuery`), avec
un label = ce qui s'est effectivement passé dans l'histoire de V5. Aucune
promotion runtime, aucun entraînement de Nano dans ce lot.

## Contenu

| Fichier | Rôle | Réseau |
|---|---|---|
| `snapshot.py` | Collecte brute via `gh api` REST : toutes les PR (state=all, temps, draft, refs, taille, conclusions des check-runs sur la tête), l'historique Git de `00_Memoire/WORKGRAPH-MUSE.md` (sujets des pulses, classés `AVANCEMENT` / `SAISINE` / `other` par regex) et le fichier local (lignes datées). Écrit `data/raw_snapshot.json`. | **oui (seul)** |
| `build_dataset.py` | Hors ligne, déterministe : snapshot → `DecisionQuery` JSONL + `data/manifest.json` (effectifs, SHA-256). | non |
| `baselines.py` | Hors ligne : baselines transparentes, métriques miroir de `system_one/decision_eval.mjs`. Écrit `data/baseline_results.json`. `--crosscheck` re-score via node. | non |
| `test_factory_world.py` | 13 tests unittest (reproductibilité, splits, fuite de labels, schéma, métriques). | non |

Snapshot gelé : `2026-12-06T16:49:15Z`, source `master` = `5b772b66e82b`, 93 PR,
897 commits de pulse (436 SAISINE, 21 AVANCEMENT, 440 other), 272 Ko, corps de PR
omis, titres tronqués à 200 caractères, logins GitHub uniquement.

## Commandes

```bash
cd 04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp_a_factory_world
python3 snapshot.py                 # (optionnel, réseau) nouveau snapshot -> change tous les SHA
python3 build_dataset.py            # régénère les JSONL octet pour octet
python3 baselines.py --crosscheck   # régénère baseline_results.json + contrôle decision_eval.mjs
python3 -m unittest -v test_factory_world.py
```

Stdlib Python uniquement (pas de NumPy). Les JSONL (≈ 0,85 Mo au total) sont commités.

## Familles de questions

| Famille | `kind` | Observation (t) | Options (IDs stables) | Label |
|---|---|---|---|---|
| `pr_outcome_24h` | choice | ouverture de la PR | `merged`, `closed_unmerged`, `still_open` | état 24 h après ouverture |
| `pr_merge_latency` | ordinal | ouverture de la PR | `lt_15m`, `15m_1h`, `1h_24h`, `ge_24h_or_unmerged` | délai réel de fusion |
| `pulse_next` | binary | commit de pulse étiqueté | `advance`, `saisine` | classe du pulse étiqueté suivant |

Features (numériques/catégorielles, pas de texte) : heure UTC, jour, préfixe de
branche, auteur bot, base `master`, et contexte du dépôt **à t** (PR antérieures,
PR ouvertes, fusions sur 24 h, minutes depuis la dernière fusion, médiane des 10
derniers délais de fusion) ; pour les pulses : classe courante, longueur de série,
écarts temporels, pulses `other` sur 6 h. Exclus volontairement car seul l'état
final est exposé par l'API : titre (éditable), drapeau draft, taille du diff,
check-runs.

## Splits gelés (par famille, ordre temporel, purge)

Plus anciens 70 % → train, 15 % suivants → calibration, 15 % plus récents →
holdout. Purge : une ligne dont le label se résout après le début du split
suivant est retirée (aucun split n'apprend un résultat encore inconnu).

| Famille | train | calibration | holdout | purgées | labels holdout |
|---|---|---|---|---|---|
| `pr_outcome_24h` | 65 | 13 | 15 | 0 | 15 merged |
| `pr_merge_latency` | 65 | 13 | 15 | 0 | 14 lt_15m, 1 15m_1h |
| `pulse_next` | 318 | 67 | 69 | 2 | 3 advance, 66 saisine |

Total : **640 DecisionQuery** (93 + 93 + 454). SHA-256 dans `data/manifest.json`.

## Résultats holdout (ECE 10 bins fixes, effectifs dans `baseline_results.json`)

| Famille | Baseline | Acc. | Brier | NLL | ECE | T (calib.) |
|---|---|---|---|---|---|---|
| `pr_outcome_24h` | prior (Laplace) | 1,000 | 0,0316 | 0,1420 | 0,1324 | – |
| `pr_outcome_24h` | logistique + T | 1,000 | 0,0002 | 0,0053 | 0,0053 | 0,778 |
| `pr_merge_latency` | prior | 0,933 | 0,2918 | 0,6152 | 0,3536 | – |
| `pr_merge_latency` | logistique + T | 0,867 | 0,2063 | 0,4200 | 0,1560 | 0,940 |
| `pulse_next` | prior | 0,957 | 0,0832 | 0,1788 | 0,0003 | – |
| `pulse_next` | Markov-1 (classe courante) | 0,957 | 0,0498 | 0,1062 | 0,0314 | – |
| `pulse_next` | logistique + T | 0,971 | 0,0667 | 0,1578 | 0,0395 | 0,708 |

Contrôle croisé `decision_eval.mjs` (node 22) : PASS, écart max 2,8e-17 sur 7 jeux.

Lecture honnête :
- `pr_outcome_24h` est **dégénéré au holdout** (15/15 fusionnées, aucune PR fermée
  sans fusion dans toute l'histoire) : l'accuracy 1,0 ne mesure aucune compétence ;
  seul le Brier/NLL indique que la logistique concentre la masse sur `merged`.
- `pr_merge_latency` : la logistique perd en accuracy face au prior (13/15 contre
  14/15) mais gagne en Brier/NLL/ECE — résultat faible, sur 15 cas.
- `pulse_next` : la règle Markov-1 domine en Brier et NLL ; la logistique gagne 1
  cas sur 69 en accuracy. Aucune différence n'est significative à cette taille.

## Contrôles anti-fuite (les plus importants)

1. Chaque feature est calculée depuis `pr_view(prs, t)` / le préfixe de pulses à t
   (événements postérieurs effacés).
2. Le test recalcule **toutes** les features (train, calibration, holdout) depuis un
   monde tronqué ré-implémenté indépendamment (PR futures absentes, fusions futures
   annulées, champs d'état final effacés) et exige l'égalité exacte.
3. Mutation adverse : pour chaque requête holdout, tout le futur est réécrit
   (issues inversées, PR inventée en 2099, classes de pulses futurs inversées) ; les
   features ne doivent pas bouger.
4. Contrôle négatif vérifié à la main : un builder volontairement fuyant (sans
   effacement du futur) fait échouer les 3 tests.
5. `resolved_at > observed_at` pour chaque label ; purge inter-splits vérifiée.

## Limites

- Données réelles mais **petites** (93 PR, 454 pulses étiquetés) et sur un mois.
- Biais de sélection : un seul opérateur humain, PR quasi toujours fusionnées en
  minutes (agents), aucune PR rejetée ; régimes de pulse changeants (SAISINE
  n'existe qu'à partir du 2026-11-11, mode événementiel depuis ADR-005 D2/D3).
- `pulse_next` mesure le comportement de l'instrument Muse autant que la Factory.
- Les features sont des proxys de contexte, pas l'état de mission complet.
- Pas d'entraînement Nano, pas de seeds multiples, pas d'intervalles appariés ;
  aucune promotion runtime, G2 inchangé.

## Prochaines étapes

- **WP-A2** : adaptateur pour que Nano consomme ces features (`DecisionQuery` →
  vecteur d'entrée, tête de décision par famille), évalué sur les mêmes splits gelés
  contre ces baselines.
- **WP-B** : labels or d'A0 (questions typées hebdomadaires) au même format, pour
  dépasser les questions dont la réponse est triviale dans l'histoire.
