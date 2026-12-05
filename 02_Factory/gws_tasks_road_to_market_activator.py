#!/usr/bin/env python3
"""Rapport LD01 en lecture seule : sépare le catalogue Google Tasks du plan V5.

Le snapshot historique google_tasks_ld01_state.json est une projection locale,
pas un reçu Google. Cette commande ne le modifie pas et n'écrit pas dans Google.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess

TASKLIST = "LD 1: Carrière et Business"
PLAN = "00_Memoire/bundle/areas_os/B_LD01_Business_AMP/ROAD_TO_MARKET_PLAN.md"


def probe_tasklist() -> str:
    gws = shutil.which("gws")
    if not gws:
        return "CLI_UNAVAILABLE"
    try:
        result = subprocess.run(
            [gws, "tasks", "tasklists", "list"],
            capture_output=True, encoding="utf-8", timeout=10, check=False,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return "READ_FAILED"
    if result.returncode:
        return "READ_FAILED"
    try:
        payload = json.loads(result.stdout)
    except (TypeError, ValueError):
        return "INVALID_RESPONSE"
    if not isinstance(payload, dict) or "error" in payload:
        return "INVALID_RESPONSE"
    items = payload.get("items", [])
    if not isinstance(items, list) or any(
        not isinstance(item, dict)
        or not isinstance(item.get("title"), str)
        or not isinstance(item.get("id"), str)
        or not item["id"].strip()
        for item in items
    ):
        return "INVALID_RESPONSE"
    cursor = payload.get("nextPageToken")
    if cursor is not None and not isinstance(cursor, str):
        return "INVALID_RESPONSE"
    matches = sum(item["title"] == TASKLIST for item in items)
    if matches > 1:
        return "AMBIGUOUS"
    if cursor:
        return "INCOMPLETE_LIST"
    return "FOUND" if matches == 1 else "NOT_FOUND"


def build_report() -> dict:
    return {
        "schema": "aspace.v5.ld01.google-tasks-probe.v2",
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "tasklist": TASKLIST,
        "tasklist_observation": probe_tasklist(),
        "remote_task_statuses": "NOT_CHECKED",
        "remote_writes_attempted": 0,
        "local_plan": {
            "source": PLAN,
            "strategic_task": "Préparation du Road to Market (A'Space MarketPlace · Projet Picard LD01)",
            "classification": "PLAN_ONLY",
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_report(), indent=2, ensure_ascii=False))
