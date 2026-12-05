#!/usr/bin/env python3
"""Génère les hypothèses commerciales locales de LD01.

Ne lance ni prospection, ni entraînement TimesFM, ni écriture Google Sheets.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RTM_STATE_OUT = (
    ROOT
    / "00_Memoire"
    / "bundle"
    / "areas_os"
    / "B_LD01_Business_AMP"
    / "ROAD_TO_MARKET_STATE.json"
)


@dataclass
class GtmCampaign:
    campaign_id: str
    offer_name: str
    target_segment: str
    open_source_engine: str
    setup_price_usd: float
    monthly_price_usd: float
    proof_first_asset: str
    target_accounts_count: int
    planned_paid_accounts: int

    def __post_init__(self) -> None:
        if self.target_accounts_count <= 0 or not 0 <= self.planned_paid_accounts <= self.target_accounts_count:
            raise ValueError("Planned paid accounts must fit the target cohort.")

    @property
    def expected_conversion_rate(self) -> float:
        return self.planned_paid_accounts / self.target_accounts_count

    @property
    def projected_mrr_usd(self) -> float:
        return round(self.planned_paid_accounts * self.monthly_price_usd, 2)

    def to_dict(self) -> dict:
        return {**asdict(self), "expected_conversion_rate": self.expected_conversion_rate,
                "projected_mrr_usd": self.projected_mrr_usd}


@dataclass
class RoadToMarketExecutiveSummary:
    generated_at_utc: str
    strategic_mandate: str
    assigned_squad: str
    campaigns: list[GtmCampaign]
    total_target_accounts: int
    total_projected_mrr_usd: float
    total_projected_arr_usd: float
    scenario_low_mrr_usd: float
    scenario_central_mrr_usd: float
    scenario_high_mrr_usd: float
    execution_status: str
    projection_basis: str
    dispatch_basis: str

    def to_dict(self) -> dict:
        return {**asdict(self), "campaigns": [c.to_dict() for c in self.campaigns]}


def build_road_to_market_plan() -> RoadToMarketExecutiveSummary:
    campaigns = [
        GtmCampaign(
            campaign_id="CAMP-01-RADAR-SCRAPLING",
            offer_name="Radar Prix & Stock Concurrentiel",
            target_segment="Marques D2C, E-commerce Shopify (France & US)",
            open_source_engine="Amdkn/scrapling",
            setup_price_usd=500.0,
            monthly_price_usd=300.0,
            proof_first_asset="Alerte comparative temps réel générée avant le premier contact",
            target_accounts_count=25,
            planned_paid_accounts=4,
        ),
        GtmCampaign(
            campaign_id="CAMP-02-DIFY-SOP-ONBOARDING",
            offer_name="Assistant Privé SOP & Onboarding Entreprise",
            target_segment="PME 20 à 100 salariés (Logistique, Services, BTP)",
            open_source_engine="Amdkn/dify",
            setup_price_usd=1500.0,
            monthly_price_usd=250.0,
            proof_first_asset="Bot de démo entraîné sur 3 pages publiques du site du prospect",
            target_accounts_count=20,
            planned_paid_accounts=4,
        ),
        GtmCampaign(
            campaign_id="CAMP-03-OPENSEO-SCORECARD",
            offer_name="Scorecard SEO Traditionnel & AEO (Moteurs IA)",
            target_segment="Cabinets d'avocats, Cliniques médicales, Consultants",
            open_source_engine="Amdkn/openseo",
            setup_price_usd=499.0,
            monthly_price_usd=199.0,
            proof_first_asset="Rapport d'audit de visibilité sur ChatGPT/Perplexity/Google Maps",
            target_accounts_count=25,
            planned_paid_accounts=6,
        ),
        GtmCampaign(
            campaign_id="CAMP-04-OPENSHORTS-STUDIO",
            offer_name="Studio Clips Viraux & Repurposing Vidéo",
            target_segment="Podcasts, Formateurs, Conférenciers, Dirigeants B2B",
            open_source_engine="Amdkn/openshorts + Amdkn/flute",
            setup_price_usd=0.0,
            monthly_price_usd=400.0,
            proof_first_asset="3 Shorts verticaux montés et sous-titrés offerts en direct",
            target_accounts_count=15,
            planned_paid_accounts=4,
        ),
        GtmCampaign(
            campaign_id="CAMP-05-PRESENTON-LIVE-DEVIS",
            offer_name="Générateur de Propositions & Devis Post-Appel",
            target_segment="Équipes commerciales B2B et agences de services",
            open_source_engine="Amdkn/presenton",
            setup_price_usd=2500.0,
            monthly_price_usd=200.0,
            proof_first_asset="Modèle de présentation charté injecté automatiquement en 3 minutes",
            target_accounts_count=15,
            planned_paid_accounts=3,
        ),
    ]

    total_mrr = sum(c.projected_mrr_usd for c in campaigns)
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()

    summary = RoadToMarketExecutiveSummary(
        generated_at_utc=now_iso,
        strategic_mandate="Road to Market A'Space Marketplace (Projet Picard LD01)",
        assigned_squad="B1-BOOK -> B2.5-ALLIANCES-DC -> B3.5-MARVEL-GTME",
        campaigns=campaigns,
        total_target_accounts=sum(c.target_accounts_count for c in campaigns),  # 100 comptes
        total_projected_mrr_usd=total_mrr,  # ~5 594 $/mois
        total_projected_arr_usd=total_mrr * 12,  # ~67 128 $/an (hors setup fees)
        scenario_low_mrr_usd=3500.0,
        scenario_central_mrr_usd=10000.0,
        scenario_high_mrr_usd=25000.0,
        execution_status="PLAN_ONLY",
        projection_basis="DECLARED_SCENARIOS_NOT_FORECASTS",
        dispatch_basis="NOT_VERIFIED",
    )

    RTM_STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
    RTM_STATE_OUT.write_text(
        json.dumps(summary.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return summary


if __name__ == "__main__":
    plan = build_road_to_market_plan()
    print(
        json.dumps(
            {
                "status": plan.execution_status,
                "accounts_targeted": plan.total_target_accounts,
                "projected_mrr_usd": plan.total_projected_mrr_usd,
                "projected_arr_usd": plan.total_projected_arr_usd,
                "scenario_central_mrr_usd": plan.scenario_central_mrr_usd,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
