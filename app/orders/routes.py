"""Mock checkout, stock updates, SES notification, and order history routes."""

from __future__ import annotations

import secrets
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from app.aws.ses_service import send_order_confirmation_email
from app.repositories import (
    AddressRepository,
    CartRepository,
    OrderRepository,
    ProductRepository,
    ReturnRepository,
)
from app.security import login_required
from app.session_utils import get_current_user, get_membership_tier, get_owner_key

orders_bp = Blueprint("orders", __name__)

CANONICAL_PAYMENT_METHODS = (
    "Cash on Delivery (COD)",
    "UPI",
    "Credit Card",
    "Debit Card",
    "Net Banking",
)

LEGACY_PAYMENT_METHODS = {
    "Mock Card Demo (Simulated)",
    "Mock UPI / NetBanking Demo (Simulated)",
    "Mock Bank Transfer (Simulated)",
    "Cash on Delivery (Demo)",
}


def _ensure_checkout_token() -> str:
    token = session.get("active_checkout_token")
    if not token:
        token = secrets.token_urlsafe(24)
        session["active_checkout_token"] = token
    return token


def _build_buy_now_items() -> list[dict]:
    """Resolve the session-scoped Buy Now item cleanly without touching the cart."""
    payload = session.get("buy_now_item")
    if not isinstance(payload, dict) or not payload.get("product_id"):
        return []
    product = ProductRepository.get_by_product_id(str(payload["product_id"]))
    if not product or int(product.get("stock_qty", 0)) <= 0:
        return []
    qty = max(1, min(20, int(product["stock_qty"]), int(payload.get("quantity") or 1)))
    prod = dict(product)
    prod["cart_item_id"] = None
    prod["quantity"] = qty
    prod["selected_finish"] = (payload.get("selected_finish") or prod["finish"]).strip()
    prod["line_total"] = round(float(prod["price"]) * qty, 2)
    return [prod]


