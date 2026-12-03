# AMD-S03 — Predictive Wargame / World Model

## Hypothèse H2
La prédiction conditionnée par les actions améliore la sélection de trajectoires par rapport à une politique réactive, à coût de calcul égal. Modèle P(z_t,a_t,g,contraintes) -> ẑ_{t+1}, distribution d'incertitude, coûts, horizon; prédictions hiérarchiques sous-objectifs courts/longs. Objectif JEPA-style : rapprochement de représentations futures observées (encodeur cible stabilisé et garde contre effondrement), pertes auxiliaires pour contraintes/état objectif, calibration et contrôle de dérive.

## Environnement
Toy World déterministe avec reset(seed), step(action), observation, coût, terminal, oracle de vérité. États : graphe de dépendances, tâches ouvertes, ressources, version des services, erreurs d'action, preuves disponibles. Actions : réparer, attendre, réaffecter, tester, vérifier. Scénarios : service indisponible, contradiction, tâche orpheline, dépendance cyclique, concurrence, interruption, fausse réussite, limite de budget. Seules transitions réellement observées entrent dans le dataset de vérité; trajectoires imaginées portent un marqueur simulation. Planificateur à horizon borné (beam search ou MPC), incertitude élevée -> observation ou replanification, pas d'action irréversible sur prédiction seule.

## Réutilisation V5
01_Forkable/FKB00_Runtime/02_PredictiveWargame_MachineLearning contient MiroFish, AutoGluon, Mitra, Chronos, PathFM, TabFM, TimesFM et des engines Python. Le manifeste distingue moteurs commerciaux Apache-2.0 et modèles non commerciaux (certaines variantes à vérifier); les jurys non commerciaux restent en recherche interne et ne contaminent pas un produit vendu ou un dataset dérivé sans contrôle juridique. Ne pas prétendre qu'un forecast tabulaire est déjà un JEPA appris. Brancher ces modèles uniquement via adaptateurs d'évaluation compatibles, après preuve de poids/revision/licence. SHA-256 LFS du contenu, jamais SHA Git du pointeur.
- MiroFish : simulation multi-agent candidate; vérifier causalité et reproductibilité.
- Mitra/TabFM : baselines de prédiction tabulaire.
- Chronos/TimesFM : baselines de séries temporelles.
- PathFM : trajectoires continues en recherche, sous réserve licence.
Les prédicteurs externes ne sont pas obligatoires pour le modèle original.

## Gates
B0 : oracle deterministic, replay exact, split seeds et familles de scénarios. B1 : prédiction future vs persistance et modèle sans action; métriques erreur, Brier/ECE sur événements binaires, coût et précision des transitions. B2 : comparaison planification vs policy réactive; mesurer regret, succès, erreurs sous changement de distribution. B3 : transfert vers un dépôt de test isolé et actions réellement vérifiées. Pas de prédiction assimilée à un fait, pas de mission validée par simulateur seul.
