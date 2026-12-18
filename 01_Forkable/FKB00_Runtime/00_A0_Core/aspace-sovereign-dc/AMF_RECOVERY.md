# Reprise du connecteur AMF sous Windows

La tâche **ASpace AMF Recovery** appartient à l'utilisateur Windows connecté. Elle démarre à l'ouverture de sa session, au niveau de privilège limité. Un déclenchement toutes les minutes récupère le superviseur si celui-ci s'arrête. Windows ignore les démarrages concurrents. Un verrou local empêche également deux superviseurs actifs.

## Installation existante

Ce module suppose une installation V3 fonctionnelle, un client de tunnel OpenAI déjà configuré et des clés et une base OAuth existantes dans `%USERPROFILE%\.aspace\dc`. Conserver le répertoire de déploiement sur disque et utiliser le même Python que pour les services. Le fichier `requirements-recovery.txt` indique les versions vérifiées pour la reprise. Le superviseur est distinct du pont stdio.

Dans le répertoire du module déployé, exécuter les tests puis installer la tâche.

```powershell
python -m unittest discover -s . -p "test_*.py"
.\manage_amf_recovery.ps1 -Action Install
.\manage_amf_recovery.ps1 -Action Status
```

Un port occupé par un autre programme produit un conflit. Identifier le propriétaire avant toute intervention. Attendre un rapport récent avec `local_ready=true`, puis vérifier dans ChatGPT les outils `amf_health`, `amf_presence`, une lecture typée et un reçu connu. Une réponse HTTP seule ne démontre pas cette connexion.

Après vérification, `.\manage_amf_recovery.ps1 -Action Commit` retire les trois anciennes entrées de lancement reconnues du relais, des outils et du tunnel. Une copie des commandes se trouve dans `run\amf-previous-launchers.json`. L'installation conserve les entrées du noyau V3 et de DC Remote.

## Pannes et diagnostic

- Le noyau V3 reste propriétaire de ses cinq services. Le superviseur attend 45 secondes au premier lancement avant de tenter `dc.ps1 start` si le noyau manque. Il contrôle le manifeste et les processus en écoute. Une pile orpheline ou un conflit exige une vérification avant de reprendre la main.
- Le superviseur vérifie les outils sur 54302, le relais sur 54300 et le tunnel sur 54301. Les trois écoutent sur la boucle locale. Une erreur répétée de la sonde peut entraîner le remplacement du processus identifié. Le délai de nouvelle tentative après une panne augmente jusqu'à deux minutes. Un service sain depuis une minute réinitialise ce délai.
- La tâche contrôle l'état toutes les 12 secondes en régime établi et toutes les 5 secondes en récupération, hors durée des sondes. Consulter l'horodatage de `run\amf-recovery.json` et le journal rotatif `logs\amf-recovery.log`. Un ancien instantané peut persister après un arrêt. Une requête de démarrage ignorée pendant que la tâche tourne peut laisser un code de dernière exécution non nul. Vérifier la fraîcheur du rapport et les processus.
- Les requêtes MCP utilisent un transport HTTP sans état de session côté façade. La passerelle se redécouvre par le manifeste. La reprise ne rejoue aucune commande métier. Consulter le reçu avant de réémettre une opération au résultat incertain.
- Les sessions existantes gardent leurs règles de renouvellement et leurs droits. Pour un **nouveau** consentement, vérifier le client, l'adresse de retour et les droits, puis obtenir le code temporaire dans un terminal local avec `python .\sovereign_dc_relay.py --owner-code`. Il expire après cinq minutes ou un usage. Le saisir uniquement sur le formulaire légitime. Aucun code n'est requis pour un simple redémarrage avec une session valide. Si le fournisseur a révoqué l'accès, reconnecter le compte.

## Maintenance

`-Action Pause` suspend les réparations. `-Action Resume` les réactive. `-Action Disable` arrête et désactive la tâche. Vérifier à part les processus enfants qui seraient encore actifs. Les commandes se lancent avec `.\manage_amf_recovery.ps1` dans le répertoire installé. `-Action RestoreLaunchers` permet un retour explicite aux entrées sauvegardées après désactivation. Vérifier la sécurité de l'ancien relais avant ce retour, en particulier si un proxy public existe.

## Preuves du 17 décembre 2026, heure de New York

| Épreuve sur la machine | Observation |
|---|---|
| Arrêt des trois services de connexion à 20 h 48 min 37 s | Trois nouveaux processus, disponibilité locale à 20 h 48 min 56,7 s, puis lecture depuis ChatGPT |
| Arrêt du superviseur à 20 h 50 min 37 s | Reprise à 20 h 50 min 56 s, mêmes trois processus |
| Arrêt de toute la pile AMF à 20 h 51 min 34 s, noyau compris | Zéro écoute des trois ports, manifeste absent, nouveau superviseur à 20 h 51 min 56 s, nouvelle passerelle et état local sain à 20 h 53 min 11 s |
| Après la reprise complète | Présence observée depuis ChatGPT à 20 h 53 min 20 s, lecture d'un fichier et deux reçus persistants de même empreinte, aucune session orpheline signalée |
| Accès local de contrôle | MCP sans authentification refusé avec HTTP 401. Requête simulant un proxy vers le tableau de bord refusée avec HTTP 403 |
| Installation répétée | Une tâche, mêmes PID et sauvegarde inchangée |

Ces délais mesurent un essai. L'ouverture d'une nouvelle session après un redémarrage physique de Windows, une panne du fournisseur et une révocation OAuth restent des situations distinctes. Le test complet s'est déroulé dans la session Windows ouverte.
