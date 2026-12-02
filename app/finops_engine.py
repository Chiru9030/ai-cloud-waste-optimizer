"""Pure-Python Lloyd's K-Means clustering and FinOps multi-factor waste engine."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple


_REGIONAL_CARBON_FACTOR = {
    "eastus": 0.37,
    "eastus2": 0.37,
    "centralindia": 0.71,
    "westeurope": 0.24,
    "southeastasia": 0.49,
}


def _euclidean(a: Tuple[float, ...], b: Tuple[float, ...]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _z_standardize(matrix: List[Tuple[float, ...]]) -> List[Tuple[float, ...]]:
    if not matrix:
        return []
    dims = len(matrix[0])
    means: List[float] = []
    stds: List[float] = []
    for d in range(dims):
        col = [row[d] for row in matrix]
        mean = sum(col) / len(col)
        var = sum((v - mean) ** 2 for v in col) / len(col)
        means.append(mean)
        stds.append(math.sqrt(var) or 1.0)
    return [tuple((row[d] - means[d]) / stds[d] for d in range(dims)) for row in matrix]


def _run_lloyds_kmeans(raw_vectors: List[Tuple[float, ...]], k: int = 3, max_iter: int = 25) -> List[int]:
    """Deterministic Lloyd's K-Means clustering with percentile seed initialization."""
    n = len(raw_vectors)
    if n < k:
        return [0] * n

    vectors = _z_standardize(raw_vectors)
    indexed = sorted(range(n), key=lambda idx: raw_vectors[idx][0])
    seed_positions = [indexed[0], indexed[n // 2], indexed[-1]]
    centroids = [vectors[i] for i in seed_positions[:k]]
    labels = [0] * n

    for _ in range(max_iter):
        updated = False
        for i, vec in enumerate(vectors):
            best_c = min(range(k), key=lambda c: _euclidean(vec, centroids[c]))
            if best_c != labels[i]:
                labels[i] = best_c
                updated = True

        new_centroids: List[Tuple[float, ...]] = []
        dims = len(vectors[0])
        for c in range(k):
            members = [vectors[i] for i, lbl in enumerate(labels) if lbl == c]
            if not members:
                new_centroids.append(centroids[c])
            else:
                new_centroids.append(tuple(sum(m[d] for m in members) / len(members) for d in range(dims)))
        centroids = new_centroids
        if not updated:
            break

    return labels


def estimate_monthly_co2_kg(region: str, cost_usd: float, cpu_pct: float) -> float:
    """Estimate monthly CO2e footprint from cloud wattage proxy and regional grid carbon intensity."""
    intensity = _REGIONAL_CARBON_FACTOR.get(region.lower(), 0.42)
    kwh_month = max(0.5, (cost_usd * 0.45) * (0.4 + 0.6 * (cpu_pct / 100.0)))
    return round(kwh_month * intensity * 1.18, 2)


class FinOpsWasteClassifier:
    """Combines Lloyd's K-Means clustering, Z-score utilization checks, and FinOps right-sizing."""

    def __init__(self, n_clusters: int = 3):
        self.n_clusters = n_clusters

    def classify_and_segregate(
        self,
        raw_resources: List[Dict[str, Any]],
        feedback_bias: Dict[str, int] | None = None,
    ) -> Dict[str, Any]:
        """Classify resources into FinOps segregation cohorts and aggregate ROI metrics."""
        if not raw_resources:
            return {
                "resources": [],
                "clusters": {},
                "summary": {
                    "total_resources": 0,
                    "waste_count": 0,
                    "optimal_count": 0,
                    "total_monthly_spend": 0.0,
                    "total_monthly_savings": 0.0,
                    "total_annual_savings": 0.0,
                    "total_co2_reduction_kg": 0.0,
                    "waste_percentage": 0.0,
                },
            }

        bias_map = feedback_bias or {}
        feature_vectors = [
            (
                float(item["cpu_avg"]),
                float(item["memory_avg"]),
                math.log1p(max(0, int(item.get("disk_iops", 0)))),
                float(item["monthly_cost"]),
            )
            for item in raw_resources
        ]
        cluster_labels = _run_lloyds_kmeans(feature_vectors, k=self.n_clusters)

        classified: List[Dict[str, Any]] = []
        cluster_buckets: Dict[str, int] = {"cluster_0": 0, "cluster_1": 0, "cluster_2": 0}
        total_monthly_spend = 0.0
        total_monthly_savings = 0.0
        total_co2_reduction = 0.0
        waste_count = 0

        for idx, row in enumerate(raw_resources):
            res_id = str(row["resource_id"])
            res_type = str(row["resource_type"])
            cpu = float(row["cpu_avg"])
            mem = float(row["memory_avg"])
            disk_iops = int(row.get("disk_iops", 0))
            cost = float(row["monthly_cost"])
            status = str(row["status"])
            sku = str(row["sku"])
            region = str(row["region"])
            cluster_id = int(cluster_labels[idx])
            cluster_buckets[f"cluster_{cluster_id}"] = cluster_buckets.get(f"cluster_{cluster_id}", 0) + 1

            bias = max(-10, min(10, bias_map.get(res_id, 0)))

            if any(tok in status for tok in ("Deallocated", "Deleted", "Resized")):
                classification = "OPTIMIZED"
                action = "RETAIN"
                potential_savings = 0.0
                waste_score = 0
                rationale = f"Resource already remediated ({status}). Savings locked."
                tag_color = "blue"
                co2_potential = 0.0
            elif any(tok in res_type for tok in ("Unattached", "Unassociated")) or any(
                tok in status for tok in ("Unattached", "Unassociated")
            ):
                classification = "ORPHANED_STORAGE"
                action = "DELETE"
                potential_savings = round(cost, 2)
                waste_score = max(0, min(100, 96 + bias))
                rationale = f"Orphaned {res_type} incurring ${cost:.2f}/mo with zero active attachment."
                tag_color = "purple"
                waste_count += 1
                total_monthly_savings += potential_savings
                co2_potential = estimate_monthly_co2_kg(region, cost, cpu)
                total_co2_reduction += co2_potential
            elif cpu < 5.0 and mem < 10.0:
                classification = "IDLE_WASTE"
                action = "DEALLOCATE"
                potential_savings = round(cost, 2)
                waste_score = max(5, min(100, int(94 - (cpu * 2)) + bias))
                rationale = (
                    f"Zombie compute workload ({cpu:.1f}% CPU, {mem:.1f}% RAM, {disk_iops} IOPS). "
                    f"KMeans Cluster #{cluster_id} recommends DEALLOCATE."
                )
                tag_color = "red"
                waste_count += 1
                total_monthly_savings += potential_savings
                co2_potential = estimate_monthly_co2_kg(region, cost, cpu)
                total_co2_reduction += co2_potential
            elif cpu < 25.0:
                classification = "OVERPROVISIONED"
                action = "RESIZE"
                target_cost = 30.37 if "Standard_" in sku else round(cost * 0.4, 2)
                potential_savings = round(max(0.0, cost - target_cost), 2)
                waste_score = max(10, min(95, int(76 - (cpu * 1.5)) + bias))
                target_sku = "Standard_B2s" if "Standard_" in sku else f"{sku}-small"
                rationale = (
                    f"Overprovisioned {sku} at {cpu:.1f}% CPU & {mem:.1f}% RAM. "
                    f"Right-size to {target_sku} for ${potential_savings:.2f}/mo savings."
                )
                tag_color = "orange"
                waste_count += 1
                total_monthly_savings += potential_savings
                co2_potential = round(estimate_monthly_co2_kg(region, potential_savings, cpu), 2)
                total_co2_reduction += co2_potential
            else:
                classification = "OPTIMAL"
                action = "RETAIN"
                potential_savings = 0.0
                waste_score = max(0, min(40, int(18 - (cpu * 0.1))))
                rationale = (
                    f"Healthy SLA utilization ({cpu:.1f}% CPU, {mem:.1f}% RAM) in Cluster #{cluster_id}."
                )
                tag_color = "green"
                co2_potential = 0.0

            total_monthly_spend += cost
            classified.append(
                {
                    "resource_id": res_id,
                    "azure_resource_id": row.get("azure_resource_id", ""),
                    "resource_type": res_type,
                    "provider": row["provider"],
                    "region": region,
                    "sku": sku,
                    "pricing_tier": row.get("pricing_tier", "Standard"),
                    "cpu_avg": round(cpu, 2),
                    "memory_avg": round(mem, 2),
                    "disk_iops": disk_iops,
                    "status": status,
                    "monthly_cost": round(cost, 2),
                    "cluster_id": cluster_id,
                    "classification": classification,
                    "tag_color": tag_color,
                    "recommended_action": action,
                    "potential_monthly_savings": potential_savings,
                    "co2_potential_kg": co2_potential,
                    "waste_score": waste_score,
                    "rationale": rationale,
                }
            )

        classified.sort(key=lambda x: (x["potential_monthly_savings"], x["waste_score"]), reverse=True)
        total_resources = len(classified)
        waste_pct = round((waste_count / total_resources) * 100, 1) if total_resources else 0.0

        return {
            "resources": classified,
            "clusters": cluster_buckets,
            "summary": {
                "total_resources": total_resources,
                "waste_count": waste_count,
                "optimal_count": total_resources - waste_count,
                "total_monthly_spend": round(total_monthly_spend, 2),
                "total_monthly_savings": round(total_monthly_savings, 2),
                "total_annual_savings": round(total_monthly_savings * 12, 2),
                "total_co2_reduction_kg": round(total_co2_reduction, 2),
                "waste_percentage": waste_pct,
            },
        }
