"""Security utilities: CSRF protection, RBAC decorators, and private upload validation."""

from __future__ import annotations

import hmac
import secrets
from functools import wraps
from typing import Callable

from flask import (
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    request,
    session,
    url_for,
)

from app.session_utils import get_current_user

PUBLIC_ENDPOINTS = {
    "static",
    "auth.login",
    "auth.register",
    "auth.forgot_password",
    "main.health_check",
    "main.welcome",
    "main.set_language",
}


def get_csrf_token() -> str:
    """Return the session-scoped CSRF token, creating one if needed."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_request() -> bool:
    """Verify CSRF token on mutating requests when CSRF protection is enabled."""
    if not current_app.config.get("CSRF_ENABLED", True):
        return True
    if request.method in ("GET", "HEAD", "OPTIONS", "TRACE"):
        return True

    expected = session.get("_csrf_token", "")
    if not expected:
        return False

    provided = (
        request.headers.get("X-CSRFToken")
        or request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
    )
    if not provided and request.is_json:
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict):
            provided = payload.get("csrf_token")

    if not provided or not isinstance(provided, str):
        return False
    return hmac.compare_digest(expected, provided)


def csrf_protect_before_request():
    """Flask before_request hook enforcing CSRF validation on mutating requests."""
    if request.endpoint == "static":
        return None
    if not validate_csrf_request():
        wants_json = (
            request.is_json
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or "application/json" in request.headers.get("Accept", "")
            or request.path.startswith("/api/")
        )
        if wants_json:
            return jsonify({"ok": False, "error": "Invalid or missing CSRF token."}), 403
        abort(403, description="Invalid or missing CSRF security token.")
    return None


def require_login_before_request():
    """Enforce Login-First access across all website routes except explicit auth & health endpoints."""
    if request.path == "/favicon.ico":
        return ("", 204)
    endpoint = request.endpoint
    if endpoint in PUBLIC_ENDPOINTS:
        return None
    if get_current_user():
        return None

    wants_json = (
        request.path.startswith("/api/")
        or request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )
    if wants_json:
        return jsonify({"ok": False, "error": "Authentication required."}), 401

    if request.path == "/":
        return redirect(url_for("auth.login"))

    if request.method == "GET":
        flash("Please sign in to access FurnishFusion.", "info")
    next_target = (request.full_path.rstrip("?") if request.query_string else request.path)
    return redirect(url_for("auth.login", next=next_target))


def login_required(view: Callable) -> Callable:
    """Require an authenticated user session."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            flash("Please sign in to access this page.", "info")
            next_target = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_target))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable) -> Callable:
    """Require an authenticated user with the 'admin' role."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            flash("Please sign in with an administrator account.", "info")
            next_target = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_target))
        if user.get("role") != "admin":
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"ok": False, "error": "Administrator access required."}), 403
            abort(403, description="Administrator privileges are required.")
        return view(*args, **kwargs)

    return wrapped


def apply_security_headers(response):
    """Attach baseline HTTP security headers and prevent stale caching on protected pages."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if (
        request.endpoint not in PUBLIC_ENDPOINTS
        and "text/html" in (response.content_type or "")
    ):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response
