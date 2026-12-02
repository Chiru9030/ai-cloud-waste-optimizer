#!/usr/bin/env bash
set -euo pipefail

# Ubuntu/Debian VM bootstrap for AI Cloud Waste Optimizer v1.0.0
APP_DIR="/opt/ai-cloud-waste-optimizer"
sudo mkdir -p "$APP_DIR/data"
sudo cp -r app static main.py requirements.txt .env.example "$APP_DIR/"
cd "$APP_DIR"

python3 -m venv .venv
./.venv/bin/pip install --no-cache-dir -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  JWT_VAL="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  echo "JWT_SECRET=${JWT_VAL}" >> .env
fi

sudo tee /etc/systemd/system/finops-optimizer.service >/dev/null <<'EOF'
[Unit]
Description=AI Cloud Waste Optimizer FinOps API
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/ai-cloud-waste-optimizer
EnvironmentFile=/opt/ai-cloud-waste-optimizer/.env
ExecStart=/opt/ai-cloud-waste-optimizer/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 5001
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now finops-optimizer.service
