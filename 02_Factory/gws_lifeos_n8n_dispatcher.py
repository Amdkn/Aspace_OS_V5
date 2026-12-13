#!/usr/bin/env python3
"""
02_Factory/gws_lifeos_n8n_dispatcher.py
=======================================
Orchestrateur GitHub-as-n8n Primitive × Google Workspace CLI (gws) pour Life OS 2026.
Implémente explicitement les 5 Familles de Nœuds n8n (YouTube oYiIB8GGadQ) :
  1. Trigger Nodes    (Webhooks GitHub, Cron, GWS Push Notifications)
  2. Core Nodes       (Code, HTTP Request, If/Switch, Merge, empreinte SHA-256 non signée)
  3. App Nodes        (Google Workspace CLI : Slides, Sheets, Calendar, Drive, Docs, Tasks, Chat + Supabase + Slack/Discord)
  4. AI Cluster Nodes (Root Agent A0 + Memory MCP + Tools via FreeLLMAPI :31415)
  5. Community Nodes  (Aspace-Factory-App Scion Sparse-Checkout & FreeComputeAPI Router)
"""

import argparse
import hashlib
import json
import runpy
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
while ROOT != ROOT.parent and not (ROOT / ".gitmodules").exists():
    ROOT = ROOT.parent

# Mapping canonique des 6 Vaisseaux Starfleet de Life OS (A2) vers Google Workspace CLI (gws)
LIFE_OS_GWS_MAP = {
    "21_Ikigai_Orville": {
        "vessel": "USS Orville (Ikigai)",
        "gws_service": "slides",
        "gws_resource": "presentations",
        "cli_cmd": ["gws", "slides", "presentations", "get"],
        "purpose": "Deck Ikigai Visionnaire & Alignement Trimestriel",
    },
    "22_Wheel_Discovery": {
        "vessel": "USS Discovery / Zora (Life Wheel)",
        "gws_service": "sheets",
        "gws_resource": "spreadsheets.values",
        "cli_cmd": ["gws", "sheets", "spreadsheets", "values", "get"],
        "purpose": "Télémétrie des 8 Domaines LD01..LD08 + Bouclier Beth LD03/LD04",
    },
    "23_12WY_SNW": {
        "vessel": "USS Curie / SNW (12 Week Year)",
        "gws_service": "calendar",
        "gws_resource": "events",
        "cli_cmd": ["gws", "calendar", "events", "list"],
        "purpose": "Timeblocking 12WY & Sanctuaire Nocturne 00h00-05h00",
    },
    "24_PARA_Enterprise": {
        "vessel": "USS Enterprise (PARA)",
        "gws_service": "drive+docs",
        "gws_resource": "files+documents",
        "cli_cmd": ["gws", "drive", "files", "list"],
        "purpose": "Synchronisation SSOT des 6 dossiers Google Drive A'Space OS & Areas OS",
    },
    "25_GTD_Cerritos": {
        "vessel": "USS Cerritos (GTD)",
        "gws_service": "tasks",
        "gws_resource": "tasks",
        "cli_cmd": ["gws", "tasks", "tasklists", "list"],
        "purpose": "Inbox Zero & Actions Immédiates Summer (< 2 min)",
    },
    "26_DEAL_Protostar": {
        "vessel": "USS Protostar (DEAL)",
        "gws_service": "chat",
        "gws_resource": "spaces.messages",
        "cli_cmd": ["gws", "chat", "spaces", "list"],
        "purpose": "Délégation Automatisation & Notifications Exécutives A0 -> S0",
    },
}


VESSEL_CHOICES = ("ALL_6_VESSELS", *LIFE_OS_GWS_MAP)
REPORT_ACTIONS = ("sync-cockpit", "live-probe")


