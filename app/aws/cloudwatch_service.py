"""AWS CloudWatch structured logging & monitoring adapter."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any


class JsonFormatter(logging.Formatter):
    """Structured JSON formatter compatible with AWS CloudWatch Logs Insights."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging(app) -> None:
    """Attach structured logging suitable for local console and CloudWatch agent."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("furnishfusion")
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(logging.INFO if not app.debug else logging.DEBUG)
    app.logger.info(
        "FurnishFusion initialized (storage=%s, media=%s)",
        app.config.get("STORAGE_BACKEND"),
        app.config.get("MEDIA_BACKEND"),
    )
