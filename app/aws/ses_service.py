"""AWS SES email notification service with local logging fallback."""

from __future__ import annotations

import logging
from typing import Any

from flask import current_app

from app.config import format_inr

logger = logging.getLogger("furnishfusion.ses")


def send_order_confirmation_email(order: dict[str, Any]) -> dict[str, Any]:
    """Send order confirmation via AWS SES when configured, else log locally."""
    sender = current_app.config.get("SES_SENDER_EMAIL", "").strip()
    region = current_app.config.get("AWS_REGION", "us-east-1")
    recipient = order["customer_email"]
    subject = f"FurnishFusion Order Confirmation — {order['order_number']}"
    body_text = (
        f"Hello {order['customer_name']},\n\n"
        f"Thank you for your FurnishFusion demonstration order {order['order_number']}.\n"
        f"Total: {format_inr(order['total'])}\n"
        f"Delivery Address: {order['shipping_address']}, {order['city']} {order['postal_code']}\n"
        f"Payment Mode: {order.get('payment_method', 'Mock Card Demo')}\n\n"
        "Imagine It. Match It. Fit It. Furnish It.\n"
        "— FurnishFusion Atelier"
    )

    if not sender:
        logger.info("SES not configured (SES_SENDER_EMAIL empty); logged order email for %s", recipient)
        return {
            "sent": False,
            "mode": "local_log",
            "recipient": recipient,
            "subject": subject,
            "note": "AWS SES sender not configured; confirmation recorded locally.",
        }

    try:
        import boto3  # type: ignore

        client = boto3.client("ses", region_name=region)
        resp = client.send_email(
            Source=sender,
            Destination={"ToAddresses": [recipient]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": body_text, "Charset": "UTF-8"}},
            },
        )
        return {
            "sent": True,
            "mode": "aws_ses",
            "message_id": resp.get("MessageId"),
            "recipient": recipient,
        }
    except Exception as exc:
        logger.warning("SES send failed cleanly: %s", exc)
        return {
            "sent": False,
            "mode": "ses_error_fallback",
            "recipient": recipient,
            "error": str(exc),
        }
