# WP-A2 — Le score agrégé masque la classe « advance »

Relecture indépendante, sans entraînement ni donnée nouvelle. Base V5 : `2e8f7f64121cf7cb2fb037320feffee10c79d927` ; le jeu WP-A est figé à `2026-12-06T16:49:15Z`.

Sources : [questions et labels](../wp_a_factory_world/data/pulse_next.jsonl), [référence Markov-1](../wp_a_factory_world/data/baseline_results.json), [six séries Nano](data/a2_decision_estimates.jsonl).

Jointure sur `question_id` : 69 questions de holdout uniques, une distribution Markov-1 et six Nano par question. L’ordre des options Nano et la cible Markov correspondent au contrat de chaque question. Brier multiclasse = somme des erreurs quadratiques sur les options ; pour Nano, moyenne sur les trois seeds de chaque profil, puis sur les questions (les seeds ne sont pas des événements indépendants).

| Classe réalisée | Questions | Markov-1 | Nano 2×32 | Nano 4×128 |
|---|---:|---:|---:|---:|
| saisine | 66 | 0.00172 | 0.02229 | 0.03724 |
| advance | 3 | 1.10815 | 1.28343 | 1.34236 |
| Moyenne d’ensemble | 69 | 0.04982 | 0.07712 | 0.09398 |
| Moyenne des deux classes, poids égaux | 69 | 0.55494 | 0.65286 | 0.68980 |

Les 69 labels du holdout forment deux séquences contiguës de même classe (66 saisines, puis 3 avancées) sur deux dates UTC. Ce ne sont pas 69 essais indépendants. Markov-1 est meilleur sur les deux classes ici, mais son Brier sur les avancées est supérieur à 1 (échelle 0–2), donc il ne constitue pas un détecteur d’avancement prêt. Les trois avancées ne permettent pas de généraliser ce jugement.

**Conséquence pour WP-C** : ne pas utiliser ce score pour une promotion ou un arbitrage A0. Évaluer séparément les événements du régime ADR-005 à partir de labels explicitement définis pour ce régime. Garder les anciennes séries comme référence historique, sans combler les observations manquantes et sans réétiqueter les pulses `other`. Aucun changement de modèle, seuil, source ou permission.
