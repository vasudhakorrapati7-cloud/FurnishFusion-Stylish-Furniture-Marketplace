"""Shopping cart and wishlist routes."""

from __future__ import annotations

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from app.repositories import (
    AIPreviewRepository,
    CartRepository,
    ProductRepository,
    SavedDesignRepository,
    WishlistRepository,
)
from app.session_utils import get_current_user, get_membership_tier, get_owner_key

cart_bp = Blueprint("cart", __name__)


def _wants_json() -> bool:
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.is_json
        or "application/json" in request.headers.get("Accept", "")
    )


@cart_bp.route("/cart")
def view_cart():
    owner_key = get_owner_key()
    items = CartRepository.get_cart_items(owner_key)
    totals = CartRepository.calculate_totals(items, get_membership_tier())
    return render_template("cart.html", cart_items=items, totals=totals)


@cart_bp.route("/api/cart")
def api_cart():
    owner_key = get_owner_key()
    delivery = request.args.get("delivery", "standard").strip()
    mode = request.args.get("mode", "cart").strip()
    if delivery not in ("standard", "priority"):
        delivery = "standard"
    if mode == "buy_now":
        from app.orders.routes import _build_buy_now_items
        items = _build_buy_now_items()
    else:
        items = CartRepository.get_cart_items(owner_key)
    totals = CartRepository.calculate_totals(items, get_membership_tier(), delivery_option=delivery)
    return jsonify(
        {
            "ok": True,
            "mode": mode,
            "cart_count": CartRepository.get_cart_count(owner_key),
            "items": items,
            "totals": totals,
        }
    )


@cart_bp.route("/cart/add", methods=["POST"])
def add_to_cart():
    owner_key = get_owner_key()
    payload = request.get_json(silent=True) if request.is_json else request.form
    product_id = (payload.get("product_id") or "").strip()
    selected_finish = (payload.get("selected_finish") or "").strip() or None
    try:
        quantity = int(payload.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 1

    ok, msg = CartRepository.add_item(owner_key, product_id, quantity, selected_finish)
    if not ok:
        status = 404 if "not found" in msg.lower() else 400
        if _wants_json():
            return jsonify({"ok": False, "error": msg}), status
        flash(msg, "error")
        return redirect(url_for("products.shop"))

    cart_count = CartRepository.get_cart_count(owner_key)
    if _wants_json():
        return jsonify({"ok": True, "message": msg, "cart_count": cart_count})

    flash(msg, "success")
    return redirect(request.referrer or url_for("cart.view_cart"))


@cart_bp.route("/cart/add-collection", methods=["POST"])
def add_collection_to_cart():
    """Add multiple coordinated furniture items from Complete My Room / Stylist."""
    owner_key = get_owner_key()
    payload = request.get_json(silent=True) if request.is_json else request.form
    if request.is_json:
        product_ids = payload.get("product_ids") or []
    else:
        raw_ids = payload.get("product_ids", "")
        product_ids = [pid.strip() for pid in raw_ids.split(",") if pid.strip()]

    added = 0
    skipped = []
    for pid in product_ids:
        ok, msg = CartRepository.add_item(owner_key, str(pid).strip(), 1)
        if ok:
            added += 1
        else:
            skipped.append(msg)

    cart_count = CartRepository.get_cart_count(owner_key)
    message = f"Added {added} furniture piece(s) to your cart."
    if skipped:
        message += f" ({len(skipped)} skipped due to availability.)"

    if _wants_json():
        return jsonify({"ok": added > 0, "added": added, "cart_count": cart_count, "message": message})

    flash(message, "success" if added > 0 else "error")
    return redirect(url_for("cart.view_cart"))


@cart_bp.route("/cart/update", methods=["POST"])
def update_cart_item():
    owner_key = get_owner_key()
    payload = request.get_json(silent=True) if request.is_json else request.form
    try:
        cart_item_id = int(payload.get("cart_item_id", 0))
        quantity = int(payload.get("quantity", 1))
    except (TypeError, ValueError):
        if _wants_json():
            return jsonify({"ok": False, "error": "Invalid quantity."}), 400
        return redirect(url_for("cart.view_cart"))

    CartRepository.update_quantity(owner_key, cart_item_id, quantity)
    items = CartRepository.get_cart_items(owner_key)
    totals = CartRepository.calculate_totals(items, get_membership_tier())
    cart_count = CartRepository.get_cart_count(owner_key)

    if _wants_json():
        return jsonify({"ok": True, "cart_count": cart_count, "totals": totals})

    return redirect(url_for("cart.view_cart"))


@cart_bp.route("/cart/remove", methods=["POST"])
def remove_cart_item():
    owner_key = get_owner_key()
    payload = request.get_json(silent=True) if request.is_json else request.form
    try:
        cart_item_id = int(payload.get("cart_item_id", 0))
    except (TypeError, ValueError):
        cart_item_id = 0

    if cart_item_id:
        CartRepository.remove_item(owner_key, cart_item_id)

    if _wants_json():
        items = CartRepository.get_cart_items(owner_key)
        totals = CartRepository.calculate_totals(items, get_membership_tier())
        return jsonify(
            {
                "ok": True,
                "cart_count": CartRepository.get_cart_count(owner_key),
                "totals": totals,
            }
        )

    flash("Item removed from cart.", "info")
    return redirect(url_for("cart.view_cart"))


@cart_bp.route("/wishlist")
def view_wishlist():
    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    items = WishlistRepository.list_items(owner_key)
    saved_designs = SavedDesignRepository.list_for_owner(owner_key, user_id)
    ai_previews = AIPreviewRepository.list_for_owner(owner_key, user_id)
    return render_template(
        "wishlist.html",
        wishlist_items=items,
        saved_designs=saved_designs,
        ai_previews=ai_previews,
    )


@cart_bp.route("/wishlist/toggle", methods=["POST"])
def toggle_wishlist():
    owner_key = get_owner_key()
    payload = request.get_json(silent=True) if request.is_json else request.form
    product_id = (payload.get("product_id") or "").strip()

    product = ProductRepository.get_by_product_id(product_id)
    if not product:
        if _wants_json():
            return jsonify({"ok": False, "error": "Furniture piece not found."}), 404
        flash("Furniture piece not found.", "error")
        return redirect(url_for("products.shop"))

    saved = WishlistRepository.toggle(owner_key, product_id)
    wishlist_count = WishlistRepository.count(owner_key)
    message = (
        f"Saved {product['name']} to your wishlist."
        if saved
        else f"Removed {product['name']} from your wishlist."
    )

    if _wants_json():
        return jsonify(
            {
                "ok": True,
                "saved": saved,
                "wishlist_count": wishlist_count,
                "message": message,
            }
        )

    flash(message, "success" if saved else "info")
    return redirect(request.referrer or url_for("cart.view_wishlist"))
