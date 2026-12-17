"""Smart Space Scanner: dimension-verified furniture fitting engine."""

from __future__ import annotations

from typing import Any

from app.ai.ai_client import call_vision_json, get_ai_status
from app.config import format_inr
from app.repositories import ProductRepository


def scan_space_for_furniture(
    category: str,
    avail_width_cm: float,
    avail_height_cm: float,
    avail_depth_cm: float,
    budget: float | None = None,
    preferred_color: str = "",
    preferred_material: str = "",
    room_image_bytes: bytes | None = None,
    room_mime_type: str = "image/jpeg",
) -> dict[str, Any]:
    """Compare confirmed user space measurements with real catalog furniture dimensions.

    Confirmed user measurements ALWAYS govern actual fit calculations.
    If an external AI Vision API key is configured and an image is supplied,
    an optional AI photo estimate is shown separately and clearly labelled as an estimate.
    """
    ai_estimate = None
    ai_status = get_ai_status()
    if room_image_bytes and ai_status["configured"]:
        prompt = (
            "Estimate approximate available floor/wall space in cm from this room photo for placing "
            f"a {category}. Return JSON with keys: estimated_width_cm (int), estimated_depth_cm (int), "
            "estimated_height_cm (int), room_lighting (string), placement_note (string)."
        )
        vision_res = call_vision_json(prompt, room_image_bytes, room_mime_type)
        ai_status = vision_res["status"]
        if vision_res["ai_used"] and isinstance(vision_res["data"], dict):
            ai_estimate = vision_res["data"]

    products = ProductRepository.list_products(
        category=category if category and category.lower() != "all" else "",
        in_stock_only=False,
    )

    suitable: list[dict[str, Any]] = []
    oversized: list[dict[str, Any]] = []

    for prod in products:
        pw = float(prod["width_cm"])
        pd = float(prod["depth_cm"])
        ph = float(prod["height_cm"])

        clear_w = round(avail_width_cm - pw, 1)
        clear_d = round(avail_depth_cm - pd, 1)
        clear_h = round(avail_height_cm - ph, 1)
        min_clear = min(clear_w, clear_d, clear_h)

        fits_dimensions = clear_w >= 0 and clear_d >= 0 and clear_h >= 0
        within_budget = True if (budget is None or budget <= 0) else (prod["price"] <= budget)

        reasons: list[str] = []
        if fits_dimensions:
            if min_clear >= 15:
                fit_status = "Comfortable Fit"
                reasons.append(f"Leaves generous minimum {min_clear} cm clearance across width, depth, and height.")
            elif min_clear >= 5:
                fit_status = "Exact Fit"
                reasons.append(f"Fits cleanly inside confirmed space with {min_clear} cm minimum clearance.")
            else:
                fit_status = "Tight Fit"
                reasons.append(f"Fits confirmed space but has tight {min_clear} cm clearance—verify door swings & baseboards.")
        else:
            fit_status = "Exceeds Space"
            over_parts = []
            if clear_w < 0:
                over_parts.append(f"width by {abs(clear_w)} cm")
            if clear_d < 0:
                over_parts.append(f"depth by {abs(clear_d)} cm")
            if clear_h < 0:
                over_parts.append(f"height by {abs(clear_h)} cm")
            reasons.append("Exceeds confirmed " + ", ".join(over_parts) + ".")

        score = 50 if fits_dimensions else 0
        if within_budget:
            score += 25
            if budget and budget > 0:
                reasons.append(f"Within your {format_inr(budget)} budget ({format_inr(prod['price'])}).")
        else:
            reasons.append(f"Above {format_inr(budget)} budget by {format_inr(prod['price'] - budget)}.")

        if preferred_color and preferred_color.lower() in (prod["color"] + " " + prod["finish"]).lower():
            score += 15
            reasons.append(f"Matches preferred {preferred_color} colour palette ({prod['finish']}).")

        if preferred_material and preferred_material.lower() in prod["material"].lower():
            score += 15
            reasons.append(f"Crafted in preferred {preferred_material} ({prod['material']}).")

        if not prod["in_stock"]:
            reasons.append("Currently out of stock.")

        entry = {
            "product": prod,
            "fit_status": fit_status,
            "fits_dimensions": fits_dimensions,
            "within_budget": within_budget,
            "clearance": {
                "width_cm": clear_w,
                "depth_cm": clear_d,
                "height_cm": clear_h,
                "min_cm": min_clear,
            },
            "reasons": reasons,
            "match_score": score,
        }
        if fits_dimensions:
            suitable.append(entry)
        else:
            oversized.append(entry)

    suitable.sort(key=lambda x: (x["within_budget"], x["match_score"], x["product"]["rating"]), reverse=True)
    oversized.sort(key=lambda x: x["clearance"]["min_cm"], reverse=True)

    return {
        "ai_status": ai_status,
        "ai_photo_estimate": ai_estimate,
        "confirmed_measurements": {
            "width_cm": avail_width_cm,
            "height_cm": avail_height_cm,
            "depth_cm": avail_depth_cm,
        },
        "suitable": suitable,
        "oversized": oversized[:4],
    }
