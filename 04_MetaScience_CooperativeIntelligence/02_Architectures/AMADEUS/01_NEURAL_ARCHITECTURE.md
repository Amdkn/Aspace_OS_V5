# AMD-S01 — Holonic Adaptive Neural Architecture

## Hypothèse H1
Une politique d'action non autorégressive, conditionnée par état, objectif et contraintes, peut apprendre à clôturer des missions numériques avec moins de supervision qu'un LLM outillé à budget comparable. Le modèle initial est entraîné à partir d'une initialisation aléatoire; les modèles existants servent de références expérimentales, pas de fusion de poids.

## Calcul
Observations o_t = événements typés, texte, image, audio, graphe et télémétrie. Encoders E_m(o_t) -> tokens latents par modalité; fusion par attention croisée masquée et provenance; z_t = encode(o_<=t, mémoire autorisée). L'espace latent ne remplace jamais l'état réel signé. Les langues sont alignées par paires sémantiques et jeux de données multilingues; inclure langues non vues et tests d'équivalence de décisions. Les entités, relations et types structurés restent consultables par le runtime.
- L0 réflexes : classer événement, sélectionner action bornée ou attendre.
- L1 décision : prévoir transition, estimer valeur/incertitude/coût.
- L2 organisation : produire un DAG de rôles/capacités, sélection d'experts et allocation; masques selon permissions et ressources.
- L3 stratégie : hiérarchie de sous-objectifs et horizons, révision lorsque l'état change.
MoD (Mixture of Depths) = profondeur adaptative par événement ou token latent; MoE = spécialisation neuronale; MoA = sélection d'agents/outils. Trois mécanismes distincts. Commencer par sorties intermédiaires 2/4/8 blocs avec supervision à chaque sortie; mesurer l'erreur de décision avant d'ajouter MoE. Baseline fixe obligatoire. Les actions sont des catégories/paramètres typés via têtes de politique; génération textuelle optionnelle uniquement lorsque l'action le requiert.

## AMADEUS Nano
Configurations de départ 4×128, 8×256 et 20×512 (blocs × dimension), estimation dense 12 L d² hors embeddings, encoders et têtes : ~0.79M, 6.29M et 62.91M. FP32 des blocs seuls ~3.1, 25.2 et 251.7 MB; entraînement = poids + gradients + états optimiseur + activations, mesurer réellement. La dernière configuration est une variante expérimentale, pas un engagement matériel.
Entrées v0 : graphe typé d'un Toy World, événements, objectif, contraintes, coûts. Têtes : opcode, cible autorisée, paramètres structurés, valeur, risque, profondeur/arrêt, prédiction latente. Sorties invalides rejetées avant effet.
Entrées suivantes : texte multilingue, vision UI, audio, synchronisation temporelle. Prévoir tests avec modalités manquantes, contradictoires, bruitées, faux texte d'interface et instructions injectées. Ne jamais convertir une observation en permission.

## Critères
Mesurer nombre de paramètres réels, mémoire maximale, latence p50/p95, énergie si instrumentée, coût et qualité par mission. Comparer fixe/adaptatif, avec/sans prédiction, MoE/MoA sous budget égal. Le prototype ne prouve pas une intelligence générale ni une multimodalité native complète. Livrables : modèle et config reproductibles, scripts entraînement/évaluation, model card, manifeste poids SHA-256 et licences, résultats ablation sur holdout.

## Extension AMD-S06 — décisions calibrées
Voir [Calibrated System One](06_CALIBRATED_SYSTEM_ONE.md). Les tailles Transformer ci-dessus sont des estimations initiales; les modèles NumPy réalisés comptent 135046 et 1057542 paramètres. Calibration, abstention et scores de décision distincts de la permission runtime et de JEPA.
