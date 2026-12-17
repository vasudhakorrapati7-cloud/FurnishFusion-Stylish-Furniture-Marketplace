"""AI Room Preview: illustrative room+furniture composite preview generator."""

from __future__ import annotations

import base64
import html
import re
import uuid
from pathlib import Path
from typing import Any

from flask import current_app

from app.ai.ai_client import call_vision_json, get_ai_status


PLACEMENT_COORDS = {
    "Left": (130, 260, 0.72),
    "Center": (340, 275, 0.76),
    "Right": (550, 260, 0.72),
    "Foreground Left": (150, 325, 0.88),
    "Foreground Right": (520, 325, 0.88),
    "Background Center": (340, 200, 0.56),
}


def _extract_svg_inner(svg_path: Path) -> str:
    """Extract inner furniture geometry safely for embedding inside the composite preview."""
    if not svg_path.exists():
        return '<rect x="80" y="80" width="320" height="180" rx="14" fill="#D5AF82" stroke="#9A7049" stroke-width="3"/>'
    suffix = svg_path.suffix.lower()
    if suffix in (".jpg", ".jpeg", ".png", ".webp"):
        mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else f"image/{suffix.lstrip('.')}"
        encoded = base64.b64encode(svg_path.read_bytes()).decode("ascii")
        return f'<image href="data:{mime};base64,{encoded}" x="0" y="0" width="480" height="340" preserveAspectRatio="xMidYMid meet"/>'
    raw = svg_path.read_text(encoding="utf-8")
    piece_match = re.search(
        r'<g id="furniture-piece"[^>]*>(.*)</g>\s*</svg>',
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if piece_match:
        return piece_match.group(1)
    match = re.search(r"<svg[^>]*>(.*)</svg>", raw, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else raw


def generate_room_preview_composite(
    room_bytes: bytes,
    room_mime_type: str,
    product: dict[str, Any],
    placement: str = "Center",
) -> dict[str, Any]:
    """Generate a private illustrative composite SVG preserving the uploaded room photo.

    Clearly marks the generated preview as an illustrative concept, NOT proof of
    exact dimensions or physical fit.
    """
    ai_status = get_ai_status()
    ai_placement_advice = None
    if ai_status["configured"]:
        prompt = (
            f"Given a room photograph and the furniture piece '{product['name']}' "
            f"({product['dimensions']}, {product['finish']}), intended placement '{placement}'. "
            "Return JSON with keys: lighting_match (string), styling_note (string), "
            "recommended_scale_note (string)."
        )
        res = call_vision_json(prompt, room_bytes, room_mime_type)
        ai_status = res["status"]
        if res["ai_used"] and isinstance(res["data"], dict):
            ai_placement_advice = res["data"]

    if placement not in PLACEMENT_COORDS:
        placement = "Center"
    tx, ty, scale = PLACEMENT_COORDS[placement]

    static_root = Path(current_app.root_path) / "static"
    product_svg_path = static_root / product["image_key"].lstrip("/")
    product_inner = _extract_svg_inner(product_svg_path)

    room_b64 = base64.b64encode(room_bytes).decode("ascii")
    room_uri = f"data:{room_mime_type};base64,{room_b64}"

    safe_name = html.escape(product["name"])
    safe_dims = html.escape(product["dimensions"])
    safe_placement = html.escape(placement)

    svg_doc = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 600" width="960" height="600">
  <defs>
    <filter id="dropShadow" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="8" flood-color="#1C1815" flood-opacity="0.32"/>
    </filter>
  </defs>
  <rect width="960" height="600" fill="#1C1815"/>
  <image href="{room_uri}" x="0" y="0" width="960" height="600" preserveAspectRatio="xMidYMid slice"/>
  <rect x="0" y="0" width="960" height="44" fill="rgba(28, 24, 21, 0.78)"/>
  <text x="20" y="27" fill="#FAF8F5" font-family="sans-serif" font-size="13" font-weight="600">
    ILLUSTRATIVE CONCEPT PREVIEW · NOT PROOF OF EXACT PHYSICAL FIT OR DIMENSIONS
  </text>
  <g transform="translate({tx}, {ty}) scale({scale})" filter="url(#dropShadow)">
    {product_inner}
  </g>
  <rect x="18" y="540" width="924" height="44" rx="10" fill="rgba(28, 24, 21, 0.82)"/>
  <text x="34" y="567" fill="#FAF8F5" font-family="sans-serif" font-size="14" font-weight="600">
    {safe_name} ({safe_dims}) · Placement: {safe_placement}
  </text>
</svg>"""

    preview_filename = f"preview-{uuid.uuid4().hex}.svg"
    upload_dir = Path(current_app.config["PRIVATE_UPLOAD_DIR"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    (upload_dir / preview_filename).write_text(svg_doc, encoding="utf-8")

    return {
        "preview_filename": preview_filename,
        "placement": placement,
        "ai_status": ai_status,
        "ai_placement_advice": ai_placement_advice,
        "is_ai_generated": bool(ai_status["configured"] and ai_placement_advice),
        "disclaimer": (
            "Illustrative Concept Only: This preview visualizes placement and aesthetic pairing while preserving "
            "your room photo. It is not proof of exact physical dimensions or clearance—verify fit in Smart Space Scanner."
        ),
    }
