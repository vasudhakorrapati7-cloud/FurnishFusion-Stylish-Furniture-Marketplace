"""My Dream Product: honest reference image & specification catalog matching."""

from __future__ import annotations

from typing import Any

from app.ai.ai_client import call_vision_json, get_ai_status
from app.config import format_inr
from app.repositories import ProductRepository


def match_dream_product(
    image_info: dict[str, Any],
    brand: str = "",
    model_query: str = "",
    category: str = "",
    budget: float | None = None,
    preferred_color: str = "",
    preferred_material: str = "",
) -> dict[str, Any]:
    """Compare uploaded furniture reference image and metadata against the real catalog.

    Strictly avoids claiming an 'Exact Match' unless sufficient verifiable evidence
    (matching brand + model/product name tokens) exists in catalog records.
    """
    ai_status = get_ai_status()
    ai_tags: dict[str, Any] = {}
    if ai_status["configured"] and image_info.get("bytes"):
        prompt = (
            "Analyze this furniture reference image. Return JSON with keys: "
            "detected_category (one of Sofas, Beds, Wardrobes, Dining Tables, Chairs, Coffee Tables, Study Tables, Cabinets, Bookshelves, Shelves), "
            "detected_material (string), detected_color (string), detected_style (string), "
            "keywords (list of 4 short strings)."
        )
        vision_res = call_vision_json(
            prompt, image_info["bytes"], image_info.get("mime_type", "image/jpeg")
        )
        ai_status = vision_res["status"]
        if vision_res["ai_used"] and isinstance(vision_res["data"], dict):
            ai_tags = vision_res["data"]

    products = ProductRepository.list_products()
    inferred_tone = image_info.get("estimated_tone", "Neutral")
    eff_category = category or ai_tags.get("detected_category", "")
    eff_color = preferred_color or ai_tags.get("detected_color", "")
    eff_material = preferred_material or ai_tags.get("detected_material", "")
    ai_keywords = [str(k).lower() for k in (ai_tags.get("keywords") or [])]

    exact_matches: list[dict[str, Any]] = []
    similar_matches: list[dict[str, Any]] = []

    brand_clean = brand.strip().lower()
    model_clean = model_query.strip().lower()
    model_tokens = [t for t in model_clean.split() if len(t) >= 3]

    for prod in products:
        prod_text = " ".join(
            [
                prod["name"],
                prod["brand"],
                prod["category"],
                prod["material"],
                prod["color"],
                prod["finish"],
                prod["style"],
                prod["short_description"],
            ]
        ).lower()

        score = 0
        evidence: list[str] = []

        # Category signal
        if eff_category and eff_category.lower() != "all":
            if prod["category"].lower() == eff_category.lower():
                score += 30
                evidence.append(f"Category matches ({prod['category']}).")

        # Brand & model evidence check
        brand_hit = bool(brand_clean and brand_clean in prod["brand"].lower())
        if brand_hit:
            score += 25
            evidence.append(f"Brand matches catalog record ({prod['brand']}).")

        model_hits = [t for t in model_tokens if t in prod["name"].lower() or t in prod["slug"].lower()]
        if model_hits:
            score += min(35, 15 * len(model_hits))
            evidence.append("Model keywords matched in product title.")

        # Color & image tone matching
        if eff_color and eff_color.lower() in (prod["color"] + " " + prod["finish"]).lower():
            score += 18
            evidence.append(f"Colour matches preference ({prod['finish']}).")
        elif inferred_tone != "Neutral":
            tone_words = [w.strip().lower() for w in inferred_tone.replace("/", " ").split() if len(w) > 2]
            if any(w in prod_text for w in tone_words):
                score += 12
                evidence.append(f"Image tone ({inferred_tone}) aligns with {prod['finish']}.")

        # Material matching
        if eff_material and eff_material.lower() in prod["material"].lower():
            score += 16
            evidence.append(f"Material matches ({prod['material']}).")

        # Budget alignment
        if budget and budget > 0:
            if prod["price"] <= budget:
                score += 10
                evidence.append(f"Within {format_inr(budget)} budget.")
            elif prod["price"] <= budget * 1.15:
                score += 4

        # AI vision keywords if AI configured
        kw_hits = [kw for kw in ai_keywords if kw in prod_text]
        if kw_hits:
            score += min(15, 5 * len(kw_hits))
            evidence.append(f"AI vision descriptors matched: {', '.join(kw_hits)}.")

        # Strict Exact Match Gate: NEVER claim exact match without verified brand + model evidence
        is_exact = bool(brand_hit and model_tokens and len(model_hits) == len(model_tokens))
        normalized_score = min(99 if is_exact else 91, max(18, score)) if score > 0 else 15

        item = {
            "product": prod,
            "similarity_score": normalized_score,
            "match_type": "Verified Exact Match" if is_exact else "Visually / Spec Similar",
            "is_exact_match": is_exact,
            "evidence": evidence or ["Catalog alternative in similar modern timber/stone palette."],
        }
        if is_exact:
            exact_matches.append(item)
        elif score >= 15:
            similar_matches.append(item)

    similar_matches.sort(key=lambda x: (x["similarity_score"], x["product"]["rating"]), reverse=True)
    if not similar_matches and not exact_matches:
        # Return top featured items honestly labelled as general alternatives (low score)
        for prod in products[:4]:
            similar_matches.append(
                {
                    "product": prod,
                    "similarity_score": 20,
                    "match_type": "Catalog Alternative",
                    "is_exact_match": False,
                    "evidence": ["No strong specification match found; showing curated catalog alternative."],
                }
            )

    return {
        "ai_status": ai_status,
        "ai_tags": ai_tags,
        "image_summary": {
            "format": image_info.get("format"),
            "width_px": image_info.get("width_px"),
            "height_px": image_info.get("height_px"),
            "estimated_tone": inferred_tone,
        },
        "exact_match_found": len(exact_matches) > 0,
        "exact_matches": exact_matches,
        "similar_matches": similar_matches[:6],
        "honesty_note": (
            "Exact match verified via matching brand and model specifications."
            if exact_matches
            else "No exact brand/model match confirmed from the uploaded image alone—displaying visually and specification-similar catalog pieces."
        ),
    }
