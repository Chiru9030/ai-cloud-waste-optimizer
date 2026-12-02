"""FinOps executive advisor powered by optional Gemini Pro API with deterministic offline synthesis."""

from __future__ import annotations

from typing import Any, Dict, List

import httpx

from app.config import Settings
from app.logger import get_logger

logger = get_logger(__name__)


def _deterministic_finops_brief(
    summary: Dict[str, Any],
    resources: List[Dict[str, Any]],
    focus: str,
) -> Dict[str, Any]:
    """Generate an actionable engineering runbook without requiring external LLM access."""
    waste_targets = [r for r in resources if r.get("recommended_action") != "RETAIN"][:5]
    steps: List[Dict[str, str]] = []
    for item in waste_targets:
        rid = item["resource_id"]
        act = item["recommended_action"]
        savings = item["potential_monthly_savings"]
        if act == "DEALLOCATE":
            cli = f"az vm deallocate --resource-group rg-cloudwaste-prod --name {rid}"
        elif act == "RESIZE":
            cli = f"az vm resize --resource-group rg-cloudwaste-prod --name {rid} --size Standard_B2s"
        else:
            cli = f"az resource delete --name {rid} --resource-group rg-cloudwaste-prod"
        steps.append(
            {
                "resource_id": rid,
                "action": act,
                "monthly_savings_usd": f"${savings:.2f}",
                "cli_command": cli,
            }
        )

    monthly_savings = summary.get("total_monthly_savings", 0.0)
    annual_savings = summary.get("total_annual_savings", 0.0)
    co2_kg = summary.get("total_co2_reduction_kg", 0.0)
    headline = (
        f"Prioritize {len(waste_targets)} waste targets to reclaim "
        f"${monthly_savings:.2f}/mo (${annual_savings:.2f}/yr) and cut {co2_kg:.1f} kg CO2e/mo."
    )
    if focus:
        headline += f" Scope focus: {focus}."

    return {
        "engine": "deterministic-finops-advisor",
        "summary": headline,
        "recommended_cli_runbook": steps,
        "governance_notes": [
            "Enforce auto-shutdown tags on non-production compute clusters outside UTC 08:00-19:00.",
            "Enable Azure Policy / AWS Budgets anomaly alerts at 80% monthly threshold.",
            "Schedule weekly KMeans telemetry sweeps before provisioning new Reservations/Savings Plans.",
        ],
    }


async def generate_finops_brief(
    settings: Settings,
    summary: Dict[str, Any],
    resources: List[Dict[str, Any]],
    focus: str = "",
) -> Dict[str, Any]:
    """Call Gemini API if GEMINI_API_KEY is configured, otherwise return deterministic runbook."""
    baseline = _deterministic_finops_brief(summary, resources, focus)
    if not settings.gemini_api_key:
        return baseline

    top_json = [
        {
            "id": r["resource_id"],
            "sku": r["sku"],
            "cpu": r["cpu_avg"],
            "cost": r["monthly_cost"],
            "class": r["classification"],
            "action": r["recommended_action"],
            "savings": r["potential_monthly_savings"],
        }
        for r in resources[:8]
    ]
    prompt = (
        "You are a Principal Cloud FinOps Architect. Summarize a concise 3-bullet optimization strategy "
        f"for these telemetry findings (monthly savings=${summary.get('total_monthly_savings', 0):.2f}, "
        f"focus='{focus or 'full estate'}'): {top_json}"
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    )
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            if text:
                baseline["engine"] = f"gemini:{settings.gemini_model}"
                baseline["summary"] = text
                return baseline
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        logger.warning("Gemini advisor unavailable (%s); using deterministic FinOps brief", exc)

    return baseline
