"""Session and visitor identity helpers for FurnishFusion."""

from __future__ import annotations

import uuid
from flask import g, request, session

from app.i18n import normalize_lang
from app.repositories import MembershipRepository, UserRepository


def normalize_tier_id(tier_id: str | None) -> str:
    """Normalize legacy or current tier names to 'free' or 'premium'."""
    val = (tier_id or "free").strip().lower()
    if val in ("premium", "studio_plus", "trade_atelier"):
        return "premium"
    return "free"


def get_active_language() -> str:
    """Return active UI language code ('en', 'te', 'hi', 'ta', 'kn', or 'ml')."""
    if "lang" in session and session["lang"]:
        return normalize_lang(session["lang"])
    user = get_current_user()
    if user and user.get("preferred_language"):
        return normalize_lang(user.get("preferred_language"))
    cookie_lang = request.cookies.get("ff_lang")
    if cookie_lang:
        return normalize_lang(cookie_lang)
    return "en"


def get_owner_key() -> str:
    """Return canonical owner_key (`user:<uuid>` or `guest:<uuid>`)."""
    user_id = session.get("user_id")
    if user_id:
        return f"user:{user_id}"

    guest_token = session.get("guest_token")
    if not guest_token:
        guest_token = uuid.uuid4().hex
        session["guest_token"] = guest_token
    return f"guest:{guest_token}"


def get_current_user() -> dict | None:
    """Return cached user dictionary for the active session, or None."""
    if hasattr(g, "_current_user_loaded"):
        return g._current_user

    user_id = session.get("user_id")
    user = UserRepository.get_by_user_id(user_id) if user_id else None
    if user_id and user is None:
        session.pop("user_id", None)
    g._current_user = user
    g._current_user_loaded = True
    return user


def get_membership_tier() -> str:
    """Return active membership plan id ('free' or 'premium')."""
    user = get_current_user()
    if user:
        sub = MembershipRepository.get_active_for_user(user["user_id"])
        if sub:
            return normalize_tier_id(sub["plan_id"])
        return normalize_tier_id(user.get("membership_tier"))
    return normalize_tier_id(session.get("guest_membership_preview", "free"))
