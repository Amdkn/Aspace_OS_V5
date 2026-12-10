---
type: ADR
title: ADR-007 — AMADEUS = Néo + Morpheus ; NCM abandonné ; Trinity reste dans Fugu ; pas de Matrix
description: Décision du propriétaire (2026-12-10) sur le périmètre d'AMADEUS après la séparation des paradigmes.
tags: [v5, adr, amadeus, neo, morpheus, jepa, ssm, fugu, trinity]
generated: { by: agent/claude-code, at: 2026-12-10T10:00:00-05:00 }
status: accepted
---

# ADR-007 — AMADEUS = Néo + Morpheus

Décision de `human:amdkn`, 2026-12-10.

## Décisions

- **D1 — NCM (Next-Concept Modeling) abandonné.** Le moteur « Trinity NCM » n'est pas développé : présenté comme « tueur de LLM », il ne sert pas l'inversion de paradigme visée.
- **D2 — Trinity reste dans Fugu.** « Trinity » désigne uniquement le coordinateur de la lignée Sakana Fugu (rôles penseur / exécutant / vérificateur), intégré nativement dans chaque moteur. Ce n'est pas un moteur à part.
- **D3 — Pas d'Amadeus Matrix.** Aucune couche passerelle ni quatrième espace.
- **D4 — Deux moteurs à développer :**
  - **Néo** — exécution à état persistant (SSM), déterministe d'abord : règles compilées à zéro jeton, oracles déterministes, reçus vérifiables ; Fugu natif sur l'état du moteur.
  - **Morpheus** — modèle monde JEPA non génératif : prédit l'état latent suivant avant d'agir ; Fugu natif sur l'état latent ; entraîné uniquement sur données Or/Vérifiées (traces d'agents en quarantaine).

## Conséquences

- La charte de données Or / Vérifié / Quarantaine s'applique à Morpheus ; la source Or existante est WP-B (séances Oracle, cadence alternée).
- L'essai `wp_e_jepa_world` (branche `claude/amadeus-jepa-colab`, échec mesuré, entraîné sur traces d'agents WP-A) n'est pas une base pour Morpheus.
- Interface commune des deux moteurs : API compatible OpenAI (`/v1/models`, `/v1/chat/completions` avec outils, `/v1/embeddings`), conformément à ADR-006.
