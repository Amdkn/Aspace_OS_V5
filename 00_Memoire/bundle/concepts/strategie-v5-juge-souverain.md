---
type: Strategy
title: Stratégie V5 — Le Juge Souverain (System 1 Amadeus × Life OS × Business OS)
description: Thèse stratégique pour continuer A'Space OS V5 : encoder le jugement de A0 dans un System 1 souverain (Amadeus) qui trie le flux des 3 OS ; continuité Amadeus-nano ; accès machine souverain.
tags: [v5, strategie, amadeus, system-one, jev, 12wy, ikigai, life-os, business-os, tech-os, solarpunk, souverainete]
generated: { by: agent/claude-code, at: 2026-12-06T12:00:00-05:00 }
status: proposed
---

# Stratégie V5 — Le Juge Souverain

Statut : **PROPOSÉ**. La vision appartient à `human:amdkn` ; ce document propose la stratégie qui la sert. Ratification A0 requise.

## 1. Diagnostic : la pièce manquante est la même dans les trois couches

A'Space a résolu la question **« comment structurer »** : 3 OS, 578 holons, 6 frameworks × 8 domaines, 4 piliers Ikigai × 5 horizons (1, 3, 10, 30, 90 ans). Il n'a pas encore résolu **« qui décide de ce qui compte d'abord »**. Indices relevés dans le dépôt et le Drive (2026-12-06) :

| Couche | Indice | Source |
|---|---|---|
| L1 Life OS | Cycle 12WY Curie du 12 oct. 2026 au 3 janv. 2027 (semaine 9/12) : **Vision Pike et Plan Una encore à remplir** | CANON Life OS 2026 (Drive) |
| L1 Life OS | 43 profils A1/A2/A3 documentaires, aucun certifié opérationnel | CANON Life OS 2026 |
| Registres | 5 des 6 workflows catalogués `NOT_OPERATIONAL` | Idx000 Registre fédéré |
| L0 Tech OS | Des centaines de commits de pulse pour une poignée de fusions de fond (avant ADR-005) | `git log` master |
| LD08 Amadeus | Le modèle atteint le niveau de son oracle, qui est écrit à la main, et pas au-delà | branches `research/amadeus-nano-*` |
| Mémoire | « 44 specs empilées, 221 échecs de distillation » | ZORA Wheel Homeostasis (Drive) |

**Lecture stratégique** : sans fonction objectif explicite de A0, les holons ne peuvent pas simplifier, faute de critère pour savoir quoi éliminer. Les agents produisent alors des specs, des pulses et des registres. C'est de la tactique sans stratégie. Le premier invariant Zora, « A0 n'est jamais l'opérateur », exige que **le jugement de A0 soit encodé**, pas répété à chaque tour.

## 2. Thèse

> **Le jugement de A0 est la ressource rare. V5 le compile en un System 1 souverain, calibré et quasi gratuit (Amadeus), qui trie le flux des 3 OS. Les LLM (System 2) n'interviennent que quand Amadeus s'abstient, et A0 seulement pour les choix irréductibles.**

C'est la thèse Jev (System 1 typé, calibré, à coût quasi nul), appliquée à une vie et à une organisation plutôt qu'à un produit. Elle est Solarpunk par construction : CPU local, 135 k paramètres, aucune rente cloud (veto S1-RICK respecté).

```mermaid
flowchart TD
  A0[A0 · décisions irréductibles<br/>Vision Pike · arbitrages Zora] -->|labels de jugement| DS[(Dataset de jugement<br/>DecisionQuery typées)]
  F[Flux des 3 OS<br/>tickets · PR · CI · tâches GTD · revenus LD01] --> AM{Amadeus System 1<br/>calibré · local}
  DS --> AM
  AM -->|confiant| H[Holon propriétaire<br/>Doctor · A2 · B2/B3]
  AM -->|abstention| S2[System 2 · LLM<br/>Claude · Gemini · DeepSeek]
  S2 -->|cas inédit| A0
  H --> R[Gate Rick · preuve R10 · read-back Morty]
  S2 --> R
  R -->|résultat observé| DS
```

## 3. Rôle de chaque couche dans la boucle

