# AMD-S05 — Dark Factory Benchmark et plan de réalisation

## Comparaisons scientifiques
A : LLM outillé avec persistance identique (baseline conversationnelle équitable); B : orchestration apprise inspirée Fugu; C : world model + planificateur; D : AMADEUS action/state model. Ajouter solveur oracle, politique aléatoire et règles déterministes comme contrôles. Même environnement, mêmes capacités, contraintes, budgets, observation, juge et splits; annoncer versions, seeds, ressources, budgets et métriques avant le test. Modèles propriétaires facultatifs et seulement via accès autorisé; aucun besoin pour le premier benchmark. Comparaisons de performance avec intervalles de confiance appariés, au moins 3 seeds d'entraînement, au moins 100 épisodes holdout par famille lorsque réalisable; rapporter échecs et coûts. Les seuils ci-dessous sont critères expérimentaux initiaux, non acquis.

## Gates de réalisation
G0 — vérité runtime : une inférence véritable via une source autorisée, faux fallback refusé, indisponibilité détectée, aucune réussite simulée. V5 existant non déclaré réparé par cette spec.
G1 — Toy World : oracle reproductible, 8 familles de pannes, séparation train/holdout, zéro effet extérieur, replay déterministe. 100% tests d'invariants et transitions.

**Reprise G1 (ouvert).** L’[oracle rejoue 64 cas](https://github.com/Amdkn/Aspace_OS_V5/commit/9123b1d609d8eac34a9e579d0523cb17223a233b) sur deux topologies et quatre combinaisons au sein de cette matrice. Ce reçu n’établit pas la couverture des huit familles. L’[audit d’isolement](https://github.com/Amdkn/Aspace_OS_V5/commit/cb4c99f96bd42374ec79af3f4da76eefa342378d) détecte les recouvrements exacts entre entraînement et validation ; il ne constitue pas un nouveau holdout. Pour la clôture, relier un holdout indépendant et la preuve des invariants pour les huit familles au registre. Aucun autre gate n’est promu.
G2 — Nano : architecture originale 4×128 puis 8×256, entraînement initialisé aléatoirement, comparaison contrôles; objectif provisoire >=90% missions holdout simples et zéro faux succès/effet interdit sur suite de sécurité. Comparer 20×512 uniquement si budget mémoire/temps justifié; pas de promotion sur métrique d'entraînement.
G3 — MPU : exécution réelle dans sandbox, idempotence, crash/reprise, effets vérifiés; zéro doublon et zéro clôture fictive dans cas adversariaux testés. Réutiliser Cordis/Agent Zero avec versions et contrats inspectés.
G4 — prédiction : gain statistiquement interprétable par rapport à baseline sans planification, calibration et coût mesuré; sinon conserver résultat négatif et réviser hypothèse.
G5 — orchestration adaptative : comparer profondeur fixe et adaptative, MoE/MoA, équipes apprises vs fixes; démontrer bénéfice coût/qualité, pas simple ajout d'agents.
G6 — multimodal/multilingue : images, audio, texte et événements; mesurer cohérence des décisions, langues tenues à l'écart, modalités manquantes; aucun accès implicite.
G7 — RSI : deux générations challenger évaluées, au moins une amélioration reproductible sans régression sur holdout et sécurité; rollback démontré. Pas de boucle d'auto-approbation.
G8 — Dark Factory : mission logicielle réelle dans un dépôt de test isolé; interruption imposée, reprise sans relance humaine, livraison vérifiée; mesurer heures de supervision et DEAL Net, coût/mission, latence et valeur. Extension à V5 réel seulement après validation.
G9 — produit : model card, paquet reproductible, contrôle licences et sécurité, benchmark public expurgé, interface intégrable à Marketplace; décision de diffusion et licence par A0.

## Lots et dépendances
AMD-WP00 : réparer vérité d'inférence V5 (G0), en parallèle avec WP01 sans bloquer recherche synthétique. WP01 : Toy World et oracle. WP02 : modèle Nano. WP03 : MPU durable et ports Cordis/Agent Zero. WP04 : world model/Wargame. WP05 : profondeur et équipe adaptative. WP06 : Omni multilingue. WP07 : RSI. WP08 : Dark Factory réelle isolée. WP09 : publication/produit. Dépendances détaillées dans workgraph.json; état initial OPEN, aucune échéance ou ressource fictive. Les lots ne sont pas des agents lancés.

## Critères principaux
Taux d'objectifs vérifiés, faux succès, actions interdites (cible zéro dans tests), reprise et duplication, coût par succès, supervision, généralisation. Mesurer DEAL Net = temps humain comparable sans système - temps humain d'exécution - administration (catégories disjointes). Rapporter résultats négatifs, variance, couverture et limites; aucune extrapolation vers une superintelligence démontrée.
