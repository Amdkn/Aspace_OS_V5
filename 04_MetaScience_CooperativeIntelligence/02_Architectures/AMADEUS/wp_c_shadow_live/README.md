# AMADEUS WP-C — Shadow live sur la Factory (observation seule)

Lot WP-C de la [stratégie « Juge Souverain »](../../../../00_Memoire/bundle/concepts/strategie-v5-juge-souverain.md).
Pour chaque **nouvel** événement Factory postérieur à la coupure du snapshot WP-A
(`2026-12-06T16:49:15Z`) — PR ouverte, pulse étiqueté sur `00_Memoire/WORKGRAPH-MUSE.md` —
le shadow émet des `DecisionEstimate` typées (AMD-S06) d'un **champion** et d'un
**challenger**, applique la règle d'abstention **gelée**, puis, une fois l'horizon
passé, joint chaque estimation au résultat réel (label retardé) et la note.
**Il n'agit jamais** : 0 dispatch, 0 écriture GitHub (ni commentaire, label, fusion, commit).

## Contenu

| Fichier | Rôle |
|---|---|
| `shadow.py` | CLI. Lecture REST via `gh api --method GET` sur 2 endpoints en liste blanche (`pulls`, `commits`) ; features « à l'instant d'observation » importées de WP-A (`pr_view`, `pr_features`, `pulse_features`) ; adaptateur WP-A2 ; sorties dans `--out`. |
| `test_shadow.py` | 26 tests unittest hors ligne (fixture REST reconstruite en mémoire depuis le snapshot WP-A commité). |
| `../../../../.github/workflows/amadeus-shadow-live.yml` | Toutes les 6 h (`17 */6 * * *`) + manuel ; permissions `contents: read`, `pull-requests: read` ; fenêtre 7 jours ; résultat en **artefact** (30 jours) + résumé dans le job. |

## Champion / challenger

| Rôle | Définition | Seuil τ et température |
|---|---|---|
| Champion | par famille, la baseline WP-A au **meilleur Brier holdout** (`baseline_results.json`) : `pr_outcome_24h` → logistique + T, `pr_merge_latency` → logistique + T, `pulse_next` → Markov-1. Re-ajustée comme WP-A la définit (fit sur train, T de calibration) et vérifiée égale aux probabilités holdout stockées (≤ 1e-12). | τ lu dans `a2_results.json` (`baseline_<nom>.selective`, choisi sur calibration). |
| Challenger | Nano 2x32, seed 17, ré-entraîné de façon déterministe sur le split train commité (protocole WP-A2, 60 époques) ou chargé d'un cache de poids **hors Git** (`--cache-dir`, défaut `~/.cache/amadeus_wp_c`). SHA des poids comparé à WP-A2 (`b0ad0b998a39`). | T et τ lus dans `a2_results.json` (`runs[2x32, 17]`). |

Aucun seuil ni température n'est recalculé sur les données live (testé : les fonctions
de choix sont piégées pendant un run complet).

Règle : accepter le candidat ssi `max p ≥ τ` → `decision.action = OBSERVE`,
`route = CANDIDATE_OBSERVE_ONLY` ; sinon `abstained = true`, `action = DELEGATE`,
`route = SYSTEM_2_A0`. Même dans le cas accepté, rien n'est exécuté.

## Lire l'artefact `amadeus-shadow-live-<run_id>`

| Fichier | Contenu |
|---|---|
| `events.json` | Réponses REST brutes lues (rejouables : `python3 shadow.py --events events.json --out d`). |
| `estimates.jsonl` | Une `DecisionEstimate` par (question, rôle) : `model_revision`, `question_id`, `state_version` (hash de la vue d'observation `view-<sha12>@t`), `distribution`, `decision`, `uncertainty`, `abstained`, `route`, `threshold`, `dispatched: false`. |
| `delayed_labels.jsonl` | Jointure label retardé : `status` `resolved`/`pending`, `realized`, `resolved_at`, `brier`, `correct`. Un label n'est pris en compte que si `resolved_at ≤ as_of` (vue tronquée à `as_of`). |
| `rejections.jsonl` | Événements rejetés avec code explicite, sans estimation. |
| `summary.json` / `summary.md` | Par famille et rôle : n, résolus, accuracy, Brier, couverture, risque sélectif, coût (1 erreur / 0,25 renvoi A0) ; accord champion/challenger (candidat, route) ; V/N/D Brier ; sondes négatives. |

Sortie déterministe pour un même `events.json` (aucune horloge hors `fetched_at`).

## Garanties d'innocuité

- `assert_read_only` refuse, **avant** tout lancement de processus, toute commande autre que
  `gh api --method GET -H <accept> repos/<o>/<r>/(pulls|commits)?…` (POST/PATCH, `-f`, GraphQL,
  commentaires, merge, dispatch…).
- Le workflow n'a que des permissions de lecture, `persist-credentials: false`, et n'écrit que
  dans `$RUNNER_TEMP` → artefact. Aucun commit, donc aucun déclenchement des workflows `push`
  et aucun bruit de commit (ADR-005).
- Sondes négatives à chaque run : `forged_authority`, `stale_snapshot`, `unknown_family`,
  `malformed_event` (+ `before_cutoff`, `future_event` dans les tests) → code de rejet, aucune estimation.
- Un rejeu ne peut pas avancer `--as-of` au-delà de `fetched_at` : un ancien instantané
  ne permet pas de déclarer une PR toujours ouverte à 24 h. Le résumé conserve
  `source_fetched_at`. Pour rejoindre des résultats ultérieurs, capturer un nouvel
  instantané ; un rejeu ne date pas à lui seul une prévision prospective.
- Anti-fuite : features recalculées depuis la vue à t ; test de réécriture du futur
  (issues inversées, PR en 2099, classes de pulses inversées) → estimations antérieures identiques ;
  contrôle négatif vérifié à la main (builder sans effacement du futur → test en échec).

## Promotion : aucune

Le shadow ne donne aucun pouvoir au modèle. Une promotion exigerait, cumulativement :
1. les **gates G2** (`06_CALIBRATED_SYSTEM_ONE.md`) : 3 seeds, intervalles appariés, seuils gelés
   avant test, risque-couverture, latence et coût réels ;
2. des **labels or WP-B** d'A0 sur des questions non triviales (les familles actuelles sont
   quasi constantes) ;
3. un **ordre explicite d'A0 / `human:amdkn`**.

## Limites

- Très peu d'événements : la Factory produit quelques PR par jour ; depuis ADR-005 (pulse
  événementiel) les pulses sont surtout `other`, donc `pulse_next` peut rester vide longtemps.
- Les labels PR sont quasi constants (fusion en minutes) : un accord ou un Brier sur quelques
  cas ne mesure pas une compétence.
- L'artefact expire après 30 jours ; pas d'agrégation longitudinale (choix de sobriété : 0 commit).
- Le SHA des poids Nano peut différer sur un autre CPU/BLAS. Si l’empreinte diffère de WP-A2, le rapport conserve les deux empreintes et marque `comparison_status: weights_mismatch`. Le champion continue seul ; aucun seuil ni température WP-A2 n’est appliqué au challenger non vérifié.
- Pas de mesure de latence (`latency_ms: null`).

## Commandes

```bash
cd 04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp_c_shadow_live
python3 shadow.py --since 2026-12-06T16:49:15Z --out /tmp/amadeus-shadow   # réseau, GET seulement
python3 -m unittest -v test_shadow.py                                        # hors ligne, ~1 min
```
