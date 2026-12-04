# AMADEUS — Mission Foundation Model

Programme LD08 / Georgiou — A’Space OS V5, 2026-12-02.
État : RESEARCH_SPEC; mandat de lancement donné par A0, hypothèses non démontrées. Aucun modèle entraîné, aucune preuve d'autonomie opérationnelle revendiquée.

## Mandat
Sortir du paradigme conversationnel : construire une architecture neuronale dont l'objet d'optimisation est une mission autorisée, vérifiable et durable, non une réponse à un prompt. Il ne s'agit ni de fusionner les poids LFM/Needle/GLiNER ni d'ajouter un harness à ces modèles. Le langage est une modalité, non le centre obligatoire du calcul. Le nom AMADEUS (Autonomous Multimodal Adaptive Dark-factory Evolutionary Unified System) et Mission Foundation Model (MFM) sont des désignations de recherche, pas des termes scientifiques établis.

## Plan des spécifications
| ID | Contrat | Document | Dépendances |
|---|---|---|---|
| AMD-S01 | Représentation neuronale et calcul adaptatif | [Architecture](01_NEURAL_ARCHITECTURE.md) | aucune |
| AMD-S02 | MPU, runtime et exécution durable | [Mission runtime](02_MISSION_RUNTIME.md) | S01 |
| AMD-S03 | Prédiction et Wargame | [World model](03_PREDICTIVE_WARGAME.md) | S01, S02 |
| AMD-S04 | Entraînement et RSI | [Learning](04_RECURSIVE_LEARNING.md) | S01–S03 |
| AMD-S05 | Benchmarks, gates et feuille de route | [Validation](05_BENCHMARK_AND_ROADMAP.md) | S01–S04 |
| AMD-S06 | Jugement typé et calibration (Jev/Jeff) | [System One](06_CALIBRATED_SYSTEM_ONE.md) | S01, S02, S04, S05 |
| AMD-REG | Registre exécutable des lots | [JSON](workgraph.json) | S01–S05 |

## Frontières
V5 reste le méta-projet, LD08 le programme de R&D; LD01 Marketplace pourra exploiter les capacités ultérieurement sous contrat, sans accès aux données privées. Pas de V6, pas de nouvelle stack Umbrel, pas de duplication du registre Factory ni du Shared Brain. Cordis et Agent Zero sont des cibles d'intégration vérifiable, non des fonctions supposées déjà opérationnelles. Le programme n'autorise aucune modification autonome des droits, du juge, des critères de réussite, ni des politiques de sécurité. Aucun achat de GPU ou transfert de données privées.

## Références de départ
- Sakana Fugu (https://sakana.ai/fugu/) : organisation apprise; évaluer précisément la transposition de la collaboration de modèles vers l'orchestration de missions.
- Inspiration LFM Omni : perception multimodale; Needle 3 : profondeur utilisable variable; GLiNER 2.5 Multi : représentation/extraction structurée multilingue. Vérifier versions, licences et publications avant toute réutilisation de code, poids ou données; ces systèmes sont des inspirations, pas des dépendances obligatoires.
- JEPA/H-JEPA : prédiction latente et horizons hiérarchiques; Dreamer : apprentissage de politiques via modèle du monde; Nested Learning : adaptation à fréquences multiples; Darwin Gödel Machine : sélection de variantes expérimentales. Les gains sur la Dark Factory sont à démontrer.
- V5 : [Fugu](../../../00_Memoire/bundle/concepts/sakana-fugu-inference.md), [Wargame](../../../01_Forkable/FKB00_Runtime/02_PredictiveWargame_MachineLearning/model-manifest.json), [RSI](../../../01_Forkable/FKB00_Runtime/05_Recursive_RSI/README.md), [contrat universel](../../../AGENTS.md).
- Baseline Git inspectée : 114592b1290efd6174a9f39f58e01abda281c687. Les références internes sont des déclarations de dépôt, non des tests d'exécution.

## Non négociables
Un objectif persiste au-delà d'une session; un résultat n'est validé que par preuve externe; aucun fallback simulé n'est une inférence; aucun agent n'est réputé actif parce qu'un manifeste existe. Une hypothèse n'est jamais promue sans comparaison reproductible. Les spécifications ne déclarent pas F1 ou F8 clôturées. Le premier modèle expérimental est entraîné sur des trajectoires de missions, pas sur des dialogues. La généralisation multimodale et multilingue demeure dans le scope intégral; son activation est progressive et conditionnée aux preuves.

## Extension 2026-12-04
Jev (jugement typé) est distinct de JEPA (prédiction), Fugu (orchestration) et Rick (autorité). Voir AMD-S06. L'état initial RESEARCH_SPEC ci-dessus est historique; les reçus Nano sont référencés dans S06 sans promotion automatique.
