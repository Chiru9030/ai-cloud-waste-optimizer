"""End-to-end test suite for AI Cloud Waste Optimizer v1.0.0."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.finops_engine import FinOpsWasteClassifier
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        app_env="test",
        data_dir=tmp_path,
        jwt_secret="test-signing-key-finops-v1-32bytes!",
        rate_limit_per_min=500,
    )
    app = create_app(custom_settings=settings)
    return TestClient(app)


def test_health_and_security_headers(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.get("/api/healthz")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in res.headers["content-security-policy"]

    ready = client.get("/api/readyz")
    assert ready.status_code == 200
    assert ready.json()["resources"] == 8


def test_auth_rbac_and_protected_routes(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Unauthenticated access is denied
    unauth = client.get("/recommendations")
    assert unauth.status_code == 401

    # Register viewer and confirm mutation forbidden
    reg_viewer = client.post(
        "/api/auth/register",
        json={"username": "auditor_ro", "password": "StrongPassword!123", "role": "viewer"},
    )
    assert reg_viewer.status_code == 201
    viewer_token = reg_viewer.json()["access_token"]

    denied = client.post(
        "/api/action",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"resource_id": "az-vm-dev-worker-02", "action": "DEALLOCATE"},
    )
    assert denied.status_code == 403

    # Demo operator sign-in succeeds and allows read/write
    demo = client.post("/api/auth/demo", json={"role": "operator"})
    assert demo.status_code == 200
    op_token = demo.json()["access_token"]
    ok = client.get("/recommendations", headers={"Authorization": f"Bearer {op_token}"})
    assert ok.status_code == 200
    assert len(ok.json()["results"]) == 8


def test_kmeans_segregation_and_persistence_across_restart(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    token = client.post("/api/auth/demo", json={"role": "operator"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Inspect baseline recommendations
    scan = client.get("/recommendations", headers=headers).json()
    assert scan["summary"]["waste_count"] >= 5
    classes = {item["classification"] for item in scan["results"]}
    assert {"IDLE_WASTE", "OVERPROVISIONED", "ORPHANED_STORAGE", "OPTIMAL"}.issubset(classes)

    # Execute single remediation
    action_res = client.post(
        "/api/action",
        headers=headers,
        json={"resource_id": "az-vm-dev-worker-02", "action": "DEALLOCATE"},
    )
    assert action_res.status_code == 200
    assert action_res.json()["monthly_savings"] == 292.0

    # Recreate app over the same SQLite directory to verify durability
    restarted = _make_client(tmp_path)
    after_scan = restarted.get("/recommendations", headers=headers).json()
    target = next(r for r in after_scan["results"] if r["resource_id"] == "az-vm-dev-worker-02")
    assert target["classification"] == "OPTIMIZED"
    assert target["monthly_cost"] == 0.0

    # Verify audit trail persisted
    audit = restarted.get("/api/audit", headers=headers).json()
    assert audit["count"] >= 1
    assert audit["events"][0]["resource_id"] == "az-vm-dev-worker-02"


def test_custom_resource_validation_bulk_optimize_and_advisor(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    token = client.post("/api/auth/demo", json={"role": "operator"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Invalid range rejected by Pydantic
    bad = client.post(
        "/api/resources",
        headers=headers,
        json={
            "resource_id": "bad_vm_1",
            "cpu_avg": 140.0,
            "memory_avg": 50.0,
            "monthly_cost": 99.0,
        },
    )
    assert bad.status_code == 422

    # Valid multi-cloud AWS workload ingested and flagged idle
    good = client.post(
        "/api/resources",
        headers=headers,
        json={
            "resource_id": "aws-zombie-batch-9",
            "provider": "AWS",
            "region": "us-east-1",
            "sku": "t3.xlarge",
            "cpu_avg": 1.8,
            "memory_avg": 4.2,
            "disk_iops": 3,
            "monthly_cost": 121.18,
        },
    )
    assert good.status_code == 201

    adv = client.post("/api/advisor", headers=headers, json={"focus": "zombie compute"}).json()
    assert adv["advisor"]["engine"] == "deterministic-finops-advisor"
    assert len(adv["advisor"]["recommended_cli_runbook"]) >= 1

    bulk = client.post("/api/optimize-all", headers=headers).json()
    assert bulk["success"] is True
    assert bulk["executed_count"] >= 5

    reset = client.post("/api/reset", headers=headers).json()
    assert reset["restored_count"] == 9


def test_classifier_unit_edge_cases() -> None:
    clf = FinOpsWasteClassifier(n_clusters=3)
    empty = clf.classify_and_segregate([])
    assert empty["summary"]["total_resources"] == 0
    assert empty["resources"] == []
