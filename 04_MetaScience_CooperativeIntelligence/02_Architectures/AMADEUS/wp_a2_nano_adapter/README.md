# AMADEUS WP-A2 — Adaptateur Nano sur Factory World (décisions réelles)

Lot WP-A2 de la [stratégie « Juge Souverain »](../../../../00_Memoire/bundle/concepts/strategie-v5-juge-souverain.md).
Objectif : faire consommer à la famille Nano les **640 `DecisionQuery` réelles** de
[WP-A](../wp_a_factory_world/README.md), produire des `DecisionEstimate` (AMD-S06)
calibrées avec **abstention** (renvoi System 2 / A0), et comparer honnêtement aux
baselines WP-A sur les **mêmes splits gelés**. Aucune promotion runtime ; les
checkpoints et le code Nano Toy World (WP01) ne sont pas modifiés.

## Contenu

| Fichier | Rôle |
|---|---|
| `adapter.py` | `DecisionQuery` → ensemble de jetons d'options `[MAX_OPTIONS=4, 39]` + masque. Jeton j = contexte de la requête ‖ one-hot famille ‖ one-hot option (vocabulaire global 9 IDs). Numérique : log1p signé puis z-score **stats par famille calculées sur train seul** ; `hour_utc` en sin/cos ; catégoriel one-hot sur les niveaux vus en train (inconnu → zéros). Ne lit que `family`, `features`, `options` (jamais label / split / `resolved_at`). Écrit `data/feature_spec.json` (versionné `amadeus.wp_a2.feature_spec.v1`, SHA des IDs train + manifest WP-A). |
| `nano_decision.py` | `NanoDecision` : tronc résiduel **miroir fidèle** (pas import) du `Nano` de `wp01_toy_world/nano_4x128_cpu.py` — mêmes blocs `tanh(z·token_i + mean·context_i + b_i)`, résidu 0,5, moyenne de contexte masquée, même init, même Adam (lr 1e-3). Seules l'entrée (39 au lieu de 20) et la tête changent. Miroir plutôt qu'import car `Nano` code en dur `FEATURES=20` et le vocabulaire d'actions Toy World ; un test vérifie numériquement l'égalité du tronc sur poids partagés. Profils `4x128` (défaut Nano, 137 091 paramètres) et `2x32` (5 539). |
| `evaluate.py` | Entraînement train (60 époques fixes, batch 32, **pas d'early stopping**), température par famille sur calibration, seuil d'abstention par famille sur calibration, holdout évalué une fois. Seeds 17/23/41. Écrit `data/a2_results.json` et `data/a2_decision_estimates.jsonl` (594 `DecisionEstimate`). Contrôle croisé via `node system_one/decision_eval.mjs`. |
| `test_nano_adapter.py` | 15 tests unittest. |

**Choix multi-famille** : un **tronc partagé** + **une tête de score par famille** +
one-hot famille dans chaque jeton. `pr_outcome_24h` et `pr_merge_latency` observent
les mêmes PR avec les mêmes features et `pulse_next` partage le contexte dépôt : le
tronc mutualise 448 requêtes train au lieu de 65 ; la tête par famille garde
vocabulaire d'options, température et seuil séparés (aucune masse possible sur une
option d'une autre famille : slots invalides → probabilité exactement 0).

**Contrôle sélectif** : accepter le candidat ssi `max p ≥ τ`, sinon ABSTENTION →
route `SYSTEM_2_A0`. τ minimise sur **calibration seule** le coût moyen
`1 × erreur acceptée + 0,25 × abstention` (une revue A0 = ¼ d'erreur autonome ;
fixé a priori), candidats `{0} ∪ confiances calibration ∪ {∞}`, égalité → τ le plus
bas. Même règle appliquée aux baselines WP-A (probabilités recalculées avec leurs
paramètres stockés, holdout vérifié identique à `baseline_results.json` à 1e-12).

## Commandes

```bash
cd 04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp_a2_nano_adapter
pip install numpy                     # NumPy seul (testé 2.3.5), CPU, 1 thread BLAS
python3 adapter.py                    # régénère data/feature_spec.json
python3 evaluate.py                   # ~11 s : régénère a2_results.json + estimates, octet pour octet
python3 -m unittest -v test_nano_adapter.py
```

Poids non commités (≤ 0,6 Mo mais inutiles) : reproductibles depuis (seed, profil,
spec) et identifiés par SHA-256 dans `a2_results.json` (`runs[].weights_sha256`).

## Résultats holdout (moyenne [min–max] sur 3 seeds ; ECE 10 bins fixes, effectifs dans `a2_results.json`)

| Famille (n holdout) | Modèle | Acc. | Brier | NLL | ECE |
|---|---|---|---|---|---|
| `pr_outcome_24h` (15) | prior | 1,000 | 0,0316 | 0,1420 | 0,1324 |
| | **logistique + T** (meilleure) | 1,000 | **0,0002** | **0,0053** | **0,0053** |
| | Nano 4x128 | 1,000 | 0,0379 [0,025–0,055] | 0,1151 [0,070–0,157] | 0,1022 |
| | Nano 2x32 | 1,000 | 0,0128 [0,000–0,038] | 0,0347 [0,005–0,094] | 0,0304 |
| `pr_merge_latency` (15) | prior | **0,933** | 0,2918 | 0,6152 | 0,3536 |
| | **logistique + T** (meilleure) | 0,867 | **0,2063** | **0,4200** | 0,1560 |
| | Nano 4x128 | 0,822 [0,667–0,933] | 0,4746 [0,436–0,529] | 0,9113 [0,845–1,005] | 0,4284 |
| | Nano 2x32 | 0,556 [0,333–0,933] | 0,4920 [0,186–0,653] | 0,9000 [0,399–1,174] | **0,1399** |
| `pulse_next` (69) | prior | 0,957 | 0,0832 | 0,1788 | **0,0003** |
| | **Markov-1** (meilleure) | 0,957 | **0,0498** | **0,1062** | 0,0314 |
| | logistique + T | **0,971** | 0,0667 | 0,1578 | 0,0395 |
| | Nano 4x128 | 0,957 [0,957–0,957] | 0,0940 [0,070–0,141] | 0,1995 [0,152–0,293] | 0,0927 |
| | Nano 2x32 | 0,957 [0,957–0,957] | 0,0771 [0,074–0,083] | 0,1791 [0,165–0,194] | 0,0882 |

Températures calibration Nano 4x128 : 1,4–3,2 (> 1 : le 4x128 sur-apprend, perte
train finale ≈ 0,03) ; 2x32 : 0,3–2,2.

Comparaison appariée par requête vs meilleure baseline (somme sur 3 seeds) :

| Famille | Modèle | Correct (V/N/D) | Brier par requête (V/N/D) |
|---|---|---|---|
| `pr_outcome_24h` vs logistique | 4x128 | 0/45/0 | 0/0/45 |
| | 2x32 | 0/45/0 | 18/0/27 |
| `pr_merge_latency` vs logistique | 4x128 | 1/41/3 | 7/0/38 |
| | 2x32 | 1/29/15 | 10/0/35 |
| `pulse_next` vs Markov-1 | 4x128 | 0/207/0 | 3/0/204 |
| | 2x32 | 0/207/0 | 4/0/203 |

### Abstention (τ gelé sur calibration, appliqué au holdout)

| Famille | Modèle | Couverture | Risque sélectif | Coût moyen |
|---|---|---|---|---|
| `pr_outcome_24h` | logistique / prior | 1,000 / 1,000 | 0 / 0 | **0,000** |
| | Nano 4x128 · 2x32 | 0,956 · 0,956 | 0 · 0 | 0,011 · 0,011 |
| `pr_merge_latency` | prior | 1,000 | 0,067 | **0,067** |
| | logistique | 0,933 | 0,143 | 0,150 |
| | Nano 4x128 | 0,311 [0,00–0,87] | 0 (2 seeds ; 1 seed abstient tout) | 0,172 |
| | Nano 2x32 | 0,311 [0,07–0,80] | 0 | 0,172 |
| `pulse_next` | Markov-1 | 0,971 | 0,015 | **0,022** |
| | prior · logistique | 1,000 · 0,580 | 0,043 · 0,025 | 0,043 · 0,120 |
| | Nano 4x128 | 0,700 [0,12–1,00] | 0,024 | 0,099 |
| | Nano 2x32 | 0,807 [0,45–0,99] | 0,020 | 0,068 |

Contrôle croisé `decision_eval.mjs` (node 22) : **PASS**, 18 jeux Nano, écart < 1e-9.

## Verdict honnête

**Nano ne bat aucune baseline simple sur Factory World**, ni en Brier/NLL, ni en coût
sélectif, et c'était attendu : 65 à 318 exemples train, labels quasi constants
(holdout 15/15 `merged`, 14/15 `lt_15m`, 66/69 `saisine`). Le 4x128 sur-apprend
(T > 1 nécessaire) ; le 2x32 est mieux calibré mais instable entre seeds sur
`pr_merge_latency` (accuracy 0,33–0,93). L'abstention fonctionne mécaniquement
(risque sélectif holdout 0 sur `pr_merge_latency`, seuil gelé, routage A0 tracé dans
chaque `DecisionEstimate`) mais achète ce risque nul au prix d'une couverture
d'environ 31 %, plus cher que la règle prior au coût fixé. L'adaptateur est
donc **opérationnel et vérifié** ; le **signal** manque, pas la tuyauterie.
Aucune promotion runtime, G2 inchangé.

## Limites

- Holdout minuscule (15/15/69) : un seul cas change l'accuracy de 6,7 points ; aucune
  différence n'est significative. Pas d'intervalle bootstrap (n trop faible pour être
  informatif).
- Familles dégénérées au holdout (`pr_outcome_24h`) : l'accuracy 1,0 ne mesure rien.
- Hyperparamètres (60 époques, lr, coût d'abstention 0,25) fixés a priori, non
  optimisés : un réglage sur calibration aurait contaminé le seuil.
- Calibration (13 requêtes PR) trop petite pour un τ stable : τ varie de 0,37 à 0,70
  selon la seed.
- Reproductibilité octet pour octet vérifiée sur NumPy 2.3.5 / 1 thread BLAS ; un
  autre CPU/BLAS peut changer les SHA des poids (float32).
- `latency_ms` non mesurée dans l'artefact reproductible (null).
- Mêmes biais que WP-A : un opérateur, un mois, PR d'agents fusionnées en minutes.

## Prochaine étape

- **WP-B** : labels or d'A0 (questions typées hebdomadaires, au même schéma) pour
  des questions dont la réponse n'est pas triviale dans l'histoire — seule voie pour
  un signal réel. Relancer `evaluate.py` tel quel sur ces familles.
- **WP-C** : shadow live — Nano 2x32 produit des `DecisionEstimate` sur les nouvelles
  PR/pulses sans aucun pouvoir d'action, comparé a posteriori aux baselines.