class N8nFiveFamiliesEngine:
    """Exécute un workflow selon la topologie exacte des 5 familles de nœuds n8n."""

    def __init__(self, event_source: str, vessel: str, action: str) -> None:
        if vessel not in VESSEL_CHOICES:
            raise ValueError("unknown Life OS vessel")
        if action not in REPORT_ACTIONS:
            raise ValueError("unsupported Life OS report action")
        self.event_source = event_source
        self.vessel = vessel
        self.action = action
        self.gws_path = shutil.which("gws")

    # 1. TRIGGER NODES
    def node_1_trigger(self) -> dict:
        return {
            "family": "1_Trigger_Node",
            "event_source": self.event_source,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "target_vessel": self.vessel,
        }

    # 2. CORE NODES (If/Switch, Merge, Crypto Receipt)
    def node_2_core_transform(self, trigger_payload: dict) -> dict:
        vessels = (
            list(LIFE_OS_GWS_MAP.keys())
            if self.vessel == "ALL_6_VESSELS"
            else [self.vessel]
        )
        digest = hashlib.sha256(
            json.dumps(trigger_payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return {
            "family": "2_Core_Node",
            "logic": "Switch_By_LifeOS_Vessel",
            "resolved_vessels": vessels,
            "evidence_kind": "PLAN_ONLY",
            "unsigned_trigger_sha256": digest,
        }

    # 3. APP NODES (Google Workspace CLI + Supabase + Slack/Discord)
    def _gws_cli_status(self) -> tuple[str, int | None]:
        """Probe the executable, never infer Workspace freshness or auth."""
        if self.gws_path is None:
            return "GWS_CLI_MISSING", None
        if self.action != "live-probe":
            return "GWS_CLI_PRESENT_NOT_PROBED", None
        try:
            proc = subprocess.run(
                [self.gws_path, "--version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except subprocess.TimeoutExpired:
            return "GWS_CLI_VERSION_TIMEOUT", None
        except OSError:
            return "GWS_CLI_VERSION_UNAVAILABLE", None
        if proc.returncode != 0:
            return "GWS_CLI_VERSION_FAILED", proc.returncode
        return "GWS_CLI_VERSION_OK", 0

    def node_3_app_gws_dispatch(self, resolved_vessels: list[str]) -> list[dict]:
        known = [(key, LIFE_OS_GWS_MAP[key]) for key in resolved_vessels
                 if key in LIFE_OS_GWS_MAP]
        if not known:
            return []
        status, exit_code = self._gws_cli_status()
        results = []
        for v_key, spec in known:
            results.append(
                {
                    "family": "3_App_Node",
                    "vessel_key": v_key,
                    "vessel_name": spec["vessel"],
                    "gws_service": spec["gws_service"],
                    "cli_command": " ".join(spec["cli_cmd"]),
                    "purpose": spec["purpose"],
                    "status": status,
                    "cli_version_exit_code": exit_code,
                    "workspace_auth_tested": False,
                    "workspace_sync_performed": False,
                }
            )
        return results

    # 4. AI CLUSTER NODES (Root Agent A0 + Memory MCP + Tools)
    def node_4_ai_cluster(self, app_results: list[dict]) -> dict:
        return {
            "family": "4_AI_Cluster_Node",
            "root_agent": "A0_Amadeus_Cortex",
            "llm_provider": "FreeLLMAPI_Gateway (127.0.0.1:31415 -> freellmapi/auto)",
            "memory_bus": "00_Memoire/shared_brain/memory.jsonl + egm_missions.db",
            "synthesized_vessels_count": len(app_results),
            "ipbd_4d_cascade": "NOT_REQUESTED",
        }

    # 5. COMMUNITY NODES (Scion Sparse-Checkout & FreeComputeAPI)
    def node_5_community_scion(self) -> dict:
        return {
            "family": "5_Community_Node",
            "github_app": "Aspace-Factory-App",
            "scion_mode": "sparse-checkout + GraphQL createCommitOnBranch",
            "freecompute_guard": "report_only_no_codespace_actions",
        }

    def run(self) -> dict:
        t = self.node_1_trigger()
        c = self.node_2_core_transform(t)
        a = self.node_3_app_gws_dispatch(c["resolved_vessels"])
        ai = self.node_4_ai_cluster(a)
        com = self.node_5_community_scion()
        return {
            "engine": "Aspace_GitHub_n8n_Primitive_v5",
            "action": self.action,
            "pipeline": {
                "1_trigger": t,
                "2_core": c,
                "3_app_gws": a,
                "4_ai_cluster": ai,
                "5_community_scion": com,
            },
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Aspace GitHub-as-n8n GWS Dispatcher")
    parser.add_argument("--event", default="manual_or_ci_trigger")
    parser.add_argument("--vessel", default="ALL_6_VESSELS", choices=VESSEL_CHOICES)
    parser.add_argument("--action", default="sync-cockpit",
                        choices=(*REPORT_ACTIONS, "ipbd-cycle-preview", "curie-plan-preview"), help=(
        "Use ipbd-cycle-preview for an offline full 12WY cycle from explicit JSON "
        "on stdin, or curie-plan-preview for a qualitative projection. Both render to stdout."
    ))
    parser.add_argument("--stdout-only", action="store_true",
                        help="Emit a readiness report without writing local state.")
    args = parser.parse_args()

    # Parse and render this read-only action before constructing the GWS engine.
    # Resolve the sibling by filename so the Edge runpy wrapper uses the same code.
    if args.action == "curie-plan-preview":
        if args.vessel not in ("ALL_6_VESSELS", "23_12WY_SNW"):
            parser.error("Curie plan preview only supports the 12WY vessel")
        target = Path(__file__).resolve().with_name("curie_plan_preview.py")
        try:
            preview = runpy.run_path(str(target), run_name="aspace_curie_plan")
            result = preview["read_plan"](sys.stdin.buffer)
        except (OSError, ValueError, RecursionError):
            parser.error("Curie plan preview rejected the input")
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
        return

    if args.action == "ipbd-cycle-preview":
        if args.vessel != "ALL_6_VESSELS":
            parser.error("cycle preview must cover all Life OS domains")
        target = Path(__file__).resolve().with_name("ipbd_4d_chronos_cascade.py")
        try:
            preview = runpy.run_path(str(target), run_name="aspace_ipbd_cycle")
            result = preview["read_cycle_preview"](sys.stdin.buffer)
        except (OSError, ValueError) as exc:
            parser.error(f"IPBD cycle preview unavailable: {exc}")
        preview["write_cycle_preview"](result, sys.stdout.buffer)
        return

    engine = N8nFiveFamiliesEngine(
        event_source=args.event,
        vessel=args.vessel,
        action=args.action,
    )
    report = engine.run()
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if not args.stdout_only:
        out_path = ROOT / "00_Memoire" / "gws_n8n_last_dispatch.json"
        out_path.write_text(rendered, encoding="utf-8")
    sys.stdout.buffer.write((rendered + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
