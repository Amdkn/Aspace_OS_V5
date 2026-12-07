# AMADEUS WP-B — Oracle A0 (labels or hebdomadaires)

Lot WP-B de la [stratégie « Juge Souverain »](../../../../00_Memoire/bundle/concepts/strategie-v5-juge-souverain.md).
WP-A2 et WP-C l'ont montré : l'historique Factory seul n'a pas de signal (labels quasi
constants). WP-B fournit des **labels or** venus du propriétaire humain (A0) : 10 questions
typées, une fois par semaine, au même schéma `DecisionQuery` / `DecisionEstimate` (AMD-S06,
[06_CALIBRATED_SYSTEM_ONE.md](../06_CALIBRATED_SYSTEM_ONE.md), WP02-S1B).

**État au 2026-12-06 : 0 semaine réelle.** Premier uplink : dimanche 2026-12-13. Aucune
réponse n'a été inventée ; les seules données de ce dossier sont des fixtures
**synthétiques** sous `tests/`.

## Le rituel du dimanche (17:00 America/New_York)

1. Ouvrir le formulaire Airtable « Oracle A0 » (base `appZweEBiUBYd3q0p`, table `tblBp6UzI6FxstkvS`).
2. Répondre aux 10 questions (date `Semaine` = le dimanche ; la note libre est facultative).
3. C'est fini. Si une suggestion d'Amadeus existe, elle se confirme ou se corrige en répondant.

## Contenu

| Fichier | Rôle |
|---|---|
| `schema.json` | `amadeus.wp_b.oracle_schema.v1` : 10 gabarits `DecisionQuery` (`question_id` stable `wpb.qNN.*`, `kind` choice/ordinal, options à slug stable et `rank`), correspondance nom de choix Airtable → ID d'option, ID de champ et ID de choix Airtable (`sel…`). |
| `import_oracle.py` | Import **hors ligne** d'un export (JSON du MCP Airtable `list_records_for_table` ou CSV) → `data/oracle_labels.jsonl`. |
| `predict.py` | « Amadeus suggère, A0 confirme » : une `DecisionEstimate` par question avant l'uplink → `suggestions_<semaine>.json` + `.md` (lecture 30 s). |
| `evaluate.py` | Évaluation walk-forward (entraînement sur semaines < t, prédiction de t) ; contrôle croisé `system_one/decision_eval.mjs`. |
| `test_oracle.py` | 21 tests unittest (données synthétiques). |
| `tests/synthetic_fixture.py`, `tests/fixtures/` | Générateur et petits exports **SYNTHÉTIQUES** (ids `recSYNTH…`, `"synthetic": true`, chaîne témoin dans la note libre). Jamais des réponses d'A0. |

| Q | `question_id` | kind | options |
|---|---|---|---|
| Q01 Domaine prioritaire | `wpb.q01.domaine_prioritaire` | choice | LD01 … LD08 |
| Q02 Santé (LD03) | `wpb.q02.sante_ld03` | ordinal | GREEN < ORANGE < RED < HALT_LD03 |
| Q03 Cognition (LD04) | `wpb.q03.cognition_ld04` | ordinal | GREEN < ORANGE < RED < HALT_LD04 |
| Q04 Énergie | `wpb.q04.energie` | ordinal | 1 … 5 (champ note) |
| Q05 Projet à pousser | `wpb.q05.projet_a_pousser` | choice | 6 projets |
| Q06 Éliminer (DEAL) | `wpb.q06.eliminer_deal` | choice | 5 |
| Q07 Automatiser (DEAL) | `wpb.q07.automatiser_deal` | choice | 5 |
| Q08 Heures deep work | `wpb.q08.heures_deep_work` | ordinal | 0 / 1-3 / 4-6 / 7-9 / 10+ |
| Q09 Score 12WY | `wpb.q09.score_12wy` | ordinal | <50 % / 50-69 / 70-84 / 85+ |
| Q10 V5 me sert | `wpb.q10.v5_me_sert` | ordinal | Oui / Partiellement / Non |

## Import par l'agent (session avec le connecteur Airtable)