| Couche | Ce qu'elle fournit à Amadeus | Ce qu'elle reçoit |
|---|---|---|
| **L1 Life OS** (A1 Beth/Morty, A2, A3) | La **récompense** : Vision Pike (3 objectifs), Ikigai 4 piliers × 5 horizons, uplink dominical Zora (quel LD reçoit l'attention) | Un tri hebdomadaire proposé ; DEAL « Eliminate » appliqué aux micro-tâches |
| **L2 Areas / Business OS** (B1..I1, LD01 en tête) | Les **résultats mesurables** : revenus OMK et Marketplace, clients, délais | Le routage des opportunités vers B2/B3 |
| **L0 Tech OS** (Rick, Doctors, Compagnons) | Les **trajectoires de mission** : PR, checks, pulses, reçus R10 | Un tri des tickets ; Rick reste le gate déterministe, jamais remplacé par un score |

## 4. Continuité d'Amadeus-nano

### État mesuré (branches `research/amadeus-nano-*`, 2026-12-04)
- `amadeus_nano_4x128` : 4 blocs résiduels de largeur 128, **135 046 paramètres**, NumPy CPU, imitation de l'oracle Toy World (1 197 exemples, 12 époques).
- Test gelé (48 missions de largeur inédite, 8 familles de pannes) : **48/48, 45/48, 47/48** sur 3 seeds. Tous les échecs tombent dans la famille `concurrency`.
- Garde de version + rafraîchissement : 108/108 sur de nouvelles horloges (18 sauvetages, 0 régression).
- Holdout composite : 144/144 COMMITTED, coût identique à l'oracle, 0 faux succès, 0 effet interdit.
- Challenger 8×256 (1 057 542 paramètres) : **0 sauvetage, 0 régression** face au 4×128.
- Shadow : 2 403 propositions, **0 dispatch**. Les 8 sondes adverses sont toutes rejetées (autorité forgée, état périmé, capacité refusée, budget…).
- Poids SafeTensors gelés par SHA-256, rejeu hors ligne sans réseau.

### Leçon stratégique
L'égalité 8×256 = 4×128 montre que **la capacité n'est pas le goulot**. Le plafond est l'oracle. Le prochain saut viendra des données et d'un meilleur oracle, pas d'un plus gros modèle. Cela confirme la sobriété : on reste en CPU.

### Lots proposés
| Lot | Contenu | Gate |
|---|---|---|
| **WP-A Factory World** | Convertir l'histoire réelle de V5 en trajectoires de mission : PR #1 à #91, checks CI, journal Workgraph (≈1 400 lignes déjà étiquetées AVANCEMENT/SAISINE). Le bruit des pulses devient un dataset. | Rejeu déterministe, splits gelés par SHA |
| **WP-B Oracle A0** | Capture hebdomadaire de 10 minutes pendant l'uplink Zora : environ 10 questions typées (choix de LD, de projet, éliminer ou garder). Ce sont les labels or ; l'instrument `decision_eval.mjs` existe déjà (WP02-S1A). | Brier, ECE, courbe risque/couverture |
| **WP-C Shadow live** | Amadeus propose une action pour chaque nouvel événement Factory, en observation seule ; on mesure l'accord avec ce qui s'est réellement passé et la qualité de l'abstention. | G2 inchangé, 0 dispatch avant ratification |
| **WP-D Consolidation** | Fusionner les 3 branches nano (chacune ≈26 commits d'avance, 554 de retard) en une PR. Publier sur Hugging Face la fiche avec les reçus (SHA gelés, résultats négatifs inclus). | Tests WP01 verts sur master |

## 5. Cadence 12WY
- **Semaines 10 à 12 du cycle en cours (jusqu'au 3 janv. 2027)** : remplir la Vision Pike et le Plan Una (c'est l'oracle A0), puis exécuter WP-D et WP-A.
- **Cycle de janvier 2027** : WP-B et WP-C en parallèle, avec LD01 (OMK / Marketplace) comme premier domaine où les décisions ont un résultat mesurable.
- Pendant ce temps, pas de nouvelle couche d'orchestration (ADR-005 §4).

## 6. Accès machine souverain (Amd-PC)
- La **Machine Fabric souveraine** existe : runtime V3 + pont V5 (`aspace-sovereign-dc`, PR #64/#67) et service WSL RigInfinity persistant (PR #65/#68). Elle écoute **en loopback uniquement**, par conception.
- **Voie sans quota DC, recommandée** : Remote Control de l'application Claude desktop sur Amd-PC, en partageant le dossier V5. Une session cloud Claude Code peut alors travailler sur la machine.
- **Voie Fabric directe** : exposer le pont à une session cloud demande un tunnel privé (Tailscale : service présent, CLI absente selon PR #65). C'est une décision de sécurité A0.
- Le Desktop Commander hébergé n'est pas utilisé par défaut, pour ne pas consommer ses quotas.

## 7. Ce que cette stratégie élimine (DEAL · Eliminate)
- Les specs, registres et pulses qui ne produisent ni décision étiquetée ni résultat mesuré.
- L'ajout de holons, de mondes 3D ou de harness avant que la boucle de jugement tourne en shadow.
