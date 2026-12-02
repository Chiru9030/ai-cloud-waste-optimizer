"""Multi-cloud resource manager combining SQLite persistence and optional live Azure SDK."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from app.config import Settings
from app.finops_engine import estimate_monthly_co2_kg
from app.logger import get_logger
from app.storage import PRICING_CATALOG, FinOpsStorage

logger = get_logger(__name__)


class CloudResourceManager:
    """Manages cloud inventory, live optional Azure Compute/Monitor hooks, and remediation state."""

    def __init__(self, settings: Settings, storage: FinOpsStorage):
        self.settings = settings
        self.storage = storage
        self.is_connected = False
        self.connection_mode = "FinOps Simulation & Persistent Telemetry Mode"
        self.compute_client = None
        self.monitor_client = None
        self._init_azure_sdk()

    def _init_azure_sdk(self) -> None:
        if not self.settings.azure_subscription_id:
            logger.info("No live AZURE_SUBSCRIPTION_ID configured; operating in persistent simulation mode")
            return
        try:
            from azure.identity import ClientSecretCredential, DefaultAzureCredential
            from azure.mgmt.compute import ComputeManagementClient
            from azure.mgmt.monitor import MonitorManagementClient

            if (
                self.settings.azure_client_id
                and self.settings.azure_client_secret
                and self.settings.azure_tenant_id
            ):
                cred = ClientSecretCredential(
                    tenant_id=self.settings.azure_tenant_id,
                    client_id=self.settings.azure_client_id,
                    client_secret=self.settings.azure_client_secret,
                )
            else:
                cred = DefaultAzureCredential()

            self.compute_client = ComputeManagementClient(cred, self.settings.azure_subscription_id)
            self.monitor_client = MonitorManagementClient(cred, self.settings.azure_subscription_id)
            self.is_connected = True
            sub_prefix = self.settings.azure_subscription_id[:8]
            self.connection_mode = f"Live Azure SDK Connected (Sub: {sub_prefix}...)"
            logger.info("Connected Azure SDK telemetry client")
        except ImportError as exc:
            logger.warning("Azure SDK libraries absent (%s); falling back to persistent engine", exc)
        except Exception as exc:
            logger.warning("Azure SDK connection error (%s); falling back to persistent engine", exc)

    def get_connection_status(self) -> Dict[str, Any]:
        return {
            "is_connected": self.is_connected,
            "mode": self.connection_mode,
            "provider": "Microsoft Azure / Multi-Cloud",
            "subscription_id": self.settings.azure_subscription_id or "sub-finops-persistent-v1",
            "resource_group": self.settings.azure_resource_group,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def fetch_resources(self) -> List[Dict[str, Any]]:
        """Sync live Azure VMs if connected, then return persistent inventory."""
        if self.is_connected and self.compute_client is not None:
            try:
                self._sync_live_azure_vms()
            except Exception as exc:
                logger.warning("Live Azure query failed (%s); serving persisted inventory", exc)
        return self.storage.list_resources()

    def _sync_live_azure_vms(self) -> None:
        vms = self.compute_client.virtual_machines.list(self.settings.azure_resource_group)
        for vm in vms:
            vm_name = getattr(vm, "name", None) or "azure-vm"
            vm_size = (
                vm.hardware_profile.vm_size
                if getattr(vm, "hardware_profile", None) and vm.hardware_profile.vm_size
                else "Standard_B2s"
            )
            pricing = PRICING_CATALOG.get(vm_size, {"monthly_cost": 50.0, "tier": "Standard"})
            self.storage.upsert_resource(
                {
                    "resource_id": vm_name,
                    "azure_resource_id": getattr(vm, "id", f"/azure/{vm_name}"),
                    "provider": "Microsoft Azure",
                    "resource_type": "Virtual Machine",
                    "region": getattr(vm, "location", "eastus"),
                    "sku": vm_size,
                    "pricing_tier": pricing["tier"],
                    "cpu_avg": 15.0,
                    "memory_avg": 32.0,
                    "disk_iops": 40,
                    "status": "Running",
                    "monthly_cost": pricing["monthly_cost"],
                },
                is_custom=True,
            )

    def execute_action(
        self,
        resource_id: str,
        action: str,
        actor: str,
        feedback_type: str = "accepted",
    ) -> Dict[str, Any] | None:
        """Persist remediation outcome and write an immutable audit entry."""
        existing = self.storage.get_resource(resource_id)
        if existing is None:
            return None

        normalized = action.upper()
        prev_cost = float(existing["monthly_cost"])
        prev_sku = str(existing["sku"])
        cpu = float(existing["cpu_avg"])
        region = str(existing["region"])
        provider = str(existing["provider"])

        if normalized in {"DEALLOCATE", "DELETE"}:
            new_status = "Deallocated / Stopped" if normalized == "DEALLOCATE" else "Deleted"
            new_sku = prev_sku
            new_cost = 0.0
            msg = (
                f"{resource_id} ({provider}) moved to '{new_status}'. "
                f"Monthly charge reduced from ${prev_cost:.2f} to $0.00/mo."
            )
        elif normalized == "RESIZE":
            new_sku = "Standard_B2s" if "Standard_" in prev_sku else f"{prev_sku}-small"
            new_cost = float(PRICING_CATALOG.get(new_sku, {}).get("monthly_cost", round(prev_cost * 0.4, 2)))
            new_status = f"Resized to {new_sku}"
            msg = (
                f"{resource_id} right-sized from {prev_sku} to {new_sku}. "
                f"Monthly spend dropped from ${prev_cost:.2f} to ${new_cost:.2f}/mo."
            )
        else:
            new_status = str(existing["status"])
            new_sku = prev_sku
            new_cost = prev_cost
            msg = f"{resource_id} retained in SLA-compliant state (${new_cost:.2f}/mo)."

        self.storage.apply_remediation_state(resource_id, new_status, new_sku, new_cost)
        savings = round(max(0.0, prev_cost - new_cost), 2)
        co2_saved = round(estimate_monthly_co2_kg(region, savings, cpu), 2) if savings > 0 else 0.0
        audit_entry = self.storage.record_audit_event(
            actor=actor,
            resource_id=resource_id,
            provider=provider,
            action=normalized,
            previous_cost=prev_cost,
            new_cost=new_cost,
            co2_saved_kg=co2_saved,
            feedback_type=feedback_type,
            rationale=msg,
        )
        return {
            "success": True,
            "resource_id": resource_id,
            "action": normalized,
            "previous_cost": round(prev_cost, 2),
            "new_cost": round(new_cost, 2),
            "monthly_savings": savings,
            "co2_saved_kg": co2_saved,
            "message": msg,
            "audit_event": audit_entry,
        }
