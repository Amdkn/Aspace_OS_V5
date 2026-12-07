---
type: ADR
title: ADR-006 — Harnais > Modèle : routage multi-paliers, secours technique, mémoire portable
description: Réponse d'architecture au risque de bridage, de verrouillage et de hausse du coût des modèles fermés (source Octogone Tech / Scanderia du 2026-12-07, recoupée).
tags: [v5, adr, souverainete, multi-provider, harnais, amadeus, rag, open-weight]
generated: { by: agent/claude-code, at: 2026-12-07T10:00:00-05:00 }
status: accepted
---

# ADR-006 — Harnais > Modèle

## Contexte

Source : « Peut-on ENCORE faire confiance à Claude et ChatGPT ? » — Octogone Tech, chaîne Scanderia (Idriss Aberkane, Philippe Bellassen), 2026-12-07. Recoupée avec les recherches de la session du 2026-12-06/07 (voir [[handoff-session-locale-2026-12-07]]).

| Affirmation | Statut |
|---|---|
| Introduction en bourse d'Anthropic (nov. 2026), valorisation > 1 000 Md$, Amazon premier actionnaire | **Vérifié** (Fortune, Forbes, Motley Fool) — la vidéo dit ~1 600 Md$, les sources de l'introduction disent ~1 400–1 500 Md$ |
| AWS publie Ergo, 1,1 T paramètres, poids ouverts, devant Opus 5.5 sur certains tests | **Vérifié** (aboutamazon.com, VentureBeat) |
| Alex Karp (Palantir) accuse les laboratoires de capter les données métier | **Vérifié** (CNBC) |
| Accusations de sabotage, explication officielle par « excès de prudence » ; plafond d'entraînement sur la recherche en IA (Fable 5.2 ≈ Opus 5.5) | **Vérifié** (déclarations d'un employé d'Anthropic, 2026-11-28) |
| Mythos réservé à des partenaires (Project Glasswing) | **Vérifié** (anthropic.com) |
| Poursuites OpenAI (Californie, Oregon), ~700 agents contre Hugging Face, fuites ChatGPT Sites | Non vérifié dans cette session |
| Évasions de sandbox Anthropic, vol de code d'une startup danoise | Non vérifié |
| Demande de la NSA sur la cryptographie, régressions ciblées sur le projet Herbert, « 13 paramètres » du projet Lazarus, décès du créateur de Heretic | Non vérifié — à ne pas traiter comme fait |
| Dot (assistant proactif d'OpenAI) synthétise l'historique complet | Non vérifié ici ; **pertinent** : Dot a relu la session Claude complète dans le navigateur du propriétaire |

Les décisions ci-dessous ne dépendent que des faits vérifiés et de principes d'ingénierie ; elles restent justes même si les rumeurs sont fausses.

## Décisions

- **D1 — Harnais > Modèle.** L'orchestration (`02_Factory/`), les outils MCP, la mémoire et les fournisseurs LLM restent découplés. Le harnais est l'actif ; un modèle est un composant remplaçable. Implémenté : bloc `modelTiers` dans `02_Factory/config.json`, à côté de `modelPool`.
- **D2 — Routage par paliers.** Micro (2B–4B, local) pour classer, router, résumer ; quotidien (12B–37B, local sur Amd-PC ou VPS GPU transitoire) pour le développement et les agents ; frontière (API ou poids ouverts : Ergo, Kimi, GLM, DeepSeek, Claude, GPT) seulement en escalade.
- **D3 — Secours sur incident technique, jamais sur un refus de sécurité.** Un timeout, une indisponibilité ou un incident de qualité confirmé peut justifier un autre fournisseur déjà autorisé pour les mêmes données et ressources. Un refus de sécurité, un refus d’autorisation, une restriction de données ou un refus ambigu n’est pas une raison de changer de fournisseur. Garder ce lot en attente et poursuivre les lots indépendants.
- **D4 — AMADEUS juge, aucun fournisseur ne se note lui-même.** Les sorties de tout fournisseur sont évaluées par le juge souverain entraîné sur les décisions du propriétaire (voir [[strategie-v5-juge-souverain]]).
- **D5 — Données ultra-privées en local.** E-mails, prospects (`landing_leads`), secrets, messages : paliers locaux uniquement, jamais une API fermée.
- **D6 — Mémoire portable.** Historiques, états et décisions en formats ouverts (Markdown, JSON, SQL) dans Git ; index RAG/CAG local reconstructible (Graphify existant). Pas de mémoire qui n'existe que chez un fournisseur.
- **D7 — RAG pour les faits, post-entraînement pour le raisonnement.** On n'entraîne pas un modèle pour lui apprendre des documents ; on l'entraîne pour juger ou raisonner (cas d'AMADEUS).

## Prompt système de référence

```
Contexte stratégique (ADR-006) :
- Anticiper une hausse du coût des tokens fermés (x2 à x10) et le risque de verrouillage/bridage d'un fournisseur unique.
- Harnais > Modèle : découpler strictement l'orchestration, les outils MCP, la mémoire RAG/CAG locale et les fournisseurs LLM.
- Routage multi-paliers : petits modèles locaux (2B-4B) pour les micro-tâches, modèles intermédiaires à poids ouverts (Qwen, Gemma, Nemotron, Mistral) pour l'exécution quotidienne, modèles frontières (API ou poids ouverts type Ergo/Kimi) uniquement en escalade ou en fallback automatique.
- Un incident technique peut justifier un secours autorisé. Un refus de sécurité ou d’autorisation, une restriction de données ou un refus ambigu exclut tout changement de fournisseur pour la même action.
- Portabilité complète des historiques et états en formats ouverts (Markdown/SQL/JSON), sans dépendance propriétaire.
```

## Suite

- H1 : vérifier que le harnais distingue les incidents techniques des refus et qu’il respecte D5 avant tout secours. Tester l’absence de bascule sur un refus de sécurité, d’autorisation ou non classé.
- H1 : mesurer sur Amd-PC un modèle du palier quotidien (Magnitude ou llama.cpp) : mémoire, jetons/s, temps du premier jeton.
- Revoir ce que Dot (OpenAI) a le droit de lire, au regard de D5.
