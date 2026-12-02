"""CLI ASGI entrypoint for AI Cloud Waste Optimizer."""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.main import app


def main() -> None:
    settings = get_settings()
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=False, log_level=settings.log_level.lower())


if __name__ == "__main__":
    main()
