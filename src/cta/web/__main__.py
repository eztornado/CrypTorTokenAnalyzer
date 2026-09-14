"""`python -m cta.web` — run the dashboard server."""

from __future__ import annotations

import uvicorn

from cta.config import load_settings
from cta.web.app import create_app


def main() -> None:
    settings = load_settings()
    uvicorn.run(
        create_app(settings=settings),
        host=settings.web_host,
        port=settings.web_port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
