"""Admin product catalog, photograph upload, pricing, stock, and order management."""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from app.ai.image_utils import validate_and_inspect_upload
from app.repositories import OrderRepository, ProductRepository
from app.security import admin_required
from app.session_utils import get_current_user

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _save_product_photo_upload(file_storage) -> tuple[str | None, str | None]:
    """Validate and store an admin-uploaded product photograph under static/images/uploads/."""
    if not file_storage or not getattr(file_storage, "filename", ""):
        return None, None
    inspected = validate_and_inspect_upload(
        file_storage,
        max_bytes=current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024),
    )
    if not inspected["ok"]:
        return None, inspected["error"]

    rel_dir = Path("images") / "uploads"
    dest_dir = Path(current_app.root_path) / "static" / rel_dir
    dest_dir.mkdir(parents=True, exist_ok=True)
    fname = f"prod-{uuid.uuid4().hex[:10]}.{inspected['format']}"
    (dest_dir / fname).write_bytes(inspected["bytes"])
    return f"images/uploads/{fname}", None


def _validate_product_form(form, uploaded_image_key: str | None = None) -> tuple[dict | None, str | None]:
    name = (form.get("name") or "").strip()
    category = (form.get("category") or "").strip()
    brand = (form.get("brand") or "FurnishFusion Demo Studio").strip()
    wood_type = (form.get("wood_type") or "Oak").strip()
    material = (form.get("material") or "").strip()
    color = (form.get("color") or "").strip()
    finish = (form.get("finish") or color).strip()
    style = (form.get("style") or "Modern Furniture").strip()
    short_description = (form.get("short_description") or "").strip()
    description = (form.get("description") or "").strip()
    safety_info = (form.get("safety_info") or "").strip()
    image_key = uploaded_image_key or (form.get("image_key") or "").strip()
    badge = (form.get("badge") or "").strip()

    if len(name) < 3:
        return None, "Product name must be at least 3 characters."
    if category not in current_app.config["FURNITURE_CATEGORIES"]:
        return None, "Please select a valid furniture category (strictly furniture only)."
    if not material or not color:
        return None, "Material and colour are required."
    if not short_description or not description:
        return None, "Short and full descriptions are required."

    try:
        price = float(form.get("price", 0))
        raw_orig = (form.get("original_price") or "").strip()
        original_price = float(raw_orig) if raw_orig else None
        width_cm = int(form.get("width_cm", 0))
        depth_cm = int(form.get("depth_cm", 0))
        height_cm = int(form.get("height_cm", 0))
        stock_qty = int(form.get("stock_qty", 0))
    except (TypeError, ValueError):
        return None, "Price, dimensions (cm), and stock quantity must be valid numbers."

    if price <= 0 or width_cm <= 0 or depth_cm <= 0 or height_cm <= 0:
        return None, "Price and dimensions (width, depth, height) must be greater than zero."
    if stock_qty < 0:
        return None, "Stock quantity cannot be negative."

    return {
        "name": name,
        "category": category,
        "brand": brand,
        "wood_type": wood_type,
        "price": price,
        "original_price": original_price,
        "width_cm": width_cm,
        "depth_cm": depth_cm,
        "height_cm": height_cm,
        "material": material,
        "color": color,
        "finish": finish,
        "style": style,
        "short_description": short_description,
        "description": description,
        "safety_info": safety_info,
        "image_key": image_key,
        "badge": badge,
        "is_featured": bool(form.get("is_featured")),
        "is_trending": bool(form.get("is_trending")),
        "is_bestseller": bool(form.get("is_bestseller")),
        "is_new_arrival": bool(form.get("is_new_arrival")),
        "is_sample": bool(form.get("is_sample")),
        "stock_qty": stock_qty,
    }, None


