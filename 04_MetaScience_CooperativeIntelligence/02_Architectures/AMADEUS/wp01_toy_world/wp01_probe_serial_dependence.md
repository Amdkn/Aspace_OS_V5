# WP01 — Fenêtre de réarmement sous observations groupées

**Calcul de sensibilité, pas un rejeu Toy World ni une mesure de taux réel.** La [politique figée](https://github.com/Amdkn/Aspace_OS_V5/commit/56d9f0ead9779a16a5705ef0c9214fc10a6613fc) se réarme si au plus deux des huit dernières sondes cohérentes au calendrier sont en conflit. Une sonde est une tentative sélectionnée, pas une mission.

Stress analytique : le régime ne se rétablit jamais. Les conflits par sonde ont la même probabilité marginale stationnaire `p = 0.8` dans chaque colonne ; seule leur dépendance sérielle varie. Pour le prochain conflit, conditionnellement au précédent bit `b`, poser `P(1|b) = (1-r) p + r b`. `r` est ici l'autocorrélation au premier retard, choisie pour l'expérience et non ajustée aux données.

## Probabilité d'au moins un réarmement injustifié

| Sondes après déclenchement du frein | Indépendantes | r = 0,25 | r = 0,50 | r = 0,75 |
|---:|---:|---:|---:|---:|
| 8 | 0.123% | 1.100% | 3.999% | 10.000% |
| 16 | 0.636% | 4.045% | 11.066% | 20.625% |
| 32 | 1.640% | 9.652% | 23.817% | 38.663% |
| 64 | 3.618% | 19.900% | 44.094% | 63.371% |
| 128 | 7.455% | 37.041% | 69.893% | 86.937% |

Après 32 sondes : **1,64 % → 23,82 %** avec `r = 0.50`, à marginale constante. Le nombre de conflits sur huit sondes n'est donc pas à lui seul une preuve robuste de changement de régime.

### Reproduction

1. Initialiser la masse vivante à 1, tirer le premier bit selon Bernoulli(p).
2. Pour chaque sonde et chaque historique survivant, distribuer la masse aux deux bits selon la transition ci-dessus. Dès la huitième, absorber une branche si la fenêtre de huit contient au plus deux 1 ; sinon ne garder que les sept derniers bits pour l'étape suivante.
3. Somme finale des masses absorbées. Ne pas multiplier les probabilités des fenêtres comme si elles étaient indépendantes.
4. Vérifié : masse totale conservée à chaque horizon ci-dessus ; première fenêtre indépendante recoupée par la CDF binomiale ; toutes les séquences de 16 bits (65 536) énumérées pour chacune des quatre colonnes, accord avec la récurrence à moins de `1e-12`.

**Décision expérimentale :** maintenir le repli permanent par défaut. Mettre au prochain test hors-échantillon des épisodes corrélés et des interruptions courtes de dérive persistante, avec un coût de faux réarmement pour départager les politiques. Aucun changement du seuil, des poids ni du runtime.
