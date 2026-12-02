"""FastAPI router definitions, Pydantic v2 validation schemas, and HTTP endpoints."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.ai_advisor import generate_finops_brief
from app.logger import get_logger
from app.security import create_access_token, hash_password, require_auth, require_operator, verify_password

logger = get_logger(__name__)
router = APIRouter()
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=48, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["operator", "viewer"] = "operator"


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=48)
    password: str = Field(..., min_length=1, max_length=128)


class DemoAuthRequest(BaseModel):
    role: Literal["operator", "viewer"] = "operator"


class ActionRequest(BaseModel):
    resource_id: str = Field(..., min_length=2, max_length=96, pattern=r"^[a-zA-Z0-9_.:-]+$")
    action: Literal["DEALLOCATE", "RESIZE", "DELETE", "RETAIN"]


class FeedbackRequest(BaseModel):
    resource_id: str = Field(..., min_length=2, max_length=96, pattern=r"^[a-zA-Z0-9_.:-]+$")
    action: Literal["DEALLOCATE", "RESIZE", "DELETE", "RETAIN"]
    feedback: Literal["accepted", "rejected", "bulk_approved"] = "accepted"


class ResourceCreateRequest(BaseModel):
    resource_id: str = Field(..., min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    provider: Literal["Microsoft Azure", "AWS", "Google Cloud"] = "Microsoft Azure"
    resource_type: str = Field(default="Virtual Machine", min_length=2, max_length=64)
    region: str = Field(default="eastus", min_length=2, max_length=32, pattern=r"^[a-z0-9-]+$")
    sku: str = Field(default="Standard_D4s_v5", min_length=2, max_length=64)
    cpu_avg: float = Field(..., ge=0.0, le=100.0)
    memory_avg: float = Field(..., ge=0.0, le=100.0)
    disk_iops: int = Field(default=25, ge=0, le=500000)
    status: Literal["Running", "Stopped", "Unattached", "Unassociated"] = "Running"
    monthly_cost: float = Field(..., gt=0.0, le=500000.0)


class AdvisorRequest(BaseModel):
    focus: Optional[str] = Field(default="", max_length=200)


@router.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/health")
@router.get("/api/healthz")
def healthz(request: Request) -> dict:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "env": settings.app_env,
    }


@router.get("/healthz")
@router.get("/api/readyz")
def readyz(request: Request) -> dict:
    storage = request.app.state.storage
    try:
        stats = storage.get_health_stats()
    except sqlite3.Error as exc:
        logger.error("Readiness check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Database unreachable") from exc
    return {"status": "ready", "database": "sqlite-wal", **stats}


@router.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request) -> dict:
    storage = request.app.state.storage
    settings = request.app.state.settings
    if storage.get_user(payload.username) is not None:
        raise HTTPException(status_code=409, detail="Username already exists")
    created = storage.create_user(payload.username, hash_password(payload.password), payload.role)
    token = create_access_token(created["username"], created["role"], settings.jwt_secret, settings.jwt_ttl_seconds)
    logger.info("Registered FinOps user", extra={"extra": {"user": created["username"], "role": created["role"]}})
    return {"access_token": token, "token_type": "bearer", "user": created}


@router.post("/api/auth/login")
def login(payload: LoginRequest, request: Request) -> dict:
    storage = request.app.state.storage
    settings = request.app.state.settings
    user = storage.get_user(payload.username)
    if user is None or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_access_token(user["username"], user["role"], settings.jwt_secret, settings.jwt_ttl_seconds)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"username": user["username"], "role": user["role"]},
    }


@router.post("/api/auth/demo")
def demo_auth(payload: DemoAuthRequest, request: Request) -> dict:
    settings = request.app.state.settings
    username = f"finops-{payload.role}"
    token = create_access_token(username, payload.role, settings.jwt_secret, settings.jwt_ttl_seconds)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"username": username, "role": payload.role},
    }


@router.get("/recommendations")
@router.get("/api/resources")
def get_resources(request: Request, user: dict = Depends(require_auth)) -> dict:
    cloud_mgr = request.app.state.cloud_manager
    classifier = request.app.state.classifier
    storage = request.app.state.storage

    raw = cloud_mgr.fetch_resources()
    feedback_bias = storage.get_feedback_bias()
    segregated = classifier.classify_and_segregate(raw, feedback_bias=feedback_bias)
    storage.record_scan_snapshot(segregated["summary"], segregated["clusters"])
    return {
        "status": "success",
        "operator": user["sub"],
        "azure": cloud_mgr.get_connection_status(),
        "summary": segregated["summary"],
        "clusters": segregated["clusters"],
        "results": segregated["resources"],
    }


@router.post("/api/resources", status_code=status.HTTP_201_CREATED)
def create_resource(
    payload: ResourceCreateRequest,
    request: Request,
    user: dict = Depends(require_operator),
) -> dict:
    storage = request.app.state.storage
    created = storage.upsert_resource(payload.model_dump(), is_custom=True)
    logger.info(
        "Registered custom cloud resource",
        extra={"extra": {"user": user["sub"], "resource_id": payload.resource_id}},
    )
    return {"success": True, "resource": created}


@router.post("/api/action")
def execute_action(
    payload: ActionRequest,
    request: Request,
    user: dict = Depends(require_operator),
) -> dict:
    cloud_mgr = request.app.state.cloud_manager
    result = cloud_mgr.execute_action(
        resource_id=payload.resource_id,
        action=payload.action,
        actor=user["sub"],
        feedback_type="accepted",
    )
    if result is None:
        raise HTTPException(status_code=404, detail=f"Resource '{payload.resource_id}' not found")
    return result


@router.post("/api/optimize-all")
def optimize_all(request: Request, user: dict = Depends(require_operator)) -> dict:
    cloud_mgr = request.app.state.cloud_manager
    classifier = request.app.state.classifier
    storage = request.app.state.storage

    raw = cloud_mgr.fetch_resources()
    segregated = classifier.classify_and_segregate(raw, feedback_bias=storage.get_feedback_bias())
    executed = []
    for item in segregated["resources"]:
        action = item.get("recommended_action")
        if action and action != "RETAIN":
            out = cloud_mgr.execute_action(
                resource_id=item["resource_id"],
                action=action,
                actor=user["sub"],
                feedback_type="bulk_approved",
            )
            if out:
                executed.append(out)

    total_saved = round(sum(e["monthly_savings"] for e in executed), 2)
    return {
        "success": True,
        "executed_count": len(executed),
        "monthly_savings_reclaimed": total_saved,
        "message": f"Executed {len(executed)} FinOps actions saving ${total_saved:.2f}/mo.",
        "actions": executed,
    }


@router.post("/api/reset")
def reset_simulation(request: Request, user: dict = Depends(require_operator)) -> dict:
    storage = request.app.state.storage
    restored = storage.reset_resources_to_baseline()
    storage.record_audit_event(
        actor=user["sub"],
        resource_id="*",
        provider="Multi-Cloud",
        action="RESET",
        previous_cost=0.0,
        new_cost=0.0,
        co2_saved_kg=0.0,
        feedback_type="accepted",
        rationale=f"Baseline restored across {restored} cloud resource(s).",
    )
    return {"success": True, "restored_count": restored, "message": "Environment baseline reset."}


@router.post("/api/feedback")
def submit_feedback(
    payload: FeedbackRequest,
    request: Request,
    user: dict = Depends(require_auth),
) -> dict:
    storage = request.app.state.storage
    res = storage.get_resource(payload.resource_id)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Resource '{payload.resource_id}' not found")
    entry = storage.record_audit_event(
        actor=user["sub"],
        resource_id=payload.resource_id,
        provider=res["provider"],
        action=payload.action,
        previous_cost=float(res["monthly_cost"]),
        new_cost=float(res["monthly_cost"]),
        co2_saved_kg=0.0,
        feedback_type=payload.feedback,
        rationale=f"Operator feedback logged ({payload.feedback}) for {payload.action}.",
    )
    return {"success": True, "recorded": entry}


@router.get("/api/trends")
def get_trends(request: Request, user: dict = Depends(require_auth)) -> dict:
    cloud_mgr = request.app.state.cloud_manager
    classifier = request.app.state.classifier
    storage = request.app.state.storage

    raw = cloud_mgr.fetch_resources()
    segregated = classifier.classify_and_segregate(raw, feedback_bias=storage.get_feedback_bias())
    stats = storage.get_health_stats()
    current_spend = segregated["summary"]["total_monthly_spend"]
    current_waste = segregated["summary"]["total_monthly_savings"]

    trends = [
        {"month": "Jul", "cloud_spend": 2450.0, "waste_cost": 890.0, "savings": 0.0},
        {"month": "Aug", "cloud_spend": 2620.0, "waste_cost": 940.0, "savings": 120.0},
        {"month": "Sep", "cloud_spend": 2510.0, "waste_cost": 850.0, "savings": 310.0},
        {"month": "Oct", "cloud_spend": 2300.0, "waste_cost": 670.0, "savings": 540.0},
        {"month": "Nov", "cloud_spend": 2180.0, "waste_cost": 590.0, "savings": 680.0},
        {
            "month": "Dec (Live)",
            "cloud_spend": round(current_spend, 2),
            "waste_cost": round(current_waste, 2),
            "savings": round(stats["cumulative_savings_logged"], 2),
        },
    ]
    return {"trends": trends}


@router.get("/api/audit")
def list_audit(
    request: Request,
    limit: int = Query(default=40, ge=1, le=200),
    user: dict = Depends(require_auth),
) -> dict:
    events = request.app.state.storage.list_audit_events(limit=limit)
    return {"events": events, "count": len(events)}


@router.post("/api/advisor")
async def finops_advisor(
    payload: AdvisorRequest,
    request: Request,
    user: dict = Depends(require_auth),
) -> dict:
    cloud_mgr = request.app.state.cloud_manager
    classifier = request.app.state.classifier
    storage = request.app.state.storage
    settings = request.app.state.settings

    raw = cloud_mgr.fetch_resources()
    segregated = classifier.classify_and_segregate(raw, feedback_bias=storage.get_feedback_bias())
    brief = await generate_finops_brief(
        settings=settings,
        summary=segregated["summary"],
        resources=segregated["resources"],
        focus=payload.focus or "",
    )
    return {"status": "success", "advisor": brief}


@router.get("/api/azure/status")
def get_azure_status(request: Request, user: dict = Depends(require_auth)) -> dict:
    return request.app.state.cloud_manager.get_connection_status()


@router.get("/api/metrics")
def get_metrics(request: Request, user: dict = Depends(require_auth)) -> dict:
    storage = request.app.state.storage
    cloud_mgr = request.app.state.cloud_manager
    classifier = request.app.state.classifier

    stats = storage.get_health_stats()
    segregated = classifier.classify_and_segregate(cloud_mgr.fetch_resources())
    return {
        "service": request.app.state.settings.app_name,
        "version": request.app.state.settings.app_version,
        **stats,
        **segregated["summary"],
    }