@admin_bp.route("/")
@admin_required
def dashboard():
    cat_filter = request.args.get("category", "All").strip()
    q_filter = request.args.get("q", "").strip()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 25

    matching = ProductRepository.list_products(query=q_filter, category=cat_filter, sort="newest")
    total_filtered = len(matching)
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    page = min(page, total_pages)
    start = (page - 1) * per_page
    products = matching[start : start + per_page]

    order_status_filter = request.args.get("order_status", "All").strip()
    orders = OrderRepository.list_all(
        limit=100,
        status_filter="" if order_status_filter == "All" else order_status_filter,
    )
    all_prods = ProductRepository.list_products()
    out_of_stock_count = sum(1 for p in all_prods if p["stock_qty"] == 0)
    low_stock_count = sum(1 for p in all_prods if 1 <= p["stock_qty"] <= 4)
    return render_template(
        "admin/dashboard.html",
        products=products,
        total_filtered=total_filtered,
        total_sku_count=len(all_prods),
        orders=orders,
        order_statuses=OrderRepository.VALID_STATUSES,
        active_order_status=(
            order_status_filter
            if order_status_filter in OrderRepository.VALID_STATUSES
            else "All"
        ),
        low_stock_count=low_stock_count,
        out_of_stock_count=out_of_stock_count,
        active_category=cat_filter,
        active_query=q_filter,
        page=page,
        total_pages=total_pages,
    )


@admin_bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def create_product():
    if request.method == "POST":
        uploaded_key, upload_err = _save_product_photo_upload(request.files.get("image_file"))
        if upload_err:
            flash(upload_err, "error")
            return render_template("admin/product_form.html", product=None, mode="create"), 400

        data, err = _validate_product_form(request.form, uploaded_image_key=uploaded_key)
        if err or data is None:
            flash(err or "Invalid product details.", "error")
            return render_template("admin/product_form.html", product=None, mode="create"), 400
        created = ProductRepository.create_product(data)
        flash(f"Added furniture piece '{created['name']}' to catalog.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/product_form.html", product=None, mode="create")


@admin_bp.route("/products/<product_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(product_id: str):
    product = ProductRepository.get_by_product_id(product_id)
    if not product:
        abort(404)

    if request.method == "POST":
        uploaded_key, upload_err = _save_product_photo_upload(request.files.get("image_file"))
        if upload_err:
            flash(upload_err, "error")
            return render_template("admin/product_form.html", product=product, mode="edit"), 400

        data, err = _validate_product_form(request.form, uploaded_image_key=uploaded_key)
        if err or data is None:
            flash(err or "Invalid product details.", "error")
            return render_template("admin/product_form.html", product=product, mode="edit"), 400
        updated = ProductRepository.update_product(product_id, data)
        flash(f"Updated '{updated['name']}'.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/product_form.html", product=product, mode="edit")


@admin_bp.route("/products/<product_id>/quick-update", methods=["POST"])
@admin_required
def quick_update_product(product_id: str):
    try:
        price = float(request.form.get("price", 0))
        raw_orig = (request.form.get("original_price") or "").strip()
        original_price = float(raw_orig) if raw_orig else None
        stock_qty = int(request.form.get("stock_qty", 0))
    except (TypeError, ValueError):
        flash("Price and stock must be valid numbers.", "error")
        return redirect(url_for("admin.dashboard"))

    if price <= 0 or stock_qty < 0:
        flash("Price must be > 0 and stock >= 0.", "error")
        return redirect(url_for("admin.dashboard"))

    if ProductRepository.quick_update_inventory(product_id, price, original_price, stock_qty):
        flash("Product price & stock updated.", "success")
    else:
        flash("Product not found.", "error")
    return redirect(request.referrer or url_for("admin.dashboard"))


@admin_bp.route("/products/<product_id>/delete", methods=["POST"])
@admin_required
def delete_product(product_id: str):
    deleted = ProductRepository.delete_product(product_id)
    if deleted:
        flash("Product removed from furniture catalog.", "info")
    else:
        flash("Product not found.", "error")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/orders/<order_number>/status", methods=["POST"])
@admin_required
def update_order_status(order_number: str):
    status = (request.form.get("status") or "").strip()
    note = (request.form.get("note") or "").strip()[:240]
    admin_user = get_current_user()
    changed_by = admin_user["email"] if admin_user else "Admin"
    if status not in OrderRepository.VALID_STATUSES:
        flash("Please choose a valid order status.", "error")
    elif OrderRepository.update_status(order_number, status, changed_by=changed_by, note=note):
        flash(f"Order {order_number} updated to {status}.", "success")
    else:
        flash("Unable to update order status (order not found).", "error")
    return redirect(request.referrer or url_for("admin.dashboard"))