1. Lister les enregistrements de `tblBp6UzI6FxstkvS` (base `appZweEBiUBYd3q0p`) avec
   `list_records_for_table` — **lecture seule**, l'agent n'écrit jamais dans Airtable.
2. Enregistrer la réponse JSON telle quelle **hors du dépôt** (ex. `/tmp/oracle_export.json`) :
   elle contient la note libre.
3. `python3 import_oracle.py --input /tmp/oracle_export.json` (exit 0 = écrit, 2 = refusé, rien écrit).
4. `python3 predict.py --record-context --out /tmp/wpb` avant le dimanche suivant ;
   `python3 evaluate.py` dès 2 semaines réelles.

Règles de l'import (toute violation → exit 2, aucun fichier écrit) :
- choix inconnu, ID de choix `sel…` incohérent avec le nom, note hors 1..5 → refus ;
- date non ISO `YYYY-MM-DD` ou postérieure à `--as-of` (défaut : aujourd'hui UTC) → refus ;
- semaines en double → on garde l'enregistrement au `createdTime` le plus récent ; à défaut
  (ou égalité), le dernier dans l'export ; signalé dans le rapport (`duplicates`) ;
- réponse vide → ignorée et signalée (`missing_answers`), jamais imputée ;
- un export synthétique ne peut pas être écrit dans `data/`.

Chaque ligne de `data/oracle_labels.jsonl` : `week`, `question_id`, `code`, `kind`,
`label {option_id, target}`, `provenance {base_id, table_id, record_id, field_id, export_sha256}`,
`schema_version`, `synthetic`.

## Confidentialité (défauts)

- **Note libre** (`fldRcrHnGBcv0mOWb`) : supprimée à la lecture, avant toute validation.
  Jamais feature, jamais label, jamais écrite ni affichée (testé par chaîne témoin).
- **Santé LD03 / cognition LD04 (Q02/Q03)** : ce sont des **données personnelles de santé**.
  C'est A0 qui décide si elles sont commitées. Défaut : `--exclude-health` **actif** — Q02/Q03
  ne sont pas écrites dans le fichier commité sauf `--include-health`. Sans elles, Amadeus
  n'émet aucune suggestion santé (« réponds »).
- Le fichier de labels ne contient que des réponses typées ; `data/context_log.jsonl`
  (optionnel, `--record-context`) ne contient que des **comptes** (commits, merges, compteurs WP-C).

## Prédiction : « Amadeus suggère, A0 confirme »

Contexte strictement antérieur à la semaine t : réponses des semaines < t (décalées),
activité git des 7 jours avant t (`git log` local : commits hors merge, merges = PR fusionnées),
compteurs du `summary.json` WP-C s'il est fourni et que son `as_of` < t.

| Modèle | Définition |
|---|---|
| persistance | dernière réponse, lissée : `0,5` sur elle + `0,5` uniforme (fixé a priori) |
| fréquence | prior de Laplace `(n_k + 1) / (n + K)` |
| Nano 2x32 | tête de décision WP-A2 (`nano_decision.py` importé tel quel, seed 17, 60 époques), jetons d'options `contexte ‖ one-hot question ‖ one-hot option` ; **seulement si ≥ N semaines** (`--min-weeks`, défaut 8) |

Semaines de calibration = les `max(2, n // 4)` dernières de l'historique. Sur elles seules :
température Nano, champion par question (Brier moyen le plus bas ; égalité → fréquence,
persistance, Nano) et seuil d'abstention τ par la **règle gelée WP-A2** (coût 1 par erreur
acceptée, 0,25 par renvoi A0 ; candidats `{0} ∪ confiances ∪ {∞}` ; égalité → τ le plus bas).
**Moins de N semaines : « données insuffisantes », baselines seules, τ = ∞ → on demande
toujours à A0.** Route `SUGGEST_A0_CONFIRMS` si `max p ≥ τ`, sinon `ASK_A0`. Dans les deux
cas A0 répond ; rien n'est écrit dans Airtable ni exécuté.

## Évaluation

