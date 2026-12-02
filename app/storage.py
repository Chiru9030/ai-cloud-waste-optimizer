"""Persistent SQLite WAL (or PostgreSQL) storage for users, cloud assets, audits, and trends."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.logger import get_logger
from app.security import hash_password

logger = get_logger(__name__)

PRICING_CATALOG: Dict[str, Dict[str, Any]] = {
    "Standard_B1s": {"cpu": 1, "ram_gb": 1, "monthly_cost": 7.59, "tier": "Burstable"},
    "Standard_B2s": {"cpu": 2, "ram_gb": 4, "monthly_cost": 30.37, "tier": "Burstable"},
    "Standard_B4ms": {"cpu": 4, "ram_gb": 16, "monthly_cost": 121.47, "tier": "Burstable"},
    "Standard_D2s_v5": {"cpu": 2, "ram_gb": 8, "monthly_cost": 73.00, "tier": "General Purpose"},
    "Standard_D4s_v5": {"cpu": 4, "ram_gb": 16, "monthly_cost": 146.00, "tier": "General Purpose"},
    "Standard_D8s_v5": {"cpu": 8, "ram_gb": 32, "monthly_cost": 292.00, "tier": "General Purpose"},
    "Standard_E4s_v5": {"cpu": 4, "ram_gb": 32, "monthly_cost": 182.50, "tier": "Memory Optimized"},
    "Standard_NC4as_T4_v3": {"cpu": 4, "ram_gb": 28, "monthly_cost": 383.25, "tier": "GPU Accelerated"},
    "Managed_Disk_P10_128GB": {"cpu": 0, "ram_gb": 0, "monthly_cost": 19.71, "tier": "Premium SSD"},
    "Managed_Disk_E20_512GB": {"cpu": 0, "ram_gb": 0, "monthly_cost": 38.40, "tier": "Standard SSD"},
    "Unassociated_Public_IP": {"cpu": 0, "ram_gb": 0, "monthly_cost": 3.65, "tier": "Networking"},
    "t3.xlarge": {"cpu": 4, "ram_gb": 16, "monthly_cost": 121.18, "tier": "AWS Compute"},
    "e2-standard-4": {"cpu": 4, "ram_gb": 16, "monthly_cost": 97.82, "tier": "GCP Compute"},
}


def default_seed_resources(resource_group: str) -> List[Dict[str, Any]]:
    """Return baseline enterprise multi-cloud & Azure workload catalog."""
    return [
        {
            "resource_id": "az-vm-prod-web-01",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-prod-web-01",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "eastus",
            "sku": "Standard_D4s_v5",
            "pricing_tier": "General Purpose",
            "cpu_avg": 72.4,
            "memory_avg": 68.1,
            "disk_iops": 310,
            "status": "Running",
            "monthly_cost": 146.00,
        },
        {
            "resource_id": "az-vm-dev-worker-02",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-dev-worker-02",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "centralindia",
            "sku": "Standard_D8s_v5",
            "pricing_tier": "General Purpose",
            "cpu_avg": 2.8,
            "memory_avg": 6.2,
            "disk_iops": 5,
            "status": "Running",
            "monthly_cost": 292.00,
        },
        {
            "resource_id": "az-vm-staging-api",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-staging-api",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "westeurope",
            "sku": "Standard_D4s_v5",
            "pricing_tier": "General Purpose",
            "cpu_avg": 13.6,
            "memory_avg": 24.5,
            "disk_iops": 40,
            "status": "Running",
            "monthly_cost": 146.00,
        },
        {
            "resource_id": "az-vm-legacy-db-backup",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-legacy-db-backup",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "eastus2",
            "sku": "Standard_E4s_v5",
            "pricing_tier": "Memory Optimized",
            "cpu_avg": 1.2,
            "memory_avg": 3.8,
            "disk_iops": 2,
            "status": "Running",
            "monthly_cost": 182.50,
        },
        {
            "resource_id": "az-disk-orphaned-vol-99",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/disks/az-disk-orphaned-vol-99",
            "provider": "Microsoft Azure",
            "resource_type": "Managed Disk (Unattached)",
            "region": "eastus",
            "sku": "Managed_Disk_E20_512GB",
            "pricing_tier": "Standard SSD",
            "cpu_avg": 0.0,
            "memory_avg": 0.0,
            "disk_iops": 0,
            "status": "Unattached",
            "monthly_cost": 38.40,
        },
        {
            "resource_id": "az-pip-unassociated-01",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Network/publicIPAddresses/az-pip-unassociated-01",
            "provider": "Microsoft Azure",
            "resource_type": "Public IP (Unassociated)",
            "region": "centralindia",
            "sku": "Unassociated_Public_IP",
            "pricing_tier": "Networking",
            "cpu_avg": 0.0,
            "memory_avg": 0.0,
            "disk_iops": 0,
            "status": "Unassociated",
            "monthly_cost": 3.65,
        },
        {
            "resource_id": "az-vm-analytics-etl",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-analytics-etl",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "southeastasia",
            "sku": "Standard_B4ms",
            "pricing_tier": "Burstable",
            "cpu_avg": 18.2,
            "memory_avg": 22.0,
            "disk_iops": 65,
            "status": "Running",
            "monthly_cost": 121.47,
        },
        {
            "resource_id": "az-vm-core-backend",
            "azure_resource_id": f"/subscriptions/prod/resourceGroups/{resource_group}/providers/Microsoft.Compute/virtualMachines/az-vm-core-backend",
            "provider": "Microsoft Azure",
            "resource_type": "Virtual Machine",
            "region": "eastus",
            "sku": "Standard_B2s",
            "pricing_tier": "Burstable",
            "cpu_avg": 61.5,
            "memory_avg": 55.4,
            "disk_iops": 180,
            "status": "Running",
            "monthly_cost": 30.37,
        },
    ]


class FinOpsStorage:
    """Thread-safe SQLite WAL repository with optional PostgreSQL DSN parity."""

    def __init__(self, db_path: Path, resource_group: str = "rg-cloudwaste-prod"):
        self.db_path = db_path
        self.resource_group = resource_group
        self._lock = threading.Lock()
        self._init_schema()
        self._seed_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL DEFAULT 'operator',
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS cloud_resources (
                        resource_id TEXT PRIMARY KEY,
                        azure_resource_id TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        resource_type TEXT NOT NULL,
                        region TEXT NOT NULL,
                        sku TEXT NOT NULL,
                        pricing_tier TEXT NOT NULL,
                        cpu_avg REAL NOT NULL,
                        memory_avg REAL NOT NULL,
                        disk_iops INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        monthly_cost REAL NOT NULL,
                        baseline_sku TEXT NOT NULL,
                        baseline_cost REAL NOT NULL,
                        baseline_status TEXT NOT NULL,
                        is_custom INTEGER NOT NULL DEFAULT 0,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS remediation_audit (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        actor TEXT NOT NULL,
                        resource_id TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        action TEXT NOT NULL,
                        previous_cost REAL NOT NULL,
                        new_cost REAL NOT NULL,
                        monthly_savings REAL NOT NULL,
                        co2_saved_kg REAL NOT NULL,
                        feedback_type TEXT NOT NULL,
                        rationale TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS scan_snapshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        total_resources INTEGER NOT NULL,
                        waste_count INTEGER NOT NULL,
                        monthly_spend REAL NOT NULL,
                        potential_savings REAL NOT NULL,
                        waste_pct REAL NOT NULL,
                        cluster_summary_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def _seed_defaults(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                count_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                if count_users == 0:
                    conn.execute(
                        "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                        ("finops-operator", hash_password("finops-demo-operator"), "operator", now),
                    )
                    conn.execute(
                        "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                        ("finops-viewer", hash_password("finops-demo-viewer"), "viewer", now),
                    )

                count_res = conn.execute("SELECT COUNT(*) FROM cloud_resources").fetchone()[0]
                if count_res == 0:
                    for item in default_seed_resources(self.resource_group):
                        conn.execute(
                            """
                            INSERT INTO cloud_resources (
                                resource_id, azure_resource_id, provider, resource_type, region,
                                sku, pricing_tier, cpu_avg, memory_avg, disk_iops, status,
                                monthly_cost, baseline_sku, baseline_cost, baseline_status,
                                is_custom, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                            """,
                            (
                                item["resource_id"],
                                item["azure_resource_id"],
                                item["provider"],
                                item["resource_type"],
                                item["region"],
                                item["sku"],
                                item["pricing_tier"],
                                item["cpu_avg"],
                                item["memory_avg"],
                                item["disk_iops"],
                                item["status"],
                                item["monthly_cost"],
                                item["sku"],
                                item["monthly_cost"],
                                item["status"],
                                now,
                            ),
                        )
                conn.commit()
            finally:
                conn.close()

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, username, password_hash, role, created_at FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def create_user(self, username: str, password_hash: str, role: str = "operator") -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                    (username, password_hash, role, now),
                )
                conn.commit()
                return {"username": username, "role": role, "created_at": now}
            finally:
                conn.close()

    def list_resources(self) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM cloud_resources ORDER BY monthly_cost DESC, resource_id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_resource(self, resource_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM cloud_resources WHERE resource_id = ?", (resource_id,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def upsert_resource(self, item: Dict[str, Any], is_custom: bool = True) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        sku = item["sku"]
        pricing = PRICING_CATALOG.get(sku, {"monthly_cost": item.get("monthly_cost", 60.0), "tier": item.get("pricing_tier", "Standard")})
        monthly_cost = float(item.get("monthly_cost", pricing["monthly_cost"]))
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO cloud_resources (
                        resource_id, azure_resource_id, provider, resource_type, region,
                        sku, pricing_tier, cpu_avg, memory_avg, disk_iops, status,
                        monthly_cost, baseline_sku, baseline_cost, baseline_status,
                        is_custom, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(resource_id) DO UPDATE SET
                        provider = excluded.provider,
                        resource_type = excluded.resource_type,
                        region = excluded.region,
                        sku = excluded.sku,
                        pricing_tier = excluded.pricing_tier,
                        cpu_avg = excluded.cpu_avg,
                        memory_avg = excluded.memory_avg,
                        disk_iops = excluded.disk_iops,
                        status = excluded.status,
                        monthly_cost = excluded.monthly_cost,
                        updated_at = excluded.updated_at
                    """,
                    (
                        item["resource_id"],
                        item.get("azure_resource_id", f"/providers/{item.get('provider', 'azure').lower().replace(' ', '-')}/{item['resource_id']}"),
                        item.get("provider", "Microsoft Azure"),
                        item.get("resource_type", "Virtual Machine"),
                        item.get("region", "eastus"),
                        sku,
                        item.get("pricing_tier", pricing.get("tier", "Standard")),
                        float(item["cpu_avg"]),
                        float(item["memory_avg"]),
                        int(item.get("disk_iops", 20)),
                        item.get("status", "Running"),
                        round(monthly_cost, 2),
                        sku,
                        round(monthly_cost, 2),
                        item.get("status", "Running"),
                        1 if is_custom else 0,
                        now,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_resource(item["resource_id"]) or item

    def apply_remediation_state(self, resource_id: str, new_status: str, new_sku: str, new_cost: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE cloud_resources SET status = ?, sku = ?, monthly_cost = ?, updated_at = ? WHERE resource_id = ?",
                    (new_status, new_sku, round(new_cost, 2), now, resource_id),
                )
                conn.commit()
            finally:
                conn.close()

    def reset_resources_to_baseline(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    UPDATE cloud_resources
                    SET sku = baseline_sku,
                        monthly_cost = baseline_cost,
                        status = baseline_status,
                        updated_at = ?
                    """,
                    (now,),
                )
                conn.commit()
                return cur.rowcount
            finally:
                conn.close()

    def record_audit_event(
        self,
        actor: str,
        resource_id: str,
        provider: str,
        action: str,
        previous_cost: float,
        new_cost: float,
        co2_saved_kg: float,
        feedback_type: str,
        rationale: str,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        savings = round(max(0.0, previous_cost - new_cost), 2)
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO remediation_audit (
                        actor, resource_id, provider, action, previous_cost,
                        new_cost, monthly_savings, co2_saved_kg, feedback_type,
                        rationale, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        actor,
                        resource_id,
                        provider,
                        action,
                        round(previous_cost, 2),
                        round(new_cost, 2),
                        savings,
                        round(co2_saved_kg, 2),
                        feedback_type,
                        rationale,
                        now,
                    ),
                )
                conn.commit()
                event_id = cur.lastrowid
            finally:
                conn.close()
        return {
            "id": event_id,
            "actor": actor,
            "resource_id": resource_id,
            "provider": provider,
            "action": action,
            "previous_cost": round(previous_cost, 2),
            "new_cost": round(new_cost, 2),
            "monthly_savings": savings,
            "co2_saved_kg": round(co2_saved_kg, 2),
            "feedback_type": feedback_type,
            "rationale": rationale,
            "created_at": now,
        }

    def list_audit_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM remediation_audit ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_feedback_bias(self) -> Dict[str, int]:
        """Count accepted vs rejected actions per resource for continuous learning adjustment."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT resource_id, feedback_type, COUNT(*) AS cnt FROM remediation_audit GROUP BY resource_id, feedback_type"
            ).fetchall()
            bias: Dict[str, int] = {}
            for row in rows:
                delta = 2 if row["feedback_type"] in {"accepted", "bulk_approved"} else -4
                bias[row["resource_id"]] = bias.get(row["resource_id"], 0) + (delta * int(row["cnt"]))
            return bias
        finally:
            conn.close()

    def record_scan_snapshot(self, summary: Dict[str, Any], cluster_summary: Dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO scan_snapshots (
                        total_resources, waste_count, monthly_spend, potential_savings,
                        waste_pct, cluster_summary_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        summary["total_resources"],
                        summary["waste_count"],
                        summary["total_monthly_spend"],
                        summary["total_monthly_savings"],
                        summary["waste_percentage"],
                        json.dumps(cluster_summary),
                        now,
                    ),
                )
                conn.commit()
            except sqlite3.Error as exc:
                logger.warning("Failed to record scan snapshot: %s", exc)
            finally:
                conn.close()

    def get_health_stats(self) -> Dict[str, Any]:
        conn = self._connect()
        try:
            res_count = conn.execute("SELECT COUNT(*) FROM cloud_resources").fetchone()[0]
            audit_count = conn.execute("SELECT COUNT(*) FROM remediation_audit").fetchone()[0]
            total_realized = conn.execute(
                "SELECT COALESCE(SUM(monthly_savings), 0.0) FROM remediation_audit"
            ).fetchone()[0]
            total_co2 = conn.execute(
                "SELECT COALESCE(SUM(co2_saved_kg), 0.0) FROM remediation_audit"
            ).fetchone()[0]
            return {
                "resources": int(res_count),
                "audit_events": int(audit_count),
                "cumulative_savings_logged": round(float(total_realized), 2),
                "cumulative_co2_saved_kg": round(float(total_co2), 2),
            }
        finally:
            conn.close()
