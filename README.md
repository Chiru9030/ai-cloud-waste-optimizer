# AI Cloud Waste Optimizer v1.0.0

![Version](https://img.shields.io/badge/version-v1.0.0-0ea5e9?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Non--Root%20Read--Only-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-Hardened%20Manifests-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-10b981?style=for-the-badge)

Autonomous **Cloud FinOps Telemetry Classifier & Waste Remediation Gateway** supporting **Microsoft Azure**, **AWS**, and **Google Cloud** workloads with **Lloyd's K-Means Clustering**, **CO2e Carbon Accounting**, **SQLite WAL Persistence**, and a **CSP-Hardened Web Dashboard + Chrome Extension**.

---

## Live Interactive Demo

![AI Cloud Waste Optimizer Demo](docs/demo.gif)

<details>
<summary>Full-Resolution FinOps Telemetry Console Screenshot</summary>

![AI Cloud Waste Optimizer Console](docs/screenshot.png)

</details>

---

## System Architecture

```mermaid
flowchart TD
    UI["FinOps Console UI (CSP + jQuery 3.7.1)"] -->|"Bearer JWT + Zod/Pydantic JSON"| API["FastAPI Gateway (app/api.py)"]
    EXT["Chrome Extension (DOM-Safe extension/)"] -->|"Configurable Endpoint + Bearer Auth"| API
    API -->|"HS256 Auth + RBAC + Rate Limit"| SEC["Security Layer (app/security.py)"]
    API --> MGR["Cloud Resource Manager (app/cloud_manager.py)"]
    MGR -->|"Optional Live Azure Compute/Monitor SDK"| AZ["Microsoft Azure Cloud API"]
    MGR -->|"Persist Inventory & State"| DB[("SQLite WAL / PostgreSQL\n(app/storage.py)")]
    MGR --> ENG["Lloyd's K-Means & Carbon Engine (app/finops_engine.py)"]
    API --> ADV["FinOps Executive Advisor (app/ai_advisor.py)"]
    ADV -->|"Optional Keyed LLM"| GEM["Google Gemini Pro API"]
    ADV -->|"Offline Deterministic Fallback"| RUN["Azure CLI Remediation Runbook"]
```

---

## Key Engineering Capabilities

- **Mathematical Lloyd's K-Means Clustering (`k=3`)**: Z-score normalizes `(CPU %, RAM %, log1p(IOPS), Monthly Cost)` across workloads without external bloat, paired with multi-factor heuristics (`IDLE_WASTE`, `OVERPROVISIONED`, `ORPHANED_STORAGE`, `OPTIMAL`, `OPTIMIZED`).
- **Carbon Footprint Reduction Tracking**: Estimates monthly compute wattage and regional grid carbon intensity (`kg CO2e/mo`) saved per deallocation or resize action.
- **Role-Based Access & Security Hardening**: Scrypt password hashing, HMAC-SHA256 JWT tokens (`operator` / `viewer` RBAC), strict sliding-window rate limiting, non-wildcard CORS, and strict `Content-Security-Policy` headers (`0` `innerHTML` sinks across dashboard & extension).
- **Durable Audit Ledger & Trends**: Every `DEALLOCATE`, `RESIZE`, `DELETE`, `RESET`, and admin feedback action persists atomically in SQLite WAL (`DATA_DIR/finops.db`).
- **Optional Live Cloud & AI Integrations**: Connects cleanly to live Microsoft Azure Subscriptions (`AZURE_SUBSCRIPTION_ID`) and Google Gemini Pro (`GEMINI_API_KEY`) while providing full deterministic offline operation out of the box.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **API & Runtime** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, HTTPX |
| **ML & Analytics** | Pure-Python Standardized Lloyd's K-Means (`k=3`), Multi-Factor Cost & CO2e Modeler |
| **Persistence** | SQLite WAL Mode (`finops.db`), Configurable `DATABASE_URL` |
| **Frontend & Extension** | Semantic HTML5/CSS3, Canvas 2D Charts, jQuery 3.7.1 (SRI), Chrome MV3 Extension |
| **Security & Testing** | Scrypt + HMAC-SHA256 JWT, RBAC, Sliding Rate Limiter, CSP Headers, Pytest |
| **Deployment** | Non-Root Read-Only Docker (`UID 1000`), Docker Compose, Kubernetes, Render, Ubuntu VM |

---

## Setup & Deployment

### Local Development
```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest
python main.py
```
Open `http://127.0.0.1:5001` and click **Demo Operator Sign-In** (or authenticate via `POST /api/auth/login`).

### Docker & Docker Compose (Non-Root + Read-Only RootFS)
```bash
docker compose up --build -d
curl -s http://127.0.0.1:5001/api/healthz
```
The container runs as `finops` (`UID 1000`), mounts `/app/data` cleanly, and ships with a built-in `HEALTHCHECK`.

### Kubernetes & Cloud Deploy
- **Kubernetes**: Apply hardened manifests (`runAsNonRoot`, `readOnlyRootFilesystem`, liveness/readiness probes) under [k8s/](k8s/deployment.yaml):
  ```bash
  kubectl apply -f k8s/namespace.yaml -f k8s/configmap.yaml -f k8s/deployment.yaml -f k8s/service.yaml
  ```
- **Render**: Deploy directly using [render.yaml](render.yaml).
- **Ubuntu/Debian VM**: Run [deploy/vm/bootstrap.sh](deploy/vm/bootstrap.sh) to provision `systemd` + Uvicorn.

---

## API Overview

| Endpoint | Auth | Purpose |
| :--- | :--- | :--- |
| `GET /api/healthz`, `GET /api/readyz` | Public | Liveness & SQLite database readiness probe |
| `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/demo` | Public | Issue JWT Bearer tokens (`operator` / `viewer`) |
| `GET /recommendations`, `GET /api/resources` | Bearer | Run Lloyd's K-Means scan & return cost/CO2e breakdown |
| `POST /api/resources` | Operator | Ingest custom Azure, AWS, or GCP workload telemetry |
| `POST /api/action`, `POST /api/optimize-all`, `POST /api/reset` | Operator | Execute single/bulk remediation or restore baseline |
| `POST /api/advisor` | Bearer | Generate FinOps CLI runbook (Gemini Pro or deterministic) |
| `GET /api/audit`, `GET /api/trends`, `GET /api/metrics` | Bearer | Audit ledger, 6-month trend series, & operational metrics |

---

## Testing & Verification

```bash
pytest -v
```
Tests verify authentication/RBAC enforcement, Pydantic bounds checking, K-Means classification, SQLite WAL persistence across app restarts, bulk optimization, baseline resets, and security headers.

Licensed under the [MIT License](LICENSE).
