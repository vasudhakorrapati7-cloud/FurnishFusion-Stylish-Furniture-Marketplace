"""Membership, private uploads access, health check, and newsletter routes."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from app.config import Config
from app.db import get_db
from app.i18n import SUPPORTED_LANGUAGES, normalize_lang
from app.repositories import (
    AIPreviewRepository,
    MembershipRepository,
    SavedDesignRepository,
    UploadRepository,
    UserRepository,
)
from app.session_utils import (
    get_active_language,
    get_current_user,
    get_membership_tier,
    get_owner_key,
)

main_bp = Blueprint("main", __name__)


@main_bp.route("/health")
def health_check():
    """Health check endpoint for AWS Application Load Balancer & monitoring."""
    return jsonify(
        {
            "status": "ok",
            "app": "FurnishFusion",
            "storage_backend": current_app.config.get("STORAGE_BACKEND", "sqlite"),
            "media_backend": current_app.config.get("MEDIA_BACKEND", "local"),
        }
    )


@main_bp.route("/membership")
def membership():
    plans = Config.get_membership_plans(current_app.config)
    active_tier = get_membership_tier()
    user = get_current_user()
    subscription = MembershipRepository.get_active_for_user(user["user_id"]) if user else None
    history = MembershipRepository.list_history(user["user_id"]) if user else []
    owner_key = get_owner_key()
    user_id = user["user_id"] if user else None
    preview_count = AIPreviewRepository.count_for_owner(owner_key, user_id)
    design_count = SavedDesignRepository.count_for_owner(owner_key, user_id)

    return render_template(
        "membership.html",
        plans=plans,
        active_tier=active_tier,
        subscription=subscription,
        history=history,
        preview_count=preview_count,
        design_count=design_count,
    )


@main_bp.route("/membership/select", methods=["POST"])
def select_membership():
    tier_id = request.form.get("tier_id", "free").strip().lower()
    if tier_id == "studio_plus":
        tier_id = "premium"
    elif tier_id == "standard":
        tier_id = "free"

    billing_cycle = request.form.get("billing_cycle", "monthly").strip().lower()
    if billing_cycle not in ("monthly", "annual"):
        billing_cycle = "monthly"

    plans = Config.get_membership_plans(current_app.config)
    if tier_id not in plans:
        flash("Selected membership plan does not exist.", "error")
        return redirect(url_for("main.membership"))

    user = get_current_user()
    if user:
        sub = MembershipRepository.subscribe(
            user_id=user["user_id"],
            plan_id=tier_id,
            billing_cycle=billing_cycle,
            app_config=current_app.config,
        )
        flash(
            f"Membership updated to {plans[tier_id]['name']} ({billing_cycle}, Mock Payment Demo). Active until {sub['expiry_date'][:10]}.",
            "success",
        )
    else:
        session["guest_membership_preview"] = tier_id
        flash(
            f"Previewing {plans[tier_id]['name']} plan benefits in your session. Sign in or register to activate a subscription.",
            "info",
        )

    return redirect(url_for("main.membership"))


@main_bp.route("/membership/cancel", methods=["POST"])
def cancel_membership():
    user = get_current_user()
    if not user:
        flash("Please sign in to manage your subscription.", "info")
        return redirect(url_for("auth.login"))

    MembershipRepository.cancel_active(user["user_id"])
    flash("Your Premium subscription has been cancelled and reverted to the Free plan.", "info")
    return redirect(url_for("main.membership"))


@main_bp.route("/uploads/private/<file_id>")
def serve_private_upload(file_id: str):
    """Serve private room or reference uploads ONLY to their owner or an admin."""
    record = UploadRepository.get_by_file_id(file_id)
    if not record:
        abort(404)

    owner_key = get_owner_key()
    user = get_current_user()
    is_owner = record["owner_key"] == owner_key or (
        user and record.get("user_id") == user["user_id"]
    )
    is_admin = bool(user and user.get("role") == "admin")
    if not (is_owner or is_admin):
        abort(403)

    upload_dir = Path(current_app.config["PRIVATE_UPLOAD_DIR"])
    return send_from_directory(
        upload_dir,
        record["stored_filename"],
        mimetype=record["content_type"],
        as_attachment=False,
    )


@main_bp.route("/uploads/preview/<preview_id>")
def serve_private_preview(preview_id: str):
    """Serve private generated AI room previews ONLY to their owner or an admin."""
    preview = AIPreviewRepository.get_by_preview_id(preview_id)
    if not preview:
        abort(404)

    owner_key = get_owner_key()
    user = get_current_user()
    is_owner = preview["owner_key"] == owner_key or (
        user and preview.get("user_id") == user["user_id"]
    )
    is_admin = bool(user and user.get("role") == "admin")
    if not (is_owner or is_admin):
        abort(403)

    upload_dir = Path(current_app.config["PRIVATE_UPLOAD_DIR"])
    return send_from_directory(
        upload_dir,
        preview["preview_filename"],
        mimetype="image/svg+xml",
        as_attachment=False,
    )


@main_bp.route("/welcome")
def welcome():
    """Branded FurnishFusion splash screen & first-visit language selection."""
    next_url = request.args.get("next", "").strip()
    return render_template(
        "welcome.html",
        supported_languages=SUPPORTED_LANGUAGES,
        active_lang=get_active_language(),
        next_url=next_url,
    )


@main_bp.route("/language", methods=["POST"])
def set_language():
    """Persist chosen UI language in session, cookie, and authenticated user account."""
    payload = request.get_json(silent=True) if request.is_json else request.form
    raw_lang = (payload.get("language") or "en").strip().lower() if payload else "en"
    lang = normalize_lang(raw_lang)

    session["lang"] = lang
    session["lang_chosen"] = True
    session.modified = True

    user = get_current_user()
    if user:
        UserRepository.update_language(user["user_id"], lang)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        resp = jsonify({"ok": True, "language": lang})
        resp.set_cookie("ff_lang", lang, max_age=365 * 24 * 3600, samesite="Lax")
        return resp

    next_target = (payload.get("next") or "").strip() if payload else ""
    if not next_target or not next_target.startswith("/") or next_target.startswith("//"):
        next_target = url_for("products.home") if user else url_for("auth.login")

    resp = redirect(next_target)
    resp.set_cookie("ff_lang", lang, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


@main_bp.route("/newsletter/subscribe", methods=["POST"])
def newsletter_subscribe():
    email = request.form.get("email", "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        flash("Please enter a valid email address for lookbook updates.", "error")
        return redirect(request.referrer or url_for("products.home"))

    db = get_db()
    db.execute(
        "INSERT OR IGNORE INTO newsletter_subscribers (email, created_at) VALUES (?, ?)",
        (email, datetime.now(timezone.utc).isoformat()),
    )
    db.commit()
    flash("You are subscribed to FurnishFusion seasonal furniture lookbooks.", "success")
    return redirect(request.referrer or url_for("products.home"))
