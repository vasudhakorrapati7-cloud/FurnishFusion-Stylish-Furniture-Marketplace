"""Application configuration for FurnishFusion.

Supports local SQLite + private filesystem uploads in local mode and
AWS DynamoDB, S3, Lambda, SES, and CloudWatch via environment variables.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.environ.get(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(key: str, default: float) -> float:
    val = os.environ.get(key)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _env_int(key: str, default: int) -> int:
    val = os.environ.get(key)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "furnishfusion-dev-secret-change-in-prod")
    WTF_CSRF_ENABLED = _env_bool("CSRF_ENABLED", True)
    CSRF_ENABLED = _env_bool("CSRF_ENABLED", True)

    # Session & Upload Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_REFRESH_EACH_REQUEST = True
    MAX_CONTENT_LENGTH = _env_int("MAX_UPLOAD_BYTES", 5 * 1024 * 1024)  # 5 MB
    ALLOWED_UPLOAD_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "sqlite")
    MEDIA_BACKEND = os.environ.get("MEDIA_BACKEND", "local")

    # SQLite configuration (Local persistence)
    SQLITE_DB_PATH = os.environ.get(
        "SQLITE_DB_PATH",
        str(BASE_DIR / "instance" / "furnishfusion.db"),
    )
    PRIVATE_UPLOAD_DIR = os.environ.get(
        "PRIVATE_UPLOAD_DIR",
        str(BASE_DIR / "instance" / "private_uploads"),
    )

    # AI Provider configuration (optional external AI APIs; honest fallback when unset)
    AI_PROVIDER = os.environ.get("AI_PROVIDER", "auto")
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    # AWS configuration (DynamoDB, S3, Lambda, SES, CloudWatch)
    AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
    DYNAMODB_USERS_TABLE = os.environ.get("DYNAMODB_USERS_TABLE", "furnishfusion_users")
    DYNAMODB_PRODUCTS_TABLE = os.environ.get("DYNAMODB_PRODUCTS_TABLE", "furnishfusion_products")
    DYNAMODB_ORDERS_TABLE = os.environ.get("DYNAMODB_ORDERS_TABLE", "furnishfusion_orders")
    DYNAMODB_CART_TABLE = os.environ.get("DYNAMODB_CART_TABLE", "furnishfusion_cart_wishlist")
    DYNAMODB_MEMBERSHIPS_TABLE = os.environ.get("DYNAMODB_MEMBERSHIPS_TABLE", "furnishfusion_memberships")
    DYNAMODB_DESIGNS_TABLE = os.environ.get("DYNAMODB_DESIGNS_TABLE", "furnishfusion_designs")
    DYNAMODB_PREVIEWS_TABLE = os.environ.get("DYNAMODB_PREVIEWS_TABLE", "furnishfusion_previews")
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "furnishfusion-media-assets")
    S3_PRIVATE_BUCKET_NAME = os.environ.get("S3_PRIVATE_BUCKET_NAME", "furnishfusion-private-uploads")
    S3_CDN_DOMAIN = os.environ.get("S3_CDN_DOMAIN", "")
    LAMBDA_ROOM_PROCESSOR_ARN = os.environ.get("LAMBDA_ROOM_PROCESSOR_ARN", "")
    SES_SENDER_EMAIL = os.environ.get("SES_SENDER_EMAIL", "")
    CLOUDWATCH_LOG_GROUP = os.environ.get("CLOUDWATCH_LOG_GROUP", "/furnishfusion/app")

    # Marketplace constants (strictly furniture categories — no appliances or electronics)
    FURNITURE_CATEGORIES = (
        "Sofas",
        "Beds",
        "Wardrobes",
        "Dining Tables",
        "Chairs",
        "Coffee Tables",
        "Study Tables",
        "Cabinets",
        "Bookshelves",
        "Shelves",
    )

    # Configurable Demo Membership Pricing (INR)
    MEMBERSHIP_FREE_MONTHLY = 0.0
    MEMBERSHIP_PREMIUM_MONTHLY = _env_float("MEMBERSHIP_PREMIUM_MONTHLY", 999.0)
    MEMBERSHIP_PREMIUM_ANNUAL = _env_float("MEMBERSHIP_PREMIUM_ANNUAL", 8999.0)

    @classmethod
    def get_membership_plans(cls, app_config: dict | None = None) -> dict[str, dict]:
        cfg = app_config or {}
        premium_monthly = float(cfg.get("MEMBERSHIP_PREMIUM_MONTHLY", cls.MEMBERSHIP_PREMIUM_MONTHLY))
        premium_annual = float(cfg.get("MEMBERSHIP_PREMIUM_ANNUAL", cls.MEMBERSHIP_PREMIUM_ANNUAL))
        return {
            "free": {
                "id": "free",
                "name": "Free",
                "tagline": "Essential furniture shopping & dimension tools",
                "price_monthly": 0.0,
                "price_annual": 0.0,
                "discount_rate": 0.0,
                "free_delivery_eligible": False,
                "standard_shipping_fee": 1999.0,
                "ai_preview_limit": 3,
                "saved_design_limit": 5,
                "priority_support": False,
                "features": [
                    "Full furniture catalog & verified dimensions",
                    "Smart Space Scanner fit & safety checks",
                    "Basic AI recommendations",
                    "Up to 3 AI room previews per month",
                    "Up to 5 saved designs & unlimited wishlist",
                ],
            },
            "premium": {
                "id": "premium",
                "name": "Premium",
                "tagline": "Expanded AI staging, exclusive member pricing & free delivery",
                "price_monthly": premium_monthly,
                "price_annual": premium_annual,
                "discount_rate": 0.12,
                "free_delivery_eligible": True,
                "standard_shipping_fee": 0.0,
                "ai_preview_limit": 50,
                "saved_design_limit": 100,
                "priority_support": True,
                "features": [
                    "12% exclusive discount on all furniture pieces",
                    "Complimentary white-glove delivery on eligible orders",
                    "Up to 50 AI room previews per month",
                    "Advanced personalized style & room curation",
                    "Up to 100 saved designs & priority support",
                ],
            },
        }


Config.MEMBERSHIP_TIERS = Config.get_membership_plans()


def format_inr(value: float | int | None) -> str:
    """Format an amount in Indian Rupees (₹) using standard Indian grouping."""
    if value is None:
        return "₹0"
    num = float(value)
    sign = "-" if num < 0 else ""
    num = abs(num)
    if abs(num - round(num)) < 1e-6:
        whole = int(round(num))
        frac = ""
    else:
        whole = int(num)
        frac = f"{num - whole:.2f}"[1:]
    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        s = ",".join(reversed(groups)) + "," + last3
    return f"{sign}₹{s}{frac}"
