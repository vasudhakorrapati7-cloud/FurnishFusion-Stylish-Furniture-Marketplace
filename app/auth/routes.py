"""Authentication, profile management, and user dashboard blueprint."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from app.config import Config
from app.i18n import SUPPORTED_LANGUAGES, get_language_meta, normalize_lang
from app.repositories import (
    AddressRepository,
    AIPreviewRepository,
    CartRepository,
    MembershipRepository,
    OrderRepository,
    ReturnRepository,
    SavedDesignRepository,
    UserRepository,
    WishlistRepository,
)
from app.security import get_csrf_token, login_required
from app.session_utils import (
    get_active_language,
    get_current_user,
    get_membership_tier,
    get_owner_key,
)

auth_bp = Blueprint("auth", __name__)


def _safe_next_url(raw_next: str | None) -> str:
    if not raw_next:
        return url_for("products.home")
    cleaned = raw_next.strip().rstrip("?")
    if "\\" in cleaned or not cleaned.startswith("/") or cleaned.startswith("//"):
        return url_for("products.home")
    parsed = urlparse(cleaned)
    if parsed.netloc or parsed.scheme:
        return url_for("products.home")
    if cleaned in ("/login", "/register", "/logout", "/forgot-password"):
        return url_for("products.home")
    return cleaned


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("products.home"))

    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        identifier = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Please enter your email or username and password.", "error")
            return render_template("auth/login.html", email=identifier, next_url=next_url), 400

        user = UserRepository.verify_credentials(identifier, password)
        if not user:
            flash("Invalid credentials. Please check your email/username and password.", "error")
            return render_template("auth/login.html", email=identifier, next_url=next_url), 401

        guest_key = get_owner_key()
        session.permanent = True
        session["user_id"] = user["user_id"]
        if not session.get("lang_chosen"):
            session["lang"] = normalize_lang(user.get("preferred_language") or request.cookies.get("ff_lang") or "en")
        elif session.get("lang"):
            UserRepository.update_language(user["user_id"], normalize_lang(session["lang"]))
        session.modified = True
        CartRepository.merge_guest_into_user(guest_key, f"user:{user['user_id']}")

        flash(f"Welcome back, {user['full_name']}.", "success")
        target = (
            url_for("admin.dashboard")
            if (user.get("role") == "admin" and not next_url)
            else _safe_next_url(next_url)
        )
        resp = redirect(target)
        resp.set_cookie("ff_lang", session.get("lang", "en"), max_age=365 * 24 * 3600, samesite="Lax")
        return resp

    return render_template("auth/login.html", email="", next_url=next_url)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user():
        return redirect(url_for("products.home"))

    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        ctx = {
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "next_url": next_url,
        }

        if len(full_name) < 2:
            flash("Please enter your full name.", "error")
            return render_template("auth/register.html", **ctx), 400

        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Please enter a valid email address.", "error")
            return render_template("auth/register.html", **ctx), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "error")
            return render_template("auth/register.html", **ctx), 400

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/register.html", **ctx), 400

        if UserRepository.get_by_email(email):
            flash("An account with this email already exists. Please sign in.", "error")
            return redirect(url_for("auth.login"))

        guest_key = get_owner_key()
        user = UserRepository.create_user(
            full_name, email, password, role="customer", phone=phone
        )
        chosen_lang = get_active_language()
        UserRepository.update_language(user["user_id"], chosen_lang)
        session.permanent = True
        session["user_id"] = user["user_id"]
        session["lang"] = chosen_lang
        session.modified = True
        CartRepository.merge_guest_into_user(guest_key, f"user:{user['user_id']}")

        flash("Your FurnishFusion account is ready.", "success")
        return redirect(_safe_next_url(next_url))

    return render_template("auth/register.html", full_name="", email="", phone="", next_url=next_url)


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if get_current_user():
        return redirect(url_for("products.home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        full_name = request.form.get("full_name", "").strip()
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        ctx = {"email": email, "full_name": full_name}
        if not email or not full_name:
            flash("Please enter both your registered email and full name.", "error")
            return render_template("auth/forgot_password.html", **ctx), 400
        if len(new_password) < 6:
            flash("New password must be at least 6 characters long.", "error")
            return render_template("auth/forgot_password.html", **ctx), 400
        if new_password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/forgot_password.html", **ctx), 400

        user = UserRepository.get_by_email(email)
        if not user or user["full_name"].strip().lower() != full_name.lower():
            flash(
                "Could not verify account details. Check your registered email and full name.",
                "error",
            )
            return render_template("auth/forgot_password.html", **ctx), 400

        UserRepository.update_password(user["user_id"], new_password)
        flash("Password updated securely. Please sign in with your new password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/forgot_password.html", email="", full_name="")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    get_csrf_token()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account")
@auth_bp.route("/dashboard")
@login_required
def account():
    user = get_current_user()
    assert user is not None
    owner_key = get_owner_key()
    orders = OrderRepository.list_for_user(user["user_id"])
    cancelled_orders = [o for o in orders if o["status"] == "Cancelled"]
    return_requests = ReturnRepository.list_for_user(user["user_id"])
    addresses = AddressRepository.list_for_user(user["user_id"])
    wishlist_items = WishlistRepository.list_items(owner_key)
    saved_designs = SavedDesignRepository.list_for_owner(owner_key, user["user_id"])
    ai_previews = AIPreviewRepository.list_for_owner(owner_key, user["user_id"])
    subscription = MembershipRepository.get_active_for_user(user["user_id"])
    plans = Config.get_membership_plans()
    active_plan = plans.get(get_membership_tier(), plans["free"])

    return render_template(
        "auth/account.html",
        user=user,
        orders=orders,
        cancelled_orders=cancelled_orders,
        return_requests=return_requests,
        addresses=addresses,
        wishlist_items=wishlist_items,
        saved_designs=saved_designs,
        ai_previews=ai_previews,
        subscription=subscription,
        active_plan=active_plan,
        return_reasons=OrderRepository.RETURN_REASONS,
    )


@auth_bp.route("/account/profile", methods=["POST"])
@login_required
def update_profile():
    user = get_current_user()
    assert user is not None
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", user["email"]).strip().lower()
    phone = request.form.get("phone", "").strip()
    address = request.form.get("address", user.get("address") or "").strip()
    city = request.form.get("city", user.get("city") or "").strip()
    postal_code = request.form.get("postal_code", user.get("postal_code") or "").strip()

    if len(full_name) < 2:
        flash("Full name must be at least 2 characters.", "error")
        return redirect(url_for("auth.account"))
    if "@" not in email or "." not in email.split("@")[-1]:
        flash("Please enter a valid email address.", "error")
        return redirect(url_for("auth.account"))
    if UserRepository.email_in_use_by_other(email, user["user_id"]):
        flash("That email address is already linked to another account.", "error")
        return redirect(url_for("auth.account"))

    UserRepository.update_profile(
        user_id=user["user_id"],
        full_name=full_name,
        email=email,
        phone=phone,
        address=address,
        city=city,
        postal_code=postal_code,
    )
    flash("Profile details updated.", "success")
    return redirect(url_for("auth.account"))


@auth_bp.route("/account/addresses/add", methods=["POST"])
@login_required
def add_address():
    user = get_current_user()
    assert user is not None
    label = (request.form.get("label") or "Home").strip()
    recipient_name = (request.form.get("recipient_name") or user["full_name"]).strip()
    phone = (request.form.get("phone") or user.get("phone") or "").strip()
    street_address = (request.form.get("street_address") or "").strip()
    city = (request.form.get("city") or "").strip()
    postal_code = (request.form.get("postal_code") or "").strip()
    is_default = bool(request.form.get("is_default"))

    if len(recipient_name) < 2 or not street_address or not city or not postal_code:
        flash("Please complete recipient name, street address, city, and postal code.", "error")
        return redirect(url_for("auth.account") + "#addresses")

    AddressRepository.create_address(
        user_id=user["user_id"],
        label=label,
        recipient_name=recipient_name,
        phone=phone,
        street_address=street_address,
        city=city,
        postal_code=postal_code,
        is_default=is_default,
    )
    flash("Delivery address added to your address book.", "success")
    return redirect(url_for("auth.account") + "#addresses")


@auth_bp.route("/account/addresses/<address_id>/default", methods=["POST"])
@login_required
def set_default_address(address_id: str):
    user = get_current_user()
    assert user is not None
    if AddressRepository.set_default(address_id, user["user_id"]):
        flash("Default delivery address updated.", "success")
    else:
        flash("Address not found.", "error")
    return redirect(url_for("auth.account") + "#addresses")


@auth_bp.route("/account/addresses/<address_id>/delete", methods=["POST"])
@login_required
def delete_address(address_id: str):
    user = get_current_user()
    assert user is not None
    if AddressRepository.delete_for_user(address_id, user["user_id"]):
        flash("Delivery address removed.", "info")
    else:
        flash("Address not found.", "error")
    return redirect(url_for("auth.account") + "#addresses")


@auth_bp.route("/account/language", methods=["POST"])
@login_required
def update_account_language():
    user = get_current_user()
    assert user is not None
    lang = normalize_lang(request.form.get("language", "en"))
    session["lang"] = lang
    session["lang_chosen"] = True
    session.modified = True
    UserRepository.update_language(user["user_id"], lang)
    meta = get_language_meta(lang)
    flash(f"Language updated to {meta['native']} ({meta['name']}).", "success")
    resp = redirect(url_for("auth.account") + "#language")
    resp.set_cookie("ff_lang", lang, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


@auth_bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    user = get_current_user()
    assert user is not None
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not check_password_hash(user["password_hash"], current_password):
        flash("Current password is incorrect.", "error")
        return redirect(url_for("auth.account"))
    if len(new_password) < 6:
        flash("New password must be at least 6 characters.", "error")
        return redirect(url_for("auth.account"))
    if new_password != confirm_password:
        flash("New passwords do not match.", "error")
        return redirect(url_for("auth.account"))

    UserRepository.update_password(user["user_id"], new_password)
    flash("Your password has been updated securely.", "success")
    return redirect(url_for("auth.account"))
