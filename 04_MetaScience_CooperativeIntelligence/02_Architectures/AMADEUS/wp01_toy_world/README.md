# AMD-WP01 — Toy World et oracle (gate G1)

Environnement synthetique deterministe pour AMADEUS (AMD-S03). Aucun effet
exterieur : l'etat vit entierement en memoire. Une mission n'est COMMITTED
que si chaque tache est verifiee par une preuve (`verify` sur un etat
reellement DONE) ; une fausse reussite rapportee ne cloture jamais rien.

## Contenu

- `toy_world.py` — environnement (`reset(family, seed)`, `step(action)`),
  oracle deterministe, enregistrement d'episodes versionnes (schema AMD-S04),
  `replay()` exact par empreinte SHA-256 de trajectoire.
- `dataset.py` — generation des episodes (oracle + politique aleatoire),
  splits disjoints par plages de seeds (train 0-69, validation 70-84,
  test 85-99), deduplication par empreinte, manifeste SHA-256.
- `test_toy_world.py` — suite de tests G1 (11 tests).
- `data/manifest.json` — manifeste du dataset genere (384 episodes).
  Les fichiers JSONL sont regenerables a l'identique : `python3 dataset.py`
  reproduit les memes SHA-256.

## Familles de pannes (8)

service_unavailable, contradiction, orphan_task, cyclic_dependency,
concurrency, interruption, false_success, budget_limit.

Actions typees : repair, wait, reassign, test, verify. Masque
d'autorisation par capacites ; budget borne ; aucun retry infini
(60 pas maximum).

## Preuves G1 (2026-12-03)

Commandes :

```sh
python3 -m unittest test_toy_world -v   # 11 tests, OK
python3 dataset.py                      # 384 episodes, manifeste SHA-256
```

Resultats :

- Oracle : 160/160 episodes COMMITTED (8 familles x 20 seeds), actions
  toutes autorisees ; famille budget_limit : cout oracle <= 24.
- Determinisme : meme (famille, seed, politique) -> meme empreinte ;
  replay exact sur les 8 familles.
- Invariants (politique aleatoire, 8 familles x 10 seeds) : budget jamais
  negatif, COMMITTED implique toutes les taches verifiees, terminaison
  toujours COMMITTED ou FAILED.
- Action non autorisee ou inconnue : aucun changement d'etat (hash identique).
- Fausse reussite : une politique qui repare sans jamais verifier
  n'atteint jamais COMMITTED.
- Splits disjoints par construction ; empreintes du manifeste verifiees
  par les tests ; replay depuis les fichiers JSONL exact.

Limites : preuve synthetique uniquement. Aucune capacite reelle,
aucune generalisation, aucun modele entraine n'est revendique ici.
La suite est AMD-WP02 (AMADEUS Nano, gate G2), qui consomme ce dataset.
