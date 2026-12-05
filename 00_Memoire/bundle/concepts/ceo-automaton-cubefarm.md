---
type: concept
id: ceo-automaton-cubefarm
title: "Jumeau Numérique CEO 24/7 (Automaton) & Cube Farm 3 Étages OS (578 Holons)"
created: "2026-11-03"
updated: "2026-11-05"
sources:
  - "../../../01_Forkable/AGENTS.md"
  - "../../../01_Forkable/FKB00_Runtime/automaton/constitution.md"
  - "../../../01_Forkable/FKB00_Runtime/automaton/src/aspace/holon-topology.ts"
  - "../../../01_Forkable/FKB03_3DWorlds/cubefarm/shared/aspaceHolons.ts"
tags:
  - automaton
  - cubefarm
  - ceo-digital-twin
  - a0-amadeus
  - 01-forkable
  - areas-os
---

# Jumeau Numérique CEO 24/7 (`01_Forkable/FKB00_Runtime/automaton`) & Cube Farm 3 Étages OS (`01_Forkable/FKB03_3DWorlds/cubefarm`)

## 1. Transformation de `Conway-Research/automaton` en `A0 Amadeus` (`01_Forkable/FKB00_Runtime/automaton`)
Le dépôt `Conway-Research/automaton` a été forké et refondu pour remplacer sa logique de survie Web4/USDC (mort à 0 crédit) par l'architecture souveraine 24/7 d'**A0 Amadeus (`aspace:a0:amadeus`)** en posture 7D :
- **Constitution Souveraine (`constitution.md`)** : intègre la Loi 0 (distinction `Amadou Kone` `human:amdkn` S0 Out of the Loop 10D vs `A0 Amadeus` 7D), le Triangle E-Myth (`Beth/Morty/LD00/Rick/Jerry/Summer`), les 578 Holons répartis sur les 3 OS, la hiérarchie de boucles `S0..S3`, l'échelle dimensionnelle `0D..10D`, et le protocole d'Ambition **« Modo de Volar »** couplé à Sakana AI Fugu (Conductor + TRINITY).
- **Topologie & Moteur d'Ambition (`src/aspace/holon-topology.ts`)** :
  - `A0_CEO_HOLON` & `ASPACE_3OS_FLOORS` (Floor 1 `tech-os` 13 Holons, Floor 2 `life-os` 43 Holons, Floor 3 `areas-os` 522 Holons).
  - `upgradeTaskWithAmbition()` : élève toute tâche sur les 4 vecteurs (*Speed, Altitude, Depth, Range*) avec assignation TRINITY.
  - `evaluateWithOutsideJudge()` : valide le livrable par le Juge Externe Indépendant (`S1-RICK`, `S3-YAZ`, `S3-RORY MiroFish`, `LD00`, `B1-JERRY`, `J1 LD09`).
  - Ponts directs `runAspaceFactoryCommand()` (`02_Factory/factory.ps1`) et `readAspaceWikiPage()` (`00_Memoire/`).
- **5 Outils Natifs ajoutés à Automaton (`src/agent/aspace-holon-tools.ts` & `src/agent/tools.ts`)** :
  - `aspace_3os_holon_map`, `aspace_ambition_upgrade`, `aspace_outside_judge`, `aspace_factory_spine`, `aspace_wiki_memory`.
- **Continuité 24/7 sans mort à 0 USDC (`src/heartbeat/tasks.ts`)** :
  - Ajout des heartbeats `aspace_ceo_3os_sync` et `aspace_beth_homeostasis` et maintien en vie via `aspace_sovereign_mode = enabled` (failover local `freellmapi/auto` sur `127.0.0.1:31415` et LFM3-Omni-2B sur `:9931`).

## 2. Transformation de `leonvanzyl/cubefarm` en Immeuble Holonique à 3 Étages OS (`01_Forkable/FKB03_3DWorlds/cubefarm`)
Au lieu d'associer chaque étage à un dépôt GitHub ordinaire, **Cube Farm** représente désormais les **3 Étages OS d'Aspace OS** fusionné avec `Agent-Office` (`shared/aspaceHolons.ts`) :
- **Lobby (Rez-de-chaussée `G`)** : Bureau du CEO 24/7 **`A0 Amadeus`** (`server/swarm.ts`, `server/ceo.ts`) supervisant la compagnie **`A'Space OS V5 · 3-OS Holon Cube Farm`** pour **`Amadou Kone`** (`human:amdkn`).
- **Étage 1 (`aspace-os/tech-os`)** : `Tech OS · L0 BedRock & Software Factory` (13 Holons `S1/S2/S3` : `S1-Rick`, `D13-Kernel`, `Ryan-Build`, `Yaz-Observe`, `Graham-State`, `D11-Life`, `Amy-Interface`, `Rory-Persistence`, `River-Flow`, `D12-Buzz`, `Bill-Research`, `Clara-Forge`, `Nardole-Dispatch`).
- **Étage 2 (`aspace-os/life-os`)** : `Life OS 2026 · L1 Cockpit 6 Frameworks × 8 LD` (43 Holons `A1/A2/A3` : `A1-Beth`, `A1-Morty`, `Orville-Ikigai`, `Zora-LifeWheel`, `Curie-12WY`, `Enterprise-PARA`, `Cerritos-GTD`, `Protostar-DEAL`, etc.).
- **Étage 3 (`aspace-os/areas-os`)** : `Areas OS · L2 Imbrication 3 Couches dans PARA` (522 Holons : `LD00`, 8 OwnerBooks `B1..I1`, `J1` élevé en `LD09`, 64 Managers DC `B2..I2` sur la Mezzanine, 448 Techniciens Marvel `B3..I3`).
- **Pilotage du Business OS (`LD01`)** : les huit OwnerBooks d’Areas OS ne sont pas les huit domaines métier d’une entreprise. L’ascenseur présente la topologie des OS ; il ne remplace pas la [vue CEO B1 et sa chaîne B2/B3](aspace-3os-holons.md).
- **Interface 3D & Ascenseur (`ElevatorPanel.tsx`, `OfficeFloor.tsx`)** : Affiche les badges OS (`L0 Tech OS · 13 Holons`, `L1 Life OS 2026 · 43 Holons`, `L2 Areas OS · 522 Holons`), la touche `Tab` (vue 2D en Tableaux-Portails interactifs), et la Mezzanine des Managers (`Agent-Office`).
