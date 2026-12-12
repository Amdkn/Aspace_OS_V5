#!/usr/bin/env python3
"""A'Space OS V5: pure heuristic preview for the IPBD Life OS cascade.

Caller-supplied scores and time blocks are projected with a fixed formula.
The default CLI uses samples. --cycle-stdin reads an explicit 12-week snapshot.
Neither mode loads forecasting models, synchronizes
Google Workspace, writes operational state, or enables a DEAL delegation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import asdict, dataclass
from typing import Literal, get_args

IkigaiPillar = Literal[
    "PASSION_LOVE",
    "MASTERY_SKILL",
    "MISSION_WORLD_NEED",
    "VOCATION_PAID_MPLACE",
]
HorizonLevel = Literal[
    "H1_12WEEKS_CURIE",
    "H2_1YEAR_SYSTEM",
    "H3_3YEARS_MPLACE",
    "H4_10YEARS_AWS",
    "H5_LEGEND_BLUE_ORIGIN",
]
DealStage = Literal[
    "1_DEFINE_DAL",
    "2_ELIMINATE_ROKTAHK",
    "3_AUTOMATE_ZERO",
    "4_LIBERATE_MUSE_GWYN",
]


@dataclass
class PikeUna12WYCalendarCovariate:
    week_index: int  # 1..12
    area_code: str  # LD01..LD08
    vision_pike_horizon: HorizonLevel
    ikigai_pillar: IkigaiPillar
    planning_una_timeblocks_hours: float
    planned_execution_rate: float  # Covariable future connue injectée dans Chronos-2


@dataclass
class Domain4DProjection:
    area_code: str
    domain_name: str
    gchat_target_space: str
    # Coupe 3D (Mitra-v2 / TabFM sur Google Sheets)
    state_3d_mitra_score: float
    # Projection 4D (Chronos-2 / TimesFM 3.0 sur 12 semaines avec covariables Pike & Una)
    chronos2_q10_maintenance_floor: float
    chronos2_q50_median_trajectory: float
    chronos2_q90_upside_horizon: float
    # Gouvernance D.E.A.L. (4-Hour Workweek)
    deal_stage: DealStage
    muse_liberation_unlocked: bool
    una_tactical_directive: str
    muse_review_candidate: bool = False


class Ipbd4DCascader:
    """Classify task titles and score a local preview; no connectors or dispatch."""

    DOMAIN_MAP: dict[str, dict[str, str]] = {
        "LD01": {
            "name": "Carrière & Business (A'Space M'Place / OMK)",
            "gchat": "SOB Hub > 01 Growth OS / KBS",
        },
        "LD02": {
            "name": "Finances & Family Office (Kalybana 6-Levels)",
            "gchat": "SOB Hub > 04 Finance OS",
        },
        "LD03": {
            "name": "Santé & Vitalité Biologique",
            "gchat": "Espaces > Alamentation & Santé",
        },
        "LD04": {
            "name": "Cognition, Science & Apprentissage",
            "gchat": "Espaces > Science & Learning",
        },
        "LD05": {
            "name": "Famille, Relations & Communauté",
            "gchat": "SOB Hub > 05 People OS",
        },
        "LD06": {
            "name": "Habitat, Architecture & Mobilité",
            "gchat": "Espaces > Architechture Deco / Transport & Mobilite",
        },
        "LD07": {
            "name": "Créativité, Design & Mondes 3D/4D",
            "gchat": "SOB Hub > 02 Product OS",
        },
        "LD08": {
            "name": "Impact, Meta-Science & A'Space OS Core",
            "gchat": "Espaces > App, tech, collect (GitHub App)",
        },
    }

    def route_google_task_to_domain(self, task_title: str) -> str:
        """Sous-tâche 3 : Module de redirection déterministe d'une Google Task vers le bon Life Domain (LD01..LD08)."""
        t = task_title.lower()
        if any(
            k in t
            for k in (
                "market",
                "m'place",
                "omk",
                "client",
                "vente",
                "workflow",
                "ipbd",
            )
        ):
            return "LD01"
        if any(
            k in t
            for k in ("finance", "tax", "trust", "holding", "budget", "kalybana")
        ):
            return "LD02"
        if any(
            k in t for k in ("santé", "sport", "sommeil", "alimentation", "énergie")
        ):
            return "LD03"
        if any(
            k in t
            for k in ("science", "étude", "livre", "wiki", "apprentissage", "cours")
        ):
            return "LD04"
        if any(k in t for k in ("famille", "équipe", "people", "relation")):
            return "LD05"
        if any(k in t for k in ("habitat", "deco", "transport", "ride", "immo")):
            return "LD06"
        if any(k in t for k in ("3d", "cubefarm", "vidéo", "design", "origami")):
            return "LD07"
        return "LD08"

    def project_3d_sheets_to_4d_calendar(
        self,
        sheets_3d_scores: dict[str, float],
        calendar_12wy_covariates: list[PikeUna12WYCalendarCovariate],
    ) -> list[Domain4DProjection]:
        """Return heuristic bands in the legacy q10/q50/q90 fields, not quantiles."""
        cov_by_area: dict[str, PikeUna12WYCalendarCovariate] = {
            c.area_code: c for c in calendar_12wy_covariates
        }
        projections: list[Domain4DProjection] = []

        for area_code, meta in self.DOMAIN_MAP.items():
            s3d = sheets_3d_scores.get(area_code, 0.75)
            cov = cov_by_area.get(
                area_code,
                PikeUna12WYCalendarCovariate(
                    week_index=1,
                    area_code=area_code,
                    vision_pike_horizon="H1_12WEEKS_CURIE",
                    ikigai_pillar="MASTERY_SKILL",
                    planning_una_timeblocks_hours=4.0,
                    planned_execution_rate=0.85,
                ),
            )

            # Effet d'impulsion des covariables futures (Planning_Una * Vision_Pike) dans Chronos-2
            covariate_boost = 0.15 * cov.planned_execution_rate + min(
                cov.planning_una_timeblocks_hours / 40.0, 0.10
            )
            q50 = min(max(round(s3d + covariate_boost, 4), 0.05), 0.99)
            q10 = round(max(q50 - 0.12, 0.01), 4)
            q90 = round(min(q50 + 0.08, 0.99), 4)

            # A heuristic can nominate a review candidate, not certify
            # availability of the runtime, mandate or evidence of execution.
            muse_candidate = q10 >= 0.72 and cov.planned_execution_rate >= 0.85
            if muse_candidate:
                stage: DealStage = "3_AUTOMATE_ZERO"
                directive = (
                    f"[CANDIDAT À LA REVUE DEAL] Bande heuristique basse={q10:.0%}. "
                    "Vérifier les preuves du runtime et le mandat avant toute délégation."
                )
            elif q10 >= 0.60:
                stage = "3_AUTOMATE_ZERO"
                directive = (
                    f"[AUTOMATISATION ZERO] Convertir les tâches répétitives de {area_code} en workflow GitHub/n8n "
                    f"pour hisser q10 de {q10:.0%} à >= 72%."
                )
            else:
                stage = "2_ELIMINATE_ROKTAHK"
                directive = (
                    f"[CONSOLIDATION UNA] Éliminer les 80% de tâches non essentielles et protéger les blocs "
                    f"Google Calendar de {area_code} ({cov.planning_una_timeblocks_hours}h/sem)."
                )

            projections.append(
                Domain4DProjection(
                    area_code=area_code,
                    domain_name=meta["name"],
                    gchat_target_space=meta["gchat"],
                    state_3d_mitra_score=s3d,
                    chronos2_q10_maintenance_floor=q10,
                    chronos2_q50_median_trajectory=q50,
                    chronos2_q90_upside_horizon=q90,
                    deal_stage=stage,
                    muse_liberation_unlocked=False,
                    muse_review_candidate=muse_candidate,
                    una_tactical_directive=directive,
                )
            )

        return projections


