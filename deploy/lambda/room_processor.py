"""AWS Lambda handler for asynchronous FurnishFusion room preview & design jobs."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def lambda_handler(event, context):
    """Process async room preview or design notification events."""
    event_type = event.get("event_type", "unknown")
    payload = event.get("payload", {})
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "payload": payload,
                "request_id": getattr(context, "aws_request_id", "local"),
            }
        )
    )
    return {
        "statusCode": 200,
        "body": json.dumps({"ok": True, "processed": event_type}),
    }