@orders_bp.route("/buy-now", methods=["POST"])
@login_required
def buy_now():
    """Initiate direct single-product checkout independently of the shopping cart."""
    product_id = (request.form.get("product_id") or "").strip()
    selected_finish = (request.form.get("selected_finish") or "").strip()
    try:
        quantity = int(request.form.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 1

    product = ProductRepository.get_by_product_id(product_id)
    if not product:
        flash("Furniture piece not found.", "error")
        return redirect(url_for("products.shop"))
    if int(product.get("stock_qty", 0)) <= 0:
        flash(f"{product['name']} is currently out of stock.", "error")
        return redirect(url_for("products.product_detail", slug=product["slug"]))

    qty = max(1, min(20, int(product["stock_qty"]), quantity))
    session["buy_now_item"] = {
        "product_id": product["product_id"],
        "quantity": qty,
        "selected_finish": selected_finish or product["finish"],
    }
    session["active_checkout_token"] = secrets.token_urlsafe(24)
    session.modified = True
    return redirect(url_for("orders.checkout", mode="buy_now"))


@orders_bp.route("/checkout", methods=["GET"])
def checkout():
    owner_key = get_owner_key()
    checkout_mode = "buy_now" if request.args.get("mode", "").strip() == "buy_now" else "cart"
    if checkout_mode == "buy_now":
        items = _build_buy_now_items()
        if not items:
            flash("Please select an in-stock furniture piece to Buy Now.", "info")
            return redirect(url_for("products.shop"))
    else:
        items = CartRepository.get_cart_items(owner_key)
        if not items:
            flash("Your cart is empty. Add furniture pieces before checking out.", "info")
            return redirect(url_for("products.shop"))

    delivery_option = request.args.get("delivery", "standard")
    if delivery_option not in ("standard", "priority"):
        delivery_option = "standard"

    totals = CartRepository.calculate_totals(
        items, get_membership_tier(), delivery_option=delivery_option
    )
    user = get_current_user()
    saved_addresses = AddressRepository.list_for_user(user["user_id"]) if user else []
    default_address = next((a for a in saved_addresses if a.get("is_default")), saved_addresses[0] if saved_addresses else None)
    return render_template(
        "checkout.html",
        cart_items=items,
        totals=totals,
        delivery_option=delivery_option,
        checkout_mode=checkout_mode,
        user=user,
        saved_addresses=saved_addresses,
        default_address=default_address,
        payment_methods=CANONICAL_PAYMENT_METHODS,
        checkout_token=_ensure_checkout_token(),
    )


@orders_bp.route("/orders/place", methods=["POST"])
def place_order():
    checkout_token = request.form.get("checkout_token", "").strip()
    completed = session.get("completed_checkouts") or {}
    if checkout_token and checkout_token in completed:
        existing_num = completed[checkout_token]
        flash(f"Duplicate submission prevented — showing confirmed order {existing_num}.", "info")
        return redirect(
            url_for("orders.order_confirmation", order_number=existing_num)
        )

    owner_key = get_owner_key()
    checkout_mode = "buy_now" if request.form.get("checkout_mode", "").strip() == "buy_now" else "cart"
    if checkout_mode == "buy_now":
        items = _build_buy_now_items()
        if not items:
            flash("Buy Now session expired or item is out of stock.", "error")
            return redirect(url_for("products.shop"))
    else:
        items = CartRepository.get_cart_items(owner_key)
        if not items:
            flash("Your cart is empty.", "error")
            return redirect(url_for("products.shop"))

    user = get_current_user()
    saved_addresses = AddressRepository.list_for_user(user["user_id"]) if user else []
    selected_addr_id = request.form.get("selected_address_id", "").strip()
    selected_saved = (
        AddressRepository.get_for_user(selected_addr_id, user["user_id"])
        if (user and selected_addr_id and selected_addr_id != "new")
        else None
    )

    customer_name = (
        request.form.get("customer_name", "").strip()
        or (selected_saved["recipient_name"] if selected_saved else "")
    )
    customer_email = request.form.get("customer_email", "").strip() or (user["email"] if user else "")
    shipping_address = (
        selected_saved["street_address"]
        if selected_saved and not request.form.get("shipping_address", "").strip()
        else request.form.get("shipping_address", "").strip()
    )
    city = (
        selected_saved["city"]
        if selected_saved and not request.form.get("city", "").strip()
        else request.form.get("city", "").strip()
    )
    postal_code = (
        selected_saved["postal_code"]
        if selected_saved and not request.form.get("postal_code", "").strip()
        else request.form.get("postal_code", "").strip()
    )
    delivery_option = request.form.get("delivery_option", "standard").strip()
    payment_method = request.form.get("payment_method", "Credit Card").strip()
    sandbox_outcome = request.form.get("sandbox_outcome", "approve").strip().lower()

    if delivery_option not in ("standard", "priority"):
        delivery_option = "standard"
    if payment_method not in set(CANONICAL_PAYMENT_METHODS) | LEGACY_PAYMENT_METHODS:
        payment_method = "Credit Card"

    totals = CartRepository.calculate_totals(
        items, get_membership_tier(), delivery_option=delivery_option
    )

    if not all([customer_name, customer_email, shipping_address, city, postal_code]) or "@" not in customer_email:
        flash("Please complete all valid shipping and contact fields.", "error")
        return (
            render_template(
                "checkout.html",
                cart_items=items,
                totals=totals,
                delivery_option=delivery_option,
                checkout_mode=checkout_mode,
                user=user,
                saved_addresses=saved_addresses,
                default_address=selected_saved,
                payment_methods=CANONICAL_PAYMENT_METHODS,
                checkout_token=checkout_token or _ensure_checkout_token(),
            ),
            400,
        )

    if sandbox_outcome == "decline" and not OrderRepository.is_cod(payment_method):
        flash(
            "Sandbox payment declined: Your cart and inventory were not charged or altered. Select 'Approve Demo Payment' to complete checkout.",
            "error",
        )
        return (
            render_template(
                "checkout.html",
                cart_items=items,
                totals=totals,
                delivery_option=delivery_option,
                checkout_mode=checkout_mode,
                user=user,
                saved_addresses=saved_addresses,
                default_address=selected_saved,
                payment_methods=CANONICAL_PAYMENT_METHODS,
                checkout_token=checkout_token or _ensure_checkout_token(),
            ),
            402,
        )

    if user and request.form.get("save_address") and selected_addr_id in ("", "new"):
        AddressRepository.create_address(
            user_id=user["user_id"],
            label=request.form.get("address_label", "Saved Checkout"),
            recipient_name=customer_name,
            phone=user.get("phone") or "",
            street_address=shipping_address,
            city=city,
            postal_code=postal_code,
            is_default=(len(saved_addresses) == 0),
        )

    order, err = OrderRepository.create_order(
        owner_key=owner_key,
        user_id=user["user_id"] if user else None,
        customer_name=customer_name,
        customer_email=customer_email,
        shipping_address=shipping_address,
        city=city,
        postal_code=postal_code,
        delivery_option=delivery_option,
        payment_method=payment_method,
        items=items,
        totals=totals,
        idempotency_key=checkout_token,
        clear_cart=(checkout_mode != "buy_now"),
    )
    if err or order is None:
        flash(err or "Unable to process order.", "error")
        return redirect(url_for("products.shop") if checkout_mode == "buy_now" else url_for("cart.view_cart"))

    if checkout_mode == "buy_now":
        session.pop("buy_now_item", None)

    if checkout_token:
        completed[checkout_token] = order["order_number"]
        session["completed_checkouts"] = dict(list(completed.items())[-10:])
        session.pop("active_checkout_token", None)

    ses_res = send_order_confirmation_email(order)
    session[f"order_notif_{order['order_number']}"] = ses_res.get(
        "note", "Order confirmation notification queued."
    )
    flash(f"Order {order['order_number']} confirmed (Mock Checkout Demo)!", "success")
    return redirect(
        url_for("orders.order_confirmation", order_number=order["order_number"])
    )


def _authorize_order_access(order: dict) -> None:
    """Enforce customer ownership or admin access (IDOR prevention)."""
    owner_key = get_owner_key()
    user = get_current_user()
    is_admin = bool(user and user.get("role") == "admin")
    is_owner = bool(user and order.get("user_id") == user["user_id"]) or (
        order.get("owner_key") == owner_key and order.get("user_id") is None
    )
    if not (is_owner or is_admin):
        abort(403)


@orders_bp.route("/orders/<order_number>/confirmation")
@login_required
def order_confirmation(order_number: str):
    order = OrderRepository.get_by_order_number(order_number)
    if not order:
        abort(404)
    _authorize_order_access(order)

    notification_note = session.get(
        f"order_notif_{order['order_number']}",
        "Order confirmation dispatch recorded (AWS SES local fallback).",
    )
    return render_template(
        "order_confirmation.html",
        order=order,
        notification_note=notification_note,
        timeline_steps=OrderRepository.TIMELINE_STATUSES,
    )


@orders_bp.route("/orders/history")
@orders_bp.route("/my-orders")
@login_required
def order_history():
    user = get_current_user()
    assert user is not None
    status_filter = request.args.get("status", "All").strip()
    orders = OrderRepository.list_for_user(
        user["user_id"],
        status_filter="" if status_filter == "All" else status_filter,
    )
    all_orders = OrderRepository.list_for_user(user["user_id"])
    return render_template(
        "orders_history.html",
        orders=orders,
        total_orders_count=len(all_orders),
        active_status=status_filter if status_filter in OrderRepository.VALID_STATUSES else "All",
        order_statuses=OrderRepository.VALID_STATUSES,
        timeline_steps=OrderRepository.TIMELINE_STATUSES,
        cancel_reasons=OrderRepository.CANCEL_REASONS,
    )


@orders_bp.route("/orders/track")
@orders_bp.route("/track-orders")
@login_required
def track_orders():
    user = get_current_user()
    assert user is not None
    lookup_number = request.args.get("order_number", "").strip().upper()
    orders = OrderRepository.list_for_user(user["user_id"])
    matched_order = None
    if lookup_number:
        candidate = OrderRepository.get_by_order_number(lookup_number)
        if candidate and (candidate.get("user_id") == user["user_id"] or user.get("role") == "admin"):
            matched_order = candidate
        else:
            flash(f"No order '{lookup_number}' found under your account.", "info")

    return render_template(
        "track_orders.html",
        orders=orders,
        matched_order=matched_order,
        lookup_number=lookup_number,
        timeline_steps=OrderRepository.TIMELINE_STATUSES,
    )


@orders_bp.route("/orders/returns")
@orders_bp.route("/returns-and-refunds")
@login_required
def returns_and_refunds():
    user = get_current_user()
    assert user is not None
    orders = OrderRepository.list_for_user(user["user_id"])
    cancelled_orders = [o for o in orders if o["status"] == "Cancelled"]
    delivered_orders = [o for o in orders if o["status"] == "Delivered"]
    return_requests = ReturnRepository.list_for_user(user["user_id"])
    return render_template(
        "returns_refunds.html",
        cancelled_orders=cancelled_orders,
        delivered_orders=delivered_orders,
        return_requests=return_requests,
        return_reasons=OrderRepository.RETURN_REASONS,
    )


@orders_bp.route("/orders/<order_number>")
@login_required
def order_detail(order_number: str):
    order = OrderRepository.get_by_order_number(order_number)
    if not order:
        abort(404)
    _authorize_order_access(order)
    return render_template(
        "order_detail.html",
        order=order,
        timeline_steps=OrderRepository.TIMELINE_STATUSES,
        cancel_reasons=OrderRepository.CANCEL_REASONS,
        return_reasons=OrderRepository.RETURN_REASONS,
    )


@orders_bp.route("/orders/<order_number>/cancel", methods=["POST"])
@login_required
def cancel_order(order_number: str):
    order = OrderRepository.get_by_order_number(order_number)
    if not order:
        abort(404)
    _authorize_order_access(order)

    user = get_current_user()
    assert user is not None
    reason = (request.form.get("cancellation_reason") or "").strip()
    notes = (request.form.get("cancellation_notes") or "").strip()
    confirm_flag = request.form.get("confirm_cancel", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if not confirm_flag:
        flash("Please confirm that you want to cancel this furniture order.", "error")
        return redirect(url_for("orders.order_detail", order_number=order_number)), 400

    updated, err = OrderRepository.cancel_order(
        order_number=order_number,
        user_id=order["user_id"] or user["user_id"],
        reason=reason,
        notes=notes,
        changed_by=user["email"],
    )
    if err or not updated:
        flash(err or "Unable to cancel this order.", "error")
        return redirect(request.referrer or url_for("orders.order_detail", order_number=order_number)), 400

    flash(
        f"Order {order_number} cancelled. {updated['refund_status']}.",
        "info",
    )
    return redirect(url_for("orders.order_detail", order_number=order_number))


@orders_bp.route("/orders/<order_number>/return", methods=["POST"])
@login_required
def request_return(order_number: str):
    order = OrderRepository.get_by_order_number(order_number)
    if not order:
        abort(404)
    _authorize_order_access(order)

    user = get_current_user()
    assert user is not None
    reason = (request.form.get("return_reason") or "").strip()
    details = (request.form.get("return_details") or "").strip()
    ret, err = ReturnRepository.create_request(
        order_number=order_number,
        user_id=order["user_id"] or user["user_id"],
        reason=reason,
        details=details,
    )
    if err or not ret:
        flash(err or "Unable to submit return request.", "error")
        return redirect(url_for("orders.returns_and_refunds")), 400

    flash(
        f"Return & refund request {ret['return_id']} submitted for order {order_number}.",
        "success",
    )
    return redirect(url_for("orders.returns_and_refunds"))
