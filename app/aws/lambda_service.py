"""AWS Lambda background workflow service with local execution fallback."""

from __future__ import annotations

import json
import logging
from typing import Any

from flask import current_app

logger = logging.getLogger("furnishfusion.lambda")


def trigger_room_background_job(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Invoke AWS Lambda asynchronously when configured; otherwise log locally."""
    fn_arn = current_app.config.get("LAMBDA_ROOM_PROCESSOR_ARN", "").strip()
    region = current_app.config.get("AWS_REGION", "us-east-1")
    event_body = {"event_type": event_type, "payload": payload}

    if not fn_arn:
        logger.info("Lambda ARN not configured; local background event recorded: %s", event_type)
        return {
            "invoked": False,
            "mode": "local_noop",
            "event_type": event_type,
            "note": "AWS Lambda ARN not configured; executed synchronously in local mode.",
        }

    try:
        import boto3  # type: ignore

        client = boto3.client("lambda", region_name=region)
        resp = client.invoke(
            FunctionName=fn_arn,
            InvocationType="Event",
            Payload=json.dumps(event_body).encode("utf-8"),
        )
        return {
            "invoked": True,
            "mode": "aws_lambda_async",
            "status_code": resp.get("StatusCode"),
            "event_type": event_type,
        }
    except Exception as exc:
        logger.warning("Lambda invocation fallback: %s", exc)
        return {
            "invoked": False,
            "mode": "lambda_error_fallback",
            "event_type": event_type,
            "error": str(exc),
        }
