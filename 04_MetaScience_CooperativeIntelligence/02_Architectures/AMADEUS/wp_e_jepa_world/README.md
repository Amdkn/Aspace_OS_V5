# AMADEUS WP-E — JEPA world model v0 (ÉCHEC, non fusionnable)

État au 2026-12-08 : **ne fonctionne pas**. Exactitude holdout `pulse_next` 1,5–3 % contre 95,7 % pour la baseline Markov-1 (Brier ≈ 1,80 contre 0,050). `results_cpu.json` garde la mesure.

Constaté : 99 % sur train, quasi 0 % sur holdout. Première cause trouvée et corrigée (compteur cumulatif `prior_prs`, entrées non bornées) ; insuffisante. Cause restante non diagnostiquée.

Conservé comme trace d'expérience. Suite décidée par le propriétaire (cadre E-Myth : spécification + tests par Claude, exécution Colab / session locale).