`evaluate.py` : walk-forward, par question et modèle (persistance, fréquence, Nano, champion) :
accuracy, Brier, NLL, ECE (10 bins fixes, effectifs), et pour le champion couverture, risque
sélectif, coût moyen. Métriques = miroir Python de `decision_eval.mjs` (via WP-A
`baselines.evaluate`), contrôle croisé par `node` (écart < 1e-9). Avec 0 semaine réelle :
`status: no_real_weeks`, exit 0. `python3 evaluate.py --synthetic` vérifie la tuyauterie sur la
fixture synthétique (marquée comme telle partout, jamais écrite dans `data/`).

## Lien avec WP-C et règle de promotion

- Quand des labels existent, les familles oracle (`wpb.q01…q10`) rejoignent le shadow WP-C :
  le **champion** reste la meilleure baseline (fréquence/persistance) choisie sur calibration,
  le **challenger** est Nano 2x32 ; mêmes seuils gelés, même notation par label retardé (la
  réponse du dimanche).
- **Aucune promotion.** Une promotion exigerait cumulativement : les gates **G2**
  (06_CALIBRATED_SYSTEM_ONE.md : 3 seeds, intervalles appariés, seuils gelés avant test,
  risque-couverture), **assez de semaines** réelles (bien au-delà des 8 qui ne font qu'activer
  Nano), et un **ordre explicite d'A0**.

## Commandes

```bash
cd 04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/wp_b_oracle_a0
python3 import_oracle.py --input /tmp/oracle_export.json        # + --include-health si A0 le décide
python3 predict.py --week 2026-12-13 --out /tmp/wpb             # suggestions_<semaine>.json/.md
python3 evaluate.py                                             # no_real_weeks tant que < 2 semaines
python3 evaluate.py --synthetic                                 # tuyauterie, données synthétiques
python3 -m unittest -v test_oracle.py
```

Dépendances : Python 3 + NumPy (Nano), `node` pour le contrôle croisé (sinon `SKIPPED`).

## Limites

- 0 semaine réelle : rien n'est mesuré sur A0. Les chiffres `--synthetic` ne disent rien d'A0.
- Une semaine = un exemple par question : après un cycle 12WY, n ≈ 12 ; tout écart de Brier sera non
  significatif longtemps. Les baselines resteront probablement championnes.
- Clone superficiel : les comptes git des semaines anciennes peuvent être sous-estimés
  (`git_shallow` est signalé dans la sortie) ; `--record-context` fige les comptes à la volée.
- Les artefacts WP-C expirent après 30 jours : le compteur shadow n'existe que pour les
  semaines capturées par `--record-context`.
- Q09 (score de la semaine passée) est une mesure rétrospective : on la prédit quand même
  comme les autres, sans l'utiliser comme vérité de Q08.
- Pas de latence mesurée (`latency_ms: null`).

## Cadence (décision du propriétaire, 2026-12-07)

`cadence.py` (stdlib, testé par `test_cadence.py`) fixe le rythme dans le 12 Week Year, ancré sur le lundi 2026-10-12 (S01 Curie) :

| Jour | Rôle |
|---|---|
| Semaine A (indice pair) : lundi, mercredi, vendredi | Séance Oracle « sprint » (Million Dollar Weekend · 100M Offers) |
| Semaine B (indice impair) : mardi, jeudi, samedi | Séance Oracle « sprint » |
| Dimanche | Rock 12WY : revue des 3 séances, score de la semaine |
| Tous les jours | Relais Pike → Una, délégation aux Holons 20 % Tech OS · 30 % Life OS · 50 % Areas OS (`delegation_gap`) |

Une séance = un enregistrement : le champ « Semaine » du formulaire reçoit la **date de la séance**. `import_oracle.py` indexe déjà par date ISO, donc trois séances par semaine sont trois enregistrements distincts, sans changement d'import ni d'évaluation. Rappels : agenda Google « 12WY Curie » (séances 19:30 heure de l'Est, Pike 07:00 tous les jours, Rock dimanche 17:00).

```
python3 cadence.py --date 2026-12-07 --weeks 2
```

`cadence.py` utilise la date civile du calendrier `America/New_York` par défaut. Pour un rejeu ou une saisie tardive, passer la date locale de la séance via `--date`; si la base de fuseaux manque, `--date` est requis. Cela ne change pas la règle `--as-of` de l’importeur.
