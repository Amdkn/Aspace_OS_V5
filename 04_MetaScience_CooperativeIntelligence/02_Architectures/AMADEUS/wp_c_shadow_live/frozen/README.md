# AMADEUS — Référence gelée pour WP-C

Ce checkpoint est le challenger historique WP-A2 Nano 2×32 seed 17. Ce n’est pas le Nano 4×128 d’AMADEUS, ni une nouvelle politique de mission.

Le répertoire weights contient un cache NPZ de tenseurs sans pickle, au format natif de WP-C. Ne renommez pas le fichier. Dans le code WP-C du commit e5ae2604d107d77e05826c974651688f49551f95, pointez --cache-dir sur ce répertoire. Pour vérifier sans entraînement, placez export_frozen_checkpoint.py à côté de shadow.py et exécutez python export_frozen_checkpoint.py --verify-only <répertoire-weights>. Le script bloque le réseau et l’entraînement en mode de vérification.

Voir verification.json pour les deux empreintes SHA-256, build.json pour l’environnement, et replay.json pour le résultat du rejeu de l’archive GitHub Actions 47720851100. L’archive d’événements n’est pas incluse. Aucune configuration CI n’a été modifiée et aucun modèle n’a été promu.
