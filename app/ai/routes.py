"""AI Studio routes & REST APIs for Smart Space Scanner, My Dream Product,
AI Home Stylist, AI Room Preview, Complete My Room, and Design History.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from app.ai.ai_client import get_ai_status
from app.ai.complete_room import ROOM_BUNDLE_BLUEPRINTS, build_complete_room_collection
from app.ai.dream_product import match_dream_product
from app.ai.home_stylist import ROOM_DEFAULT_CATEGORIES, generate_stylist_recommendations
from app.ai.image_utils import rgb_to_furniture_tone, validate_and_inspect_upload
from app.ai.room_preview import PLACEMENT_COORDS, generate_room_preview_composite
from app.ai.space_scanner import scan_space_for_furniture
from app.aws.lambda_service import trigger_room_background_job
from app.aws.s3_service import get_media_storage
from app.config import Config
from app.repositories import (
    AIPreviewRepository,
    ProductRepository,
    SavedDesignRepository,
    UploadRepository,
)
from app.session_utils import get_current_user, get_membership_tier, get_owner_key

ai_bp = Blueprint("ai", __name__)


def _apply_client_rgb_fallback(inspected: dict | None, raw_rgb: str | None) -> None:
    """Use browser canvas-sampled RGB if server pure-Python PNG decoder skipped JPEG/WebP."""
    if not inspected or inspected.get("avg_rgb") is not None or not raw_rgb:
        return
    parts = [p.strip() for p in raw_rgb.split(",")]
    if len(parts) == 3:
        try:
            rgb = tuple(max(0, min(255, int(p))) for p in parts)
            inspected["avg_rgb"] = rgb  # type: ignore
            inspected["estimated_tone"] = rgb_to_furniture_tone(rgb)  # type: ignore
        except ValueError:
            pass


def _persist_private_upload(file_storage, purpose: str) -> tuple[dict | None, dict | None, str | None]:
    """Validate and save an uploaded image privately. Returns (record, inspected_info, error)."""
    max_bytes = current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)
    inspected = validate_and_inspect_upload(file_storage, max_bytes=max_bytes)
    if not inspected["ok"]:
        return None, None, inspected["error"]

    file_id = f"UPL-{uuid.uuid4().hex[:10].upper()}"
    stored_filename = f"{file_id.lower()}.{inspected['format']}"
    media = get_media_storage()
    storage_res = media.save_private_bytes(
        stored_filename, inspected["bytes"], inspected["mime_type"]
    )

    owner_key = get_owner_key()
    user = get_current_user()
    record = UploadRepository.create_record(
        file_id=file_id,
        owner_key=owner_key,
        user_id=user["user_id"] if user else None,
        purpose=purpose,
        original_filename=inspected["filename"],
        stored_filename=stored_filename,
        content_type=inspected["mime_type"],
        size_bytes=inspected["size_bytes"],
        width_px=inspected["width_px"],
        height_px=inspected["height_px"],
        storage_backend=storage_res.get("backend", "local"),
        s3_key=storage_res.get("s3_key", ""),
    )
    return record, inspected, None


# ---------------------------------------------------------------------------
# 1. SMART SPACE SCANNER
# ---------------------------------------------------------------------------
@ai_bp.route("/smart-space-scanner", methods=["GET", "POST"])
def smart_space_scanner():
    result = None
    uploaded_record = None
    form_data = {
        "category": "Sofas",
        "width_cm": "240",
        "height_cm": "120",
        "depth_cm": "110",
        "budget": "125000",
        "color": "",
        "material": "",
    }

    if request.method == "POST":
        form_data = {
            "category": request.form.get("category", "Sofas").strip(),
            "width_cm": request.form.get("width_cm", "").strip(),
            "height_cm": request.form.get("height_cm", "").strip(),
            "depth_cm": request.form.get("depth_cm", "").strip(),
            "budget": request.form.get("budget", "").strip(),
            "color": request.form.get("color", "").strip(),
            "material": request.form.get("material", "").strip(),
        }
        try:
            w = float(form_data["width_cm"])
            h = float(form_data["height_cm"])
            d = float(form_data["depth_cm"])
            budget = float(form_data["budget"]) if form_data["budget"] else None
        except ValueError:
            flash("Please enter valid positive numbers for space dimensions (cm) and budget.", "error")
            w = h = d = 0.0
            budget = None

        if w <= 0 or h <= 0 or d <= 0:
            flash("Available width, height, and depth must all be greater than zero.", "error")
        else:
            img_bytes = None
            img_mime = "image/jpeg"
            photo = request.files.get("room_photo")
            if photo and photo.filename:
                rec, inspected, err = _persist_private_upload(photo, "space_scanner")
                if err:
                    flash(err, "error")
                    return render_template(
                        "ai_studio/smart_space_scanner.html",
                        result=None,
                        form_data=form_data,
                        uploaded_record=None,
                        ai_status=get_ai_status(),
                        colors=ProductRepository.get_colors(),
                        materials=ProductRepository.get_materials(),
                    ), 400
                uploaded_record = rec
                if inspected:
                    img_bytes = inspected["bytes"]
                    img_mime = inspected["mime_type"]

            result = scan_space_for_furniture(
                category=form_data["category"],
                avail_width_cm=w,
                avail_height_cm=h,
                avail_depth_cm=d,
                budget=budget,
                preferred_color=form_data["color"],
                preferred_material=form_data["material"],
                room_image_bytes=img_bytes,
                room_mime_type=img_mime,
            )

    return render_template(
        "ai_studio/smart_space_scanner.html",
        result=result,
        form_data=form_data,
        uploaded_record=uploaded_record,
        ai_status=get_ai_status(),
        colors=ProductRepository.get_colors(),
        materials=ProductRepository.get_materials(),
    )


@ai_bp.route("/api/smart-space-scanner", methods=["POST"])
def api_smart_space_scanner():
    payload = request.get_json(silent=True) or {}
    try:
        w = float(payload.get("width_cm", 0))
        h = float(payload.get("height_cm", 0))
        d = float(payload.get("depth_cm", 0))
        raw_budget = payload.get("budget")
        budget = float(raw_budget) if raw_budget not in (None, "") else None
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid numeric dimensions or budget."}), 400

    if w <= 0 or h <= 0 or d <= 0:
        return jsonify({"ok": False, "error": "Width, height, and depth must be > 0 cm."}), 400

    res = scan_space_for_furniture(
        category=str(payload.get("category", "All")),
        avail_width_cm=w,
        avail_height_cm=h,
        avail_depth_cm=d,
        budget=budget,
        preferred_color=str(payload.get("color", "")),
        preferred_material=str(payload.get("material", "")),
    )
    return jsonify({"ok": True, "result": res})


# ---------------------------------------------------------------------------
# 2. MY DREAM PRODUCT
# ---------------------------------------------------------------------------
@ai_bp.route("/dream-product", methods=["GET", "POST"])
def dream_product():
    result = None
    uploaded_record = None
    form_data = {
        "brand": "",
        "model": "",
        "category": "All",
        "budget": "",
        "color": "",
        "material": "",
    }

    if request.method == "POST":
        form_data = {
            "brand": request.form.get("brand", "").strip(),
            "model": request.form.get("model", "").strip(),
            "category": request.form.get("category", "All").strip(),
            "budget": request.form.get("budget", "").strip(),
            "color": request.form.get("color", "").strip(),
            "material": request.form.get("material", "").strip(),
        }
        photo = request.files.get("reference_image")
        if not photo or not photo.filename:
            flash("Please upload a reference furniture image to search.", "error")
            return render_template(
                "ai_studio/dream_product.html",
                result=None,
                form_data=form_data,
                uploaded_record=None,
                ai_status=get_ai_status(),
                colors=ProductRepository.get_colors(),
                materials=ProductRepository.get_materials(),
            ), 400

        rec, inspected, err = _persist_private_upload(photo, "dream_product")
        if err or inspected is None:
            flash(err or "Invalid image file.", "error")
            return render_template(
                "ai_studio/dream_product.html",
                result=None,
                form_data=form_data,
                uploaded_record=None,
                ai_status=get_ai_status(),
                colors=ProductRepository.get_colors(),
                materials=ProductRepository.get_materials(),
            ), 400

        uploaded_record = rec
        _apply_client_rgb_fallback(inspected, request.form.get("client_rgb"))
        try:
            budget = float(form_data["budget"]) if form_data["budget"] else None
        except ValueError:
            budget = None

        result = match_dream_product(
            image_info=inspected,
            brand=form_data["brand"],
            model_query=form_data["model"],
            category=form_data["category"],
            budget=budget,
            preferred_color=form_data["color"],
            preferred_material=form_data["material"],
        )

    return render_template(
        "ai_studio/dream_product.html",
        result=result,
        form_data=form_data,
        uploaded_record=uploaded_record,
        ai_status=get_ai_status(),
        colors=ProductRepository.get_colors(),
        materials=ProductRepository.get_materials(),
    )


# ---------------------------------------------------------------------------
# 3. AI HOME STYLIST
# ---------------------------------------------------------------------------
@ai_bp.route("/ai-home-stylist", methods=["GET", "POST"])
def ai_home_stylist():
    result = None
    uploaded_record = None
    form_data = {
        "room_type": "Living Room",
        "style": "Nordic Minimalist",
        "color": "",
        "budget": "175000",
        "categories": ["Sofas", "Coffee Tables", "Chairs"],
    }

    if request.method == "POST":
        selected_cats = request.form.getlist("categories")
        form_data = {
            "room_type": request.form.get("room_type", "Living Room").strip(),
            "style": request.form.get("style", "Any").strip(),
            "color": request.form.get("color", "").strip(),
            "budget": request.form.get("budget", "175000").strip(),
            "categories": selected_cats,
        }
        try:
            budget = float(form_data["budget"]) if form_data["budget"] else 0.0
        except ValueError:
            budget = 0.0

        inspected = None
        photo = request.files.get("room_photo")
        if photo and photo.filename:
            rec, inspected, err = _persist_private_upload(photo, "home_stylist")
            if err:
                flash(err, "error")
                return render_template(
                    "ai_studio/ai_home_stylist.html",
                    result=None,
                    form_data=form_data,
                    uploaded_record=None,
                    ai_status=get_ai_status(),
                    room_types=list(ROOM_DEFAULT_CATEGORIES.keys()),
                    styles=ProductRepository.get_styles(),
                    colors=ProductRepository.get_colors(),
                ), 400
            uploaded_record = rec
            _apply_client_rgb_fallback(inspected, request.form.get("client_rgb"))

        result = generate_stylist_recommendations(
            room_type=form_data["room_type"],
            style=form_data["style"],
            color_preference=form_data["color"],
            categories=selected_cats,
            budget=budget,
            image_info=inspected,
        )

    return render_template(
        "ai_studio/ai_home_stylist.html",
        result=result,
        form_data=form_data,
        uploaded_record=uploaded_record,
        ai_status=get_ai_status(),
        room_types=list(ROOM_DEFAULT_CATEGORIES.keys()),
        styles=ProductRepository.get_styles(),
        colors=ProductRepository.get_colors(),
    )


# ---------------------------------------------------------------------------
# 4. AI ROOM PREVIEW
# ---------------------------------------------------------------------------
@ai_bp.route("/ai-room-preview", methods=["GET", "POST"])
@ai_bp.route("/ai-room-design", methods=["GET"])
def ai_room_preview():
    products = ProductRepository.list_products()
    preview_result = None
    uploaded_record = None
    selected_product = products[0] if products else None
    selected_placement = "Center"
    saved_preview = None

    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    plans = Config.get_membership_plans(current_app.config)
    active_plan = plans.get(get_membership_tier(), plans["free"])
    used_previews = AIPreviewRepository.count_for_owner(owner_key, user_id)

    if request.method == "POST":
        product_id = request.form.get("product_id", "").strip()
        selected_placement = request.form.get("placement", "Center").strip()
        selected_product = ProductRepository.get_by_product_id(product_id)
        if not selected_product:
            flash("Please select a valid furniture product from the catalog.", "error")
            return redirect(url_for("ai.ai_room_preview"))

        if used_previews >= active_plan["ai_preview_limit"]:
            flash(
                f"You have reached your {active_plan['name']} plan limit of {active_plan['ai_preview_limit']} saved previews. "
                "Delete an older preview or upgrade to Premium for more.",
                "error",
            )
            return redirect(url_for("ai.ai_room_preview"))

        photo = request.files.get("room_photo")
        if not photo or not photo.filename:
            flash("Please upload a room photograph to generate a preview.", "error")
            return render_template(
                "ai_studio/ai_room_preview.html",
                products=products,
                placements=list(PLACEMENT_COORDS.keys()),
                selected_product=selected_product,
                selected_placement=selected_placement,
                preview_result=None,
                saved_preview=None,
                uploaded_record=None,
                ai_status=get_ai_status(),
                active_plan=active_plan,
                used_previews=used_previews,
            ), 400

        rec, inspected, err = _persist_private_upload(photo, "room_preview")
        if err or inspected is None or rec is None:
            flash(err or "Invalid room photograph.", "error")
            return render_template(
                "ai_studio/ai_room_preview.html",
                products=products,
                placements=list(PLACEMENT_COORDS.keys()),
                selected_product=selected_product,
                selected_placement=selected_placement,
                preview_result=None,
                saved_preview=None,
                uploaded_record=None,
                ai_status=get_ai_status(),
                active_plan=active_plan,
                used_previews=used_previews,
            ), 400

        uploaded_record = rec
        preview_result = generate_room_preview_composite(
            room_bytes=inspected["bytes"],
            room_mime_type=inspected["mime_type"],
            product=selected_product,
            placement=selected_placement,
        )
        saved_preview = AIPreviewRepository.create_preview(
            owner_key=owner_key,
            user_id=user_id,
            product_id=selected_product["product_id"],
            room_file_id=rec["file_id"],
            preview_filename=preview_result["preview_filename"],
            placement=preview_result["placement"],
            notes=preview_result["disclaimer"],
            is_ai_generated=preview_result["is_ai_generated"],
        )
        used_previews += 1
        trigger_room_background_job(
            "room_preview_created",
            {"preview_id": saved_preview["preview_id"], "product_id": selected_product["product_id"]},
        )
        flash("Illustrative room preview generated and saved to your private history.", "success")

    return render_template(
        "ai_studio/ai_room_preview.html",
        products=products,
        placements=list(PLACEMENT_COORDS.keys()),
        selected_product=selected_product,
        selected_placement=selected_placement,
        preview_result=preview_result,
        saved_preview=saved_preview,
        uploaded_record=uploaded_record,
        ai_status=get_ai_status(),
        active_plan=active_plan,
        used_previews=used_previews,
    )


# ---------------------------------------------------------------------------
# 5. COMPLETE MY ROOM
# ---------------------------------------------------------------------------
@ai_bp.route("/complete-my-room", methods=["GET", "POST"])
def complete_my_room():
    result = None
    uploaded_record = None
    form_data = {
        "room_type": "Living Room",
        "width_cm": "420",
        "depth_cm": "360",
        "height_cm": "270",
        "budget": "225000",
        "style": "Any",
        "color": "",
        "categories": ROOM_BUNDLE_BLUEPRINTS["Living Room"],
    }

    if request.method == "POST":
        room_type = request.form.get("room_type", "Living Room").strip()
        cats = request.form.getlist("categories") or ROOM_BUNDLE_BLUEPRINTS.get(
            room_type, ["Sofas", "Coffee Tables", "Chairs"]
        )
        form_data = {
            "room_type": room_type,
            "width_cm": request.form.get("width_cm", "420").strip(),
            "depth_cm": request.form.get("depth_cm", "360").strip(),
            "height_cm": request.form.get("height_cm", "270").strip(),
            "budget": request.form.get("budget", "225000").strip(),
            "style": request.form.get("style", "Any").strip(),
            "color": request.form.get("color", "").strip(),
            "categories": cats,
        }
        try:
            w = float(form_data["width_cm"])
            d = float(form_data["depth_cm"])
            h = float(form_data["height_cm"])
            budget = float(form_data["budget"]) if form_data["budget"] else 0.0
        except ValueError:
            flash("Please provide valid numeric room dimensions and budget.", "error")
            w = d = h = 0.0
            budget = 0.0

        if w <= 0 or d <= 0 or h <= 0:
            flash("Room width, depth, and height must be greater than zero.", "error")
        else:
            replacements = {}
            for key, val in request.form.items():
                if key.startswith("replace_") and val.strip():
                    slot_cat = key[len("replace_"):]
                    replacements[slot_cat] = val.strip()

            photo = request.files.get("room_photo")
            if photo and photo.filename:
                rec, _, err = _persist_private_upload(photo, "complete_room")
                if err:
                    flash(err, "error")
                else:
                    uploaded_record = rec

            result = build_complete_room_collection(
                room_type=room_type,
                room_width_cm=w,
                room_depth_cm=d,
                room_height_cm=h,
                budget=budget,
                style=form_data["style"],
                color_preference=form_data["color"],
                required_categories=cats,
                replacements=replacements,
            )

    return render_template(
        "ai_studio/complete_my_room.html",
        result=result,
        form_data=form_data,
        uploaded_record=uploaded_record,
        room_blueprints=ROOM_BUNDLE_BLUEPRINTS,
        styles=ProductRepository.get_styles(),
        colors=ProductRepository.get_colors(),
        ai_status=get_ai_status(),
    )


# ---------------------------------------------------------------------------
# 6. SAVED DESIGNS & DESIGN HISTORY
# ---------------------------------------------------------------------------
@ai_bp.route("/designs")
def saved_designs_page():
    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    designs = SavedDesignRepository.list_for_owner(owner_key, user_id)
    previews = AIPreviewRepository.list_for_owner(owner_key, user_id)
    plans = Config.get_membership_plans(current_app.config)
    active_plan = plans.get(get_membership_tier(), plans["free"])
    return render_template(
        "ai_studio/saved_designs.html",
        designs=designs,
        previews=previews,
        active_plan=active_plan,
    )


@ai_bp.route("/designs/save", methods=["POST"])
def save_design():
    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    plans = Config.get_membership_plans(current_app.config)
    active_plan = plans.get(get_membership_tier(), plans["free"])

    current_count = SavedDesignRepository.count_for_owner(owner_key, user_id)
    if current_count >= active_plan["saved_design_limit"]:
        flash(
            f"Saved designs limit ({active_plan['saved_design_limit']}) reached for your {active_plan['name']} plan.",
            "error",
        )
        return redirect(url_for("ai.saved_designs_page"))

    design_type = request.form.get("design_type", "stylist").strip()
    title = request.form.get("title", "Saved Room Concept").strip()
    room_type = request.form.get("room_type", "").strip()
    style = request.form.get("style", "").strip()
    preview_file_id = request.form.get("preview_file_id", "").strip()

    try:
        budget = float(request.form.get("budget", 0) or 0)
        total_cost = float(request.form.get("total_cost", 0) or 0)
    except ValueError:
        budget = total_cost = 0.0

    raw_ids = request.form.get("product_ids", "")
    product_ids = [pid.strip() for pid in raw_ids.split(",") if pid.strip()]
    products = []
    for pid in product_ids:
        prod = ProductRepository.get_by_product_id(pid)
        if prod:
            products.append(
                {
                    "product_id": prod["product_id"],
                    "slug": prod["slug"],
                    "name": prod["name"],
                    "category": prod["category"],
                    "price": prod["price"],
                    "dimensions": prod["dimensions"],
                    "image_key": prod["image_key"],
                }
            )

    SavedDesignRepository.save_design(
        owner_key=owner_key,
        user_id=user_id,
        design_type=design_type,
        title=title or f"{room_type} {style} Concept".strip(),
        room_type=room_type,
        style=style,
        budget=budget,
        total_cost=total_cost,
        payload={"products": products},
        preview_file_id=preview_file_id,
    )
    flash("Design collection saved to your Design History.", "success")
    return redirect(url_for("ai.saved_designs_page"))


@ai_bp.route("/designs/<design_id>/delete", methods=["POST"])
def delete_design(design_id: str):
    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    deleted = SavedDesignRepository.delete_for_owner(design_id, owner_key, user_id)
    if deleted:
        flash("Saved design deleted.", "info")
    else:
        flash("Design not found or unauthorized.", "error")
    return redirect(request.referrer or url_for("ai.saved_designs_page"))


@ai_bp.route("/previews/<preview_id>/delete", methods=["POST"])
def delete_preview(preview_id: str):
    owner_key = get_owner_key()
    user = get_current_user()
    user_id = user["user_id"] if user else None
    preview = AIPreviewRepository.get_by_preview_id(preview_id)
    deleted = AIPreviewRepository.delete_for_owner(preview_id, owner_key, user_id)
    if deleted and preview:
        p = Path(current_app.config["PRIVATE_UPLOAD_DIR"]) / preview["preview_filename"]
        if p.exists():
            p.unlink(missing_ok=True)
        flash("Saved preview removed.", "info")
    else:
        flash("Preview not found or unauthorized.", "error")
    return redirect(request.referrer or url_for("ai.saved_designs_page"))
