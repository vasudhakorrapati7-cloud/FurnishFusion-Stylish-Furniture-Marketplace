"""AI Home Stylist: room-type, style, color, and budget catalog curator."""

from __future__ import annotations

from typing import Any

from app.ai.ai_client import call_vision_json, get_ai_status
from app.config import format_inr
from app.repositories import ProductRepository


ROOM_DEFAULT_CATEGORIES = {
    "Living Room": ["Sofas", "Coffee Tables", "Chairs", "Cabinets", "Shelves"],
    "Bedroom": ["Beds", "Wardrobes", "Chairs", "Bookshelves", "Shelves"],
    "Dining Room": ["Dining Tables", "Chairs", "Cabinets", "Shelves"],
    "Study Room": ["Study Tables", "Chairs", "Bookshelves", "Shelves"],
    "Home Office": ["Study Tables", "Chairs", "Bookshelves", "Cabinets"],
}


def generate_stylist_recommendations(
    room_type: str,
    style: str,
    color_preference: str,
    categories: list[str],
    budget: float,
    image_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze room inputs and curate furniture pieces from the real catalog."""
    ai_status = get_ai_status()
    ai_notes = None
    if image_info and image_info.get("bytes") and ai_status["configured"]:
        prompt = (
            f"Analyze this {room_type} photo for a {style} interior redesign within {format_inr(budget)}. "
            "Return JSON with keys: lighting_note (string), palette_suggestion (string), "
            "layout_tip (string)."
        )
        res = call_vision_json(prompt, image_info["bytes"], image_info.get("mime_type", "image/jpeg"))
        ai_status = res["status"]
        if res["ai_used"] and isinstance(res["data"], dict):
            ai_notes = res["data"]

    target_categories = [c for c in categories if c] or ROOM_DEFAULT_CATEGORIES.get(
        room_type, ["Sofas", "Coffee Tables", "Chairs"]
    )
    all_products = ProductRepository.list_products(in_stock_only=True)

    selected: list[dict[str, Any]] = []
    running_total = 0.0
    remaining_budget = budget if budget > 0 else 999999.0

    # Pick the best scoring piece per requested category while keeping combined cost near budget
    for idx, cat in enumerate(target_categories):
        candidates = [p for p in all_products if p["category"].lower() == cat.lower()]
        if not candidates:
            continue

        slots_left = max(1, len(target_categories) - idx)
        target_slot_budget = remaining_budget / slots_left

        scored = []
        for prod in candidates:
            score = 0
            reasons = []
            if style and style.lower() != "any" and prod["style"].lower() == style.lower():
                score += 35
                reasons.append(f"Designed in {prod['style']} aesthetic.")
            elif style and style.lower() != "any":
                score += 10
                reasons.append(f"Harmonizes cleanly with {style} interiors via {prod['material']}.")

            if color_preference and color_preference.lower() in (prod["color"] + " " + prod["finish"]).lower():
                score += 25
                reasons.append(f"Matches your {color_preference} palette ({prod['finish']}).")

            if image_info and image_info.get("estimated_tone", "Neutral") != "Neutral":
                tone = image_info["estimated_tone"]
                reasons.append(f"Complements your room photo's {tone} lighting tone.")

            if prod["price"] <= target_slot_budget:
                score += 20
                reasons.append(f"Balanced within your {format_inr(budget)} room budget.")
            elif prod["price"] <= remaining_budget:
                score += 8

            score += prod["rating"] * 2
            scored.append((score, prod, reasons))

        scored.sort(key=lambda t: (t[0], -t[1]["price"]), reverse=True)
        _, best_prod, best_reasons = scored[0]
        running_total += best_prod["price"]
        remaining_budget = max(0.0, remaining_budget - best_prod["price"])
        selected.append(
            {
                "product": best_prod,
                "reasons": best_reasons or [f"Curated {cat} selection for {room_type}."],
            }
        )

    return {
        "ai_status": ai_status,
        "ai_room_notes": ai_notes,
        "room_type": room_type,
        "style": style,
        "color_preference": color_preference,
        "budget": budget,
        "recommendations": selected,
        "combined_cost": round(running_total, 2),
        "within_budget": budget <= 0 or running_total <= budget,
        "budget_delta": round(budget - running_total, 2) if budget > 0 else 0.0,
    }
