# AMD-S02 — Mission Processing Unit et Dark Factory

## Contrat MPU
Machine virtuelle logicielle typée, pas un accélérateur matériel revendiqué. Opérations OBSERVE, PREDICT, DECOMPOSE, ALLOCATE, SPAWN, DELEGATE, SIMULATE, EXECUTE, VERIFY, REPAIR, CHECKPOINT, RESUME, LEARN, COMMIT. Chaque commande transporte mission_id, request_id idempotent, actor_id, capability_id, expected_state_version, budget, arguments validés, provenance et deadline éventuelle. Le runtime renvoie observation réelle, statut, coût et reçu vérifiable; aucune réussite implicite sur un HTTP 200.

MissionContract : objective_id, état initial, prédicats d'acceptation indépendants, périmètre, capacités autorisées, budget computation/temps/argent, risque, dépendances, propriétaire et politique d'escalade. États QUEUED/RUNNING/VERIFYING/REPAIRING/WAITING_EVENT/BLOCKED_AUTH/BLOCKED_HUMAN/FAILED/COMMITTED/CANCELLED. COMMITTED exige preuve externe, version du contrat, vérification de l'effet et jugement indépendant. Un obstacle ordinaire reste en reprise bornée avec backoff; une interdiction, révocation, limite de budget ou intervention humaine légitime n'est pas un échec moral ni une raison de contourner. Pas de retry infini.

## Ports existants à adapter
- Cordis : événements typés et routage, registre des capacités; confirmer API et versions, éviter une deuxième boucle maîtresse.
- Agent Zero : outils et exécution réelle, contrats de sortie; commencer par sandbox de fichiers, aucun accès production.
- RigInfinity/OpenRig : cycle de vie et isolation; vérifier réalité worktree et nettoyage. Préserver le runtime maître.
- Automaton : leases et budgets, non permission de dépenser librement.
- Factory V5 : intake, workgraph, SQLite, requestId, writerLock, reprise; réutiliser le contrat AGENTS.md, pas une nouvelle base de vérité.
- Elephant-Goldfish/Shared Brain : épisodes et mémoire durable, références de preuve; distinguer fait, prédiction, hypothèse.
- Rick/System One : juge externe, politique non modifiable par l'agent; R10 et preuves déterministes.

## Résilience et sécurité
Avant effet : intent durable + scope + précondition; après effet : lire destination et enregistrer receipt. Après crash, réconcilier l'effet avant rejeu. Verrou writer par worktree, baux expirables avec fencing, déduplication des événements, annulation propagée, revue des permissions au réveil. Fail closed pour fournisseur absent, timeout, réponse vide, version obsolète ou preuve falsifiée. Ne pas introduire de fournisseur cloud pour contourner une restriction d'accès.
Interfaces adaptateurs à vérifier dans les dépôts avant code; pas d'affirmation que les ports sont opérationnels. Tests : kill/restart entre intent et effect, replay du même request_id, lease expiré, événement doublon, outil interdit, objectif modifié, panne d'inférence, fausse preuve, arrêt humain. Démontrer une mission réelle sans prompt de relance, avec reçu final et récupération après interruption.
