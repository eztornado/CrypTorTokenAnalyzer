"""Read-only web UI: FastAPI API + built React SPA (see ``cta.web.app``)."""

from __future__ import annotations

from cta.web.app import create_app

__all__ = ["create_app"]
