"""Complete My Room: coordinated multi-piece furniture collection builder."""

from __future__ import annotations

import base64
import html
from typing import Any

from app.ai.ai_client import get_ai_status
from app.config import format_inr
from app.repositories import ProductRepository


def _build_bundle_layout_svg_uri(
    room_type: str,
    room_w: float,
    room_d: float,
    collection: list[dict[str, Any]],
) -> str:
    """Create an illustrative floor-plan SVG showing selected items in room proportions."""
    cards: list[str] = []
    cols = max(1, min(3, len(collection)))
    box_w = 240
    box_h = 84
    gap = 20
    start_x = 40
    start_y = 95

    for idx, slot in enumerate(collection):
        p = slot["product"]
        col = idx % cols
        row = idx // cols
        x = start_x + col * (box_w + gap)
        y = start_y + row * (box_h + 16)
        fill = "#E9EFEA" if slot["fits_room"] else "#F9E3DF"
        stroke = "#55685A" if slot["fits_room"] else "#A95C38"
        safe_name = html.escape(p["name"][:28])
        safe_dims = html.escape(p["dimensions"])
        safe_cat = html.escape(slot["slot_category"])
        cards.append(
            f'<g transform="translate({x}, {y})">'
            f'<rect width="{box_w}" height="{box_h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
            f'<text x="12" y="24" fill="#A95C38" font-family="sans-serif" font-size="11" font-weight="700">{safe_cat}</text>'
            f'<text x="12" y="45" fill="#1C1815" font-family="sans-serif" font-size="13" font-weight="700">{safe_name}</text>'
            f'<text x="12" y="66" fill="#4E4741" font-family="sans-serif" font-size="11">{safe_dims} · {format_inr(p["price"])}</text>'
            f"</g>"
        )

    rows = max(1, (len(collection) + cols - 1) // cols)
    svg_h = max(290, 140 + rows * (box_h + 16))
    svg_w = 820
    safe_room = html.escape(room_type)

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w} {svg_h}" width="{svg_w}" height="{svg_h}">'
        f'<rect width="{svg_w}" height="{svg_h}" rx="14" fill="#FAF8F5" stroke="#D3C8B8" stroke-width="2"/>'
        f'<rect x="20" y="20" width="{svg_w - 40}" height="{svg_h - 40}" rx="10" fill="#F2EDE4" stroke="#C4B39D" stroke-dasharray="6 4" stroke-width="1.5"/>'
        f'<text x="38" y="48" fill="#1C1815" font-family="sans-serif" font-size="15" font-weight="700">'
        f'{safe_room} Suite Blueprint ({int(room_w)} × {int(room_d)} cm Room Footprint)</text>'
        f'<text x="38" y="68" fill="#766D65" font-family="sans-serif" font-size="11">'
        f'ILLUSTRATIVE COLLECTION LAYOUT CONCEPT — VERIFY DOORWAY &amp; WALKWAY CLEARANCES BEFORE ORDERING</text>'
        + "".join(cards)
        + "</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


ROOM_BUNDLE_BLUEPRINTS = {
    "Bedroom": ["Beds", "Wardrobes", "Chairs", "Bookshelves", "Shelves"],
    "Living Room": ["Sofas", "Coffee Tables", "Chairs", "Cabinets", "Bookshelves"],
    "Dining Room": ["Dining Tables", "Chairs", "Cabinets", "Shelves"],
    "Study Room": ["Study Tables", "Chairs", "Bookshelves", "Shelves"],
}


def build_complete_room_collection(
    room_type: str,
    room_width_cm: float,
    room_depth_cm: float,
    room_height_cm: float,
    budget: float,
    style: str = "Any",
    color_preference: str = "",
    required_categories: list[str] | None = None,
    replacements: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Recommend a coordinated furniture suite from actual catalog records."""
    if room_type not in ROOM_BUNDLE_BLUEPRINTS:
        room_type = "Living Room"

    default_cats = ROOM_BUNDLE_BLUEPRINTS[room_type]
    cats = [c for c in (required_categories or default_cats) if c]
    if not cats:
        cats = default_cats

    replacements = replacements or {}
    all_products = ProductRepository.list_products(in_stock_only=True)

    collection: list[dict[str, Any]] = []
    combined_total = 0.0
    remaining_budget = budget if budget > 0 else 999999.0

    for idx, cat in enumerate(cats):
        cat_products = [p for p in all_products if p["category"].lower() == cat.lower()]
        if not cat_products:
            continue

        # Check room dimension compatibility for each candidate
        fitting_candidates = [
            p
            for p in cat_products
            if p["width_cm"] <= room_width_cm
            and p["depth_cm"] <= room_depth_cm
            and p["height_cm"] <= room_height_cm
        ]
        pool = fitting_candidates if fitting_candidates else cat_products

        # Respect user's explicit slot replacement selection if valid
        chosen = None
        if cat in replacements:
            for p in pool:
                if p["product_id"] == replacements[cat]:
                    chosen = p
                    break

        slots_left = max(1, len(cats) - idx)
        slot_budget = remaining_budget / slots_left

        scored: list[tuple[float, dict[str, Any]]] = []
        for p in pool:
            score = 0.0
            if p["width_cm"] <= room_width_cm and p["depth_cm"] <= room_depth_cm and p["height_cm"] <= room_height_cm:
                score += 40.0
            if style and style.lower() != "any" and p["style"].lower() == style.lower():
                score += 25.0
            if color_preference and color_preference.lower() in (p["color"] + " " + p["finish"]).lower():
                score += 20.0
            if p["price"] <= slot_budget:
                score += 18.0
            elif p["price"] <= remaining_budget:
                score += 6.0
            score += float(p["rating"]) * 2.0
            scored.append((score, p))

        scored.sort(key=lambda t: (t[0], -t[1]["price"]), reverse=True)
        if chosen is None:
            chosen = scored[0][1]

        fits_room = (
            chosen["width_cm"] <= room_width_cm
            and chosen["depth_cm"] <= room_depth_cm
            and chosen["height_cm"] <= room_height_cm
        )

        alternatives = [p for _, p in scored if p["product_id"] != chosen["product_id"]][:3]
        combined_total += float(chosen["price"])
        remaining_budget = max(0.0, remaining_budget - float(chosen["price"]))

        collection.append(
            {
                "slot_category": cat,
                "product": chosen,
                "fits_room": fits_room,
                "alternatives": alternatives,
            }
        )

    combined_total = round(combined_total, 2)
    within_budget = budget <= 0 or combined_total <= budget
    budget_diff = round(budget - combined_total, 2) if budget > 0 else 0.0
    layout_svg_uri = _build_bundle_layout_svg_uri(
        room_type, room_width_cm, room_depth_cm, collection
    )

    return {
        "ai_status": get_ai_status(),
        "room_type": room_type,
        "room_dimensions": {
            "width_cm": room_width_cm,
            "depth_cm": room_depth_cm,
            "height_cm": room_height_cm,
        },
        "style": style,
        "color_preference": color_preference,
        "budget": budget,
        "collection": collection,
        "combined_total": combined_total,
        "within_budget": within_budget,
        "budget_diff": budget_diff,
        "product_ids": [item["product"]["product_id"] for item in collection],
        "layout_svg_uri": layout_svg_uri,
    }