def _number(value: object, upper: float) -> bool:
    return (type(value) in (int, float) and 0 <= value <= upper
            and math.isfinite(value))


def _no_duplicate_fields(items: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def preview_12wy_cycle(payload: object) -> dict:
    """Require explicit observations for all 8 x 12 cells.

    A cycle is twelve independent assessments from the supplied Sheets
    baseline, not an autoregressive trajectory. No inputs are silently
    filled, and no row grants dispatch authority.
    """
    if not isinstance(payload, dict) or set(payload) != {"scores", "calendar"}:
        raise ValueError("expected scores and calendar")
    engine = Ipbd4DCascader()
    areas = tuple(engine.DOMAIN_MAP)
    scores, calendar = payload["scores"], payload["calendar"]
    if not isinstance(scores, dict):
        raise ValueError("scores must be an object keyed by Life OS domain")
    missing_scores = [area for area in areas if area not in scores]
    invalid_scores = [area for area in areas if area in scores and not _number(scores[area], 1)]
    unknown_scores = len(set(scores) - set(areas))
    score_errors = []
    if missing_scores:
        score_errors.append("missing " + ", ".join(missing_scores))
    if invalid_scores:
        score_errors.append("invalid " + ", ".join(invalid_scores))
    if unknown_scores:
        score_errors.append(f"{unknown_scores} unknown domain key(s)")
    if score_errors:
        raise ValueError("scores: " + "; ".join(score_errors))
    if not isinstance(calendar, list):
        raise ValueError("calendar must be an array")
    if len(calendar) > len(areas) * 12:
        raise ValueError(f"calendar has {len(calendar)} cells; at most {len(areas) * 12} permitted")
    weeks = {w: {} for w in range(1, 13)}
    fields = set(PikeUna12WYCalendarCovariate.__dataclass_fields__)
    for item in calendar:
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("unexpected calendar fields")
        w, area = item["week_index"], item["area_code"]
        if type(w) is not int or w not in weeks or area not in areas:
            raise ValueError("invalid week or Life OS domain")
        if area in weeks[w]:
            raise ValueError(f"duplicate calendar cell S{w:02d}/{area}")
        if (not _number(item["planned_execution_rate"], 1)
                or not _number(item["planning_una_timeblocks_hours"], 168)
                or item["vision_pike_horizon"] not in get_args(HorizonLevel)
                or item["ikigai_pillar"] not in get_args(IkigaiPillar)):
            raise ValueError("invalid Calendar covariate")
        weeks[w][area] = PikeUna12WYCalendarCovariate(**item)

    missing = [(w, [area for area in areas if area not in entries])
               for w, entries in weeks.items() if len(entries) != len(areas)]
    if missing:
        details = "; ".join(f"S{w:02d}: {', '.join(gaps)}" for w, gaps in missing)
        raise ValueError(f"calendar missing {sum(len(gaps) for _, gaps in missing)} cell(s): {details}")

    # Canonicalize only validated data. Distinguish snapshot identity from an
    # authorization, a signature or proof of freshness in Google Workspace.
    canonical = {
        "scores": {area: float(scores[area]) + 0.0 for area in areas},
        "calendar": [
            {**asdict(weeks[w][area]),
             "planning_una_timeblocks_hours": float(weeks[w][area].planning_una_timeblocks_hours) + 0.0,
             "planned_execution_rate": float(weeks[w][area].planned_execution_rate) + 0.0}
            for w in weeks for area in areas
        ],
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    snapshot_sha256 = hashlib.sha256(b"aspace.lifeos.ipbd.12wy-input.v1\0" + encoded).hexdigest()

    output = []
    for w, entries in weeks.items():
        rows = engine.project_3d_sheets_to_4d_calendar(scores, list(entries.values()))
        output.append({
            "week_index": w,
            "domains": [
                {**asdict(row),
                 "vision_pike_horizon": entries[row.area_code].vision_pike_horizon,
                 "ikigai_pillar": entries[row.area_code].ikigai_pillar}
                for row in rows
            ],
        })
    return {
        "schema": "aspace.lifeos.ipbd.12wy-preview.v1",
        "input_kind": "CALLER_SUPPLIED_SNAPSHOT",
        "unsigned_snapshot_sha256": snapshot_sha256,
        "calculation_kind": "INDEPENDENT_WEEKLY_HEURISTIC_FROM_FIXED_BASELINE",
        "workspace_synced": False,
        "delegations_dispatched": 0,
        "canonical_state_written": False,
        "weeks": output,
    }


def read_cycle_preview(stream) -> dict:
    """Shared bounded JSON entry point for the two command-line surfaces."""
    raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("cycle input exceeds 64 KiB")
    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_fields)
    except RecursionError as exc:
        raise ValueError("cycle JSON nesting is too deep") from exc
    return preview_12wy_cycle(payload)


def write_cycle_preview(result: dict, stream) -> None:
    """Emit byte-stable UTF-8 JSON, including on redirected Windows stdout."""
    wire = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    stream.write(wire.encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycle-stdin", action="store_true",
                        help="Read scores and 96 Calendar covariates as JSON on stdin")
    args = parser.parse_args()
    if args.cycle_stdin:
        try:
            result = read_cycle_preview(sys.stdin.buffer)
        except ValueError as exc:
            parser.error(str(exc))
        write_cycle_preview(result, sys.stdout.buffer)
        sys.exit(0)

    cascader = Ipbd4DCascader()
    sample_3d_sheets = {
        "LD01": 0.84,
        "LD02": 0.78,
        "LD03": 0.82,
        "LD04": 0.88,
        "LD05": 0.76,
        "LD06": 0.74,
        "LD07": 0.86,
        "LD08": 0.90,
    }
    sample_covs = [
        PikeUna12WYCalendarCovariate(
            1, "LD01", "H3_3YEARS_MPLACE", "VOCATION_PAID_MPLACE", 4.0, 0.92
        ),
        PikeUna12WYCalendarCovariate(
            1, "LD08", "H5_LEGEND_BLUE_ORIGIN", "MISSION_WORLD_NEED", 4.0, 0.95
        ),
    ]
    res = cascader.project_3d_sheets_to_4d_calendar(sample_3d_sheets, sample_covs)
    write_cycle_preview({
        "schema": "aspace.lifeos.ipbd.preview.v1",
        "input_kind": "SAMPLE_DATA",
        "calculation_kind": "HEURISTIC_NOT_MODEL_INFERENCE",
        "workspace_synced": False,
        "delegations_dispatched": 0,
        "canonical_state_written": False,
        "projections_4d": [asdict(r) for r in res],
    }, sys.stdout.buffer)
