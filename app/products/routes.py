"""Furniture catalog, homepage shopping sections, filters, sorting, reviews, and API."""

from __future__ import annotations

import html
import math

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from app.ai.dream_product import match_dream_product
from app.ai.image_utils import rgb_to_furniture_tone, validate_and_inspect_upload
from app.config import format_inr
from app.repositories import (
    CategoryRepository,
    ProductRepository,
    ReviewRepository,
    SearchHistoryRepository,
    WishlistRepository,
)
from app.security import login_required
from app.session_utils import get_current_user, get_owner_key

products_bp = Blueprint("products", __name__)

SHOP_SECTIONS = {
    "trending": "Trending Furniture",
    "bestsellers": "Best Sellers",
    "new_arrivals": "New Arrivals",
    "luxury": "Luxury Furniture",
    "budget": "Budget Furniture",
    "solid_wood": "Solid Wood Collection",
    "engineered_wood": "Engineered Wood",
    "teak": "Teak Furniture",
    "sheesham": "Sheesham Furniture",
    "walnut": "Walnut Furniture",
    "modern": "Modern Furniture",
    "traditional": "Traditional Furniture",
}


def _parse_float(raw: str) -> float | None:
    if not raw:
        return None
    try:
        val = float(raw)
        return val if val >= 0 else None
    except ValueError:
        return None


@products_bp.route("/")
def home():
    category_counts = ProductRepository.get_category_counts()
    categories = CategoryRepository.list_all()
    total_catalog_count = sum(category_counts.values())

    category_showcase = [
        {
            "name": cat["name"],
            "slug": cat["slug"],
            "description": cat["description"],
            "count": category_counts.get(cat["name"], 0),
            "image_key": cat["image_key"],
        }
        for cat in categories
    ]

    room_collections = [
        {
            "title": "Modern Living Rooms",
            "subtitle": "Bouclé sofas, travertine coffee tables & lounge chairs",
            "image_key": "images/hero-living.jpg",
            "category": "Sofas",
            "badge": "Interior Environment",
        },
        {
            "title": "Luxury Bedrooms",
            "subtitle": "Low-profile walnut platforms & fluted oak wardrobes",
            "image_key": "images/hero-bedroom.jpg",
            "category": "Beds",
            "badge": "Interior Environment",
        },
        {
            "title": "Elegant Dining Rooms",
            "subtitle": "Handcrafted European oak tables & woven cord seating",
            "image_key": "images/hero-dining.jpg",
            "category": "Dining Tables",
            "badge": "Interior Environment",
        },
        {
            "title": "Minimalist Study Rooms",
            "subtitle": "Executive walnut desks, modular bookshelves & shelves",
            "image_key": "images/ai-studio-preview.jpg",
            "category": "Study Tables",
            "badge": "Interior Environment",
        },
    ]

    wood_textures = [
        {
            "name": "Burmese Teak",
            "origin": "Satin Oil Finish",
            "desc": "Golden-brown straight timber grain prized for heirloom wardrobes and cabinets.",
            "image_key": "images/textures/teak-wood.jpg",
            "wood_type": "Teak",
            "kind": "Macro Photo",
        },
        {
            "name": "Sheesham Rosewood",
            "origin": "Hand-Rubbed Wax",
            "desc": "Rich chocolate-amber swirling grain celebrated for handcrafted beds and tables.",
            "image_key": "images/textures/sheesham-wood.jpg",
            "wood_type": "Sheesham",
            "kind": "Macro Photo",
        },
        {
            "name": "American Black Walnut",
            "origin": "Matte Hardwax Oil",
            "desc": "Deep espresso tones and flowing cathedral grain across desks and platforms.",
            "image_key": "images/textures/walnut-wood.jpg",
            "wood_type": "Walnut",
            "kind": "Macro Photo",
        },
        {
            "name": "European White Oak",
            "origin": "Blonde Matte Seal",
            "desc": "Crisp honey rays and durable fine grain used across dining tables and sofas.",
            "image_key": "images/textures/oak-wood.jpg",
            "wood_type": "Oak",
            "kind": "Macro Photo",
        },
        {
            "name": "Golden Mango Wood",
            "origin": "Warm Amber Polish",
            "desc": "Distinctive organic warm streaks suited to contemporary sideboards and shelving.",
            "image_key": "images/textures/mango-wood.jpg",
            "wood_type": "Mango",
            "kind": "Macro Photo",
        },
        {
            "name": "Natural Acacia",
            "origin": "Satin Timber Finish",
            "desc": "Contrasting warm heartwood tones engineered for everyday durability.",
            "image_key": "images/textures/acacia-wood.jpg",
            "wood_type": "Acacia",
            "kind": "Macro Photo",
        },
        {
            "name": "Precision Engineered Wood",
            "origin": "Matte Moisture-Sealed",
            "desc": "Warp-resistant modern veneer & engineered panels for wardrobes and kids suites.",
            "image_key": "images/textures/engineered-wood.jpg",
            "wood_type": "Engineered Wood",
            "kind": "Macro Photo",
        },
    ]

    testimonials = [
        {
            "quote": "Smart Space Scanner saved us from ordering a sofa that wouldn't clear our alcove radiator. The cm clearance breakdown was spot on.",
            "author": "Elena Rostova",
            "location": "New York, NY",
            "piece": "Oslo Cloud Bouclé Sofa",
        },
        {
            "quote": "Used Complete My Room for our new oak dining suite—matched our Sienna table with Finn cord chairs and stayed ₹12,000 under budget.",
            "author": "Aarav & Priya Kapoor",
            "location": "Bengaluru, KA",
            "piece": "Sienna Solid Oak Dining Table",
        },
        {
            "quote": "Uploaded a walnut credenza photo to My Dream Product and found the Nordic 3-Door Sideboard in seconds with verified timber specs.",
            "author": "Hannah Lindqvist",
            "location": "Seattle, WA",
            "piece": "Nordic 3-Door Oak Sideboard",
        },
    ]

    return render_template(
        "index.html",
        total_catalog_count=total_catalog_count,
        category_showcase=category_showcase,
        room_collections=room_collections,
        wood_textures=wood_textures,
        testimonials=testimonials,
        trending_products=ProductRepository.list_products(section="trending", limit=10),
        bestseller_products=ProductRepository.list_products(section="bestsellers", limit=6),
        new_arrival_products=ProductRepository.list_products(section="new_arrivals", limit=6),
        luxury_products=ProductRepository.list_products(section="luxury", sort="price_desc", limit=4),
        budget_products=ProductRepository.list_products(section="budget", sort="price_asc", limit=4),
        teak_products=ProductRepository.list_products(section="teak", limit=4),
        sheesham_products=ProductRepository.list_products(section="sheesham", limit=4),
        walnut_products=ProductRepository.list_products(section="walnut", limit=4),
        modern_products=ProductRepository.list_products(section="modern", limit=4),
        traditional_products=ProductRepository.list_products(section="traditional", limit=4),
        solid_wood_products=ProductRepository.list_products(section="solid_wood", limit=6),
    )


@products_bp.route("/shop")
@products_bp.route("/search")
def shop():
    query = request.args.get("q", "").strip()
    section = request.args.get("section", "").strip()
    category = request.args.get("category", "All").strip()
    style = request.args.get("style", "All").strip()
    wood_type = request.args.get("wood_type", "All").strip()
    material = request.args.get("material", "All").strip()
    color = request.args.get("color", "All").strip()
    brand = request.args.get("brand", "All").strip()
    size = request.args.get("size", "all").strip()
    availability = request.args.get("availability", "all").strip()
    sort = request.args.get("sort", "featured").strip()
    raw_min_price = request.args.get("min_price", "").strip()
    raw_max_price = request.args.get("max_price", "").strip()

    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 24

    owner_key = get_owner_key()
    user = get_current_user()
    if query:
        SearchHistoryRepository.record(
            owner_key, query, user["user_id"] if user else None
        )

    min_price = _parse_float(raw_min_price)
    max_price = _parse_float(raw_max_price)

    all_matching = ProductRepository.list_products(
        query=query,
        category=category,
        style=style,
        wood_type=wood_type,
        material=material,
        color=color,
        brand=brand,
        size=size,
        availability=availability,
        section=section,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
    )

    total_count = len(all_matching)
    total_pages = max(1, math.ceil(total_count / per_page))
    page = min(page, total_pages)
    start = (page - 1) * per_page
    products = all_matching[start : start + per_page]

    return render_template(
        "shop.html",
        products=products,
        active_query=query,
        active_section=section,
        section_label=SHOP_SECTIONS.get(section, ""),
        shop_sections=SHOP_SECTIONS,
        active_category=category,
        active_style=style,
        active_wood_type=wood_type,
        active_material=material,
        active_color=color,
        active_brand=brand,
        active_size=size,
        active_availability=availability,
        active_sort=sort,
        active_min_price=raw_min_price,
        active_max_price=raw_max_price,
        styles=ProductRepository.get_styles(),
        wood_types=ProductRepository.get_wood_types(),
        materials=ProductRepository.get_materials(),
        colors=ProductRepository.get_colors(),
        brands=ProductRepository.get_brands(),
        category_counts=ProductRepository.get_category_counts(),
        recent_searches=SearchHistoryRepository.list_recent(owner_key),
        total_count=total_count,
        page=page,
        total_pages=total_pages,
    )


@products_bp.route("/product/<slug>/spec-sheet.svg")
def product_spec_sheet(slug: str):
    """Serve an architectural dimension & craft detail card SVG for gallery slide 4."""
    product = ProductRepository.get_by_slug(slug)
    if not product:
        abort(404)

    w = int(product["width_cm"])
    d = int(product["depth_cm"])
    h = int(product["height_cm"])
    # Proportional schematic rectangle clamped neatly inside viewport
    scale = min(320 / max(w, 40), 180 / max(h, 40))
    box_w = max(90, int(w * scale))
    box_h = max(70, int(h * scale))
    box_x = 400 - (box_w // 2)
    box_y = 235 - (box_h // 2)

    safe_name = html.escape(product["name"][:46])
    safe_cat = html.escape(product["category"])
    safe_mat = html.escape(product["material"][:44])
    safe_finish = html.escape(f"{product['color']} · {product['finish']}"[:44])
    safe_dims = html.escape(product["dimensions"])
    safe_price = html.escape(format_inr(product["price"]))
    safe_safety = html.escape((product["safety_info"] or "")[:72])

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="800" height="600">
  <rect width="800" height="600" fill="#F4EFE6"/>
  <rect x="24" y="24" width="752" height="552" rx="18" fill="#FAF8F5" stroke="#D7CCBA" stroke-width="2"/>
  <text x="52" y="64" fill="#A95C38" font-family="sans-serif" font-size="13" font-weight="700" letter-spacing="1.4">{safe_cat.upper()} · ARCHITECTURAL SPECIFICATION CARD</text>
  <text x="52" y="96" fill="#1C1815" font-family="Georgia,serif" font-size="24" font-weight="700">{safe_name}</text>
  <line x1="52" y1="116" x2="748" y2="116" stroke="#E5DEC9" stroke-width="1.5"/>

  <g stroke="#C6B8A3" stroke-width="1" stroke-dasharray="4 4">
    <line x1="{box_x}" y1="138" x2="{box_x}" y2="365"/>
    <line x1="{box_x + box_w}" y1="138" x2="{box_x + box_w}" y2="365"/>
  </g>
  <rect x="{box_x}" y="{box_y}" width="{box_w}" height="{box_h}" rx="10" fill="#EFE6D8" stroke="#A95C38" stroke-width="3"/>
  <rect x="{box_x + 12}" y="{box_y + 12}" width="{max(24, box_w - 24)}" height="{max(20, box_h - 24)}" rx="6" fill="none" stroke="#8C6D4F" stroke-width="1.5" stroke-dasharray="6 4"/>
  <text x="400" y="{box_y + box_h // 2 + 5}" text-anchor="middle" fill="#1C1815" font-family="sans-serif" font-size="15" font-weight="700">W {w} cm × D {d} cm × H {h} cm</text>

  <line x1="{box_x}" y1="382" x2="{box_x + box_w}" y2="382" stroke="#1C1815" stroke-width="2"/>
  <text x="400" y="402" text-anchor="middle" fill="#4E4741" font-family="sans-serif" font-size="13" font-weight="600">Confirmed Footprint Width: {w} cm (Recommended Doorway/Walkway Margin: +50 cm)</text>

  <rect x="52" y="426" width="336" height="68" rx="10" fill="#F2EDE4" stroke="#DED4C4"/>
  <text x="68" y="450" fill="#7A6E63" font-family="sans-serif" font-size="11" font-weight="700">MATERIAL &amp; TIMBER</text>
  <text x="68" y="476" fill="#1C1815" font-family="sans-serif" font-size="14" font-weight="600">{safe_mat}</text>

  <rect x="412" y="426" width="336" height="68" rx="10" fill="#F2EDE4" stroke="#DED4C4"/>
  <text x="428" y="450" fill="#7A6E63" font-family="sans-serif" font-size="11" font-weight="700">COLOUR, FINISH &amp; PRICE</text>
  <text x="428" y="476" fill="#1C1815" font-family="sans-serif" font-size="14" font-weight="600">{safe_finish} · {safe_price}</text>

  <rect x="52" y="508" width="696" height="44" rx="8" fill="#E9EFEA" stroke="#C6D5C9"/>
  <text x="68" y="535" fill="#29412F" font-family="sans-serif" font-size="12" font-weight="600">CLEARANCE &amp; SAFETY ({safe_dims}): {safe_safety}</text>
</svg>"""
    return Response(svg, mimetype="image/svg+xml")


@products_bp.route("/product/<slug>")
def product_detail(slug: str):
    product = ProductRepository.get_by_slug(slug)
    if not product:
        abort(404)

    review_sort = request.args.get("review_sort", "recent").strip().lower()
    if review_sort not in ("recent", "helpful", "highest"):
        review_sort = "recent"

    owner_key = get_owner_key()
    user = get_current_user()
    related = ProductRepository.get_related(
        product["category"], product["product_id"], limit=3
    )
    wishlist_ids = WishlistRepository.get_product_ids(owner_key)
    reviews = ReviewRepository.list_for_product(
        product["product_id"], sort=review_sort, viewer_owner_key=owner_key
    )
    rating_summary = ReviewRepository.get_rating_summary(product["product_id"])
    can_verified_review = (
        ReviewRepository.has_verified_purchase(user["user_id"], product["product_id"])
        if user
        else False
    )
    return render_template(
        "product_detail.html",
        product=product,
        related_products=related,
        in_wishlist=(product["product_id"] in wishlist_ids),
        reviews=reviews,
        rating_summary=rating_summary,
        active_review_sort=review_sort,
        can_verified_review=can_verified_review,
    )


@products_bp.route("/product/<slug>/review", methods=["POST"])
@login_required
def submit_review(slug: str):
    product = ProductRepository.get_by_slug(slug)
    if not product:
        abort(404)

    user = get_current_user()
    assert user is not None
    title = (request.form.get("title") or "").strip()
    comment = (request.form.get("comment") or "").strip()
    try:
        rating = int(request.form.get("rating", 5))
    except (TypeError, ValueError):
        rating = 5

    if len(comment) < 5:
        flash("Please write at least 5 characters for your review.", "error")
        return redirect(url_for("products.product_detail", slug=slug))

    ReviewRepository.add_review(
        product_id=product["product_id"],
        user_id=user["user_id"],
        reviewer_name=user["full_name"],
        rating=rating,
        comment=comment,
        title=title,
    )
    flash("Thank you! Your review has been published.", "success")
    return redirect(url_for("products.product_detail", slug=slug))


@products_bp.route("/reviews/<int:review_id>/vote", methods=["POST"])
def vote_review(review_id: int):
    payload = request.get_json(silent=True) if request.is_json else request.form
    vote_type = (payload.get("vote_type") or "").strip().lower()
    res = ReviewRepository.vote_review(review_id, get_owner_key(), vote_type)
    if not res:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "Review vote failed."}), 400
        flash("Unable to record review vote.", "error")
        return redirect(request.referrer or url_for("products.shop"))

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"ok": True, **res})
    return redirect(request.referrer or url_for("products.shop"))


@products_bp.route("/api/products")
def api_products():
    """JSON endpoint for full catalog filtering, sections, and sorting."""
    query = request.args.get("q", "").strip()
    section = request.args.get("section", "").strip()
    category = request.args.get("category", "All").strip()
    style = request.args.get("style", "All").strip()
    wood_type = request.args.get("wood_type", "All").strip()
    material = request.args.get("material", "All").strip()
    color = request.args.get("color", "All").strip()
    brand = request.args.get("brand", "All").strip()
    size = request.args.get("size", "all").strip()
    availability = request.args.get("availability", "all").strip()
    sort = request.args.get("sort", "featured").strip()
    min_price = _parse_float(request.args.get("min_price", "").strip())
    max_price = _parse_float(request.args.get("max_price", "").strip())

    products = ProductRepository.list_products(
        query=query,
        category=category,
        style=style,
        wood_type=wood_type,
        material=material,
        color=color,
        brand=brand,
        size=size,
        availability=availability,
        section=section,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
    )
    return jsonify({"ok": True, "count": len(products), "products": products})


@products_bp.route("/api/search/suggest")
def api_search_suggest():
    """Live autocomplete suggestions across products, categories, materials, brands, and styles."""
    q = request.args.get("q", "").strip()
    owner_key = get_owner_key()
    suggestions = ProductRepository.suggest(q, limit=6)
    recent = SearchHistoryRepository.list_recent(owner_key, limit=6)
    return jsonify({"ok": True, "query": q, "recent": recent, **suggestions})


@products_bp.route("/api/search/history/clear", methods=["POST"])
def api_clear_search_history():
    SearchHistoryRepository.clear(get_owner_key())
    return jsonify({"ok": True, "recent": []})


@products_bp.route("/api/search/history/remove", methods=["POST"])
def api_remove_search_history_term():
    payload = request.get_json(silent=True) if request.is_json else request.form
    term = (payload.get("query") or "").strip() if payload else ""
    owner_key = get_owner_key()
    if term:
        SearchHistoryRepository.remove_term(owner_key, term)
    return jsonify({"ok": True, "recent": SearchHistoryRepository.list_recent(owner_key, limit=6)})


@products_bp.route("/api/search/visual", methods=["POST"])
def api_visual_search():
    """Visual / Camera furniture search against the existing catalog database."""
    file_storage = request.files.get("image") or request.files.get("reference_image")
    if not file_storage or not getattr(file_storage, "filename", ""):
        return jsonify({"ok": False, "error": "Please select or capture a furniture photo first."}), 400

    inspected = validate_and_inspect_upload(
        file_storage,
        max_bytes=5 * 1024 * 1024,
    )
    if not inspected.get("ok"):
        return jsonify({"ok": False, "error": inspected.get("error") or "Invalid image file."}), 400

    client_rgb = (request.form.get("client_rgb_hint") or "").strip()
    if inspected.get("avg_rgb") is None and client_rgb:
        try:
            parts = tuple(max(0, min(255, int(p))) for p in client_rgb.split(",")[:3])
            if len(parts) == 3:
                inspected["avg_rgb"] = parts
                inspected["estimated_tone"] = rgb_to_furniture_tone(parts)
        except ValueError:
            pass

    hint_category = (request.form.get("category") or "").strip()
    match_res = match_dream_product(
        image_info=inspected,
        category=hint_category,
    )
    combined = (match_res.get("exact_matches") or []) + (match_res.get("similar_matches") or [])
    results = []
    for entry in combined[:8]:
        p = entry["product"]
        results.append(
            {
                "product_id": p["product_id"],
                "slug": p["slug"],
                "name": p["name"],
                "category": p["category"],
                "wood_type": p["wood_type"],
                "material": p["material"],
                "price": p["price"],
                "price_formatted": format_inr(p["price"]),
                "image_url": p["image_url"],
                "similarity_score": entry["similarity_score"],
                "evidence": entry["evidence"],
            }
        )
    return jsonify(
        {
            "ok": True,
            "detected_tone": match_res.get("detected_tone", "Neutral"),
            "ai_status": match_res.get("ai_status"),
            "count": len(results),
            "products": results,
        }
    )


def _parse_voice_transcript(transcript: str) -> dict[str, str]:
    """Extract clean search keywords, category, and wood type from natural voice speech."""
    raw = (transcript or "").strip()
    lower = raw.lower()
    fillers = (
        "show me ",
        "find me ",
        "search for ",
        "looking for ",
        "i want ",
        "can you show ",
        "please show ",
        "show ",
        "find ",
    )
    cleaned = lower
    for f in fillers:
        if cleaned.startswith(f):
            cleaned = cleaned[len(f) :]
            break

    category = "All"
    cat_keywords = [
        ("dining table", "Dining Tables"),
        ("dining", "Dining Tables"),
        ("coffee table", "Coffee Tables"),
        ("study table", "Study Tables"),
        ("study desk", "Study Tables"),
        ("desk", "Study Tables"),
        ("bookshelf", "Bookshelves"),
        ("bookcase", "Bookshelves"),
        ("wardrobe", "Wardrobes"),
        ("closet", "Wardrobes"),
        ("armoire", "Wardrobes"),
        ("cabinet", "Cabinets"),
        ("sideboard", "Cabinets"),
        ("sofa", "Sofas"),
        ("couch", "Sofas"),
        ("bed", "Beds"),
        ("chair", "Chairs"),
        ("shelf", "Shelves"),
        ("shelves", "Shelves"),
    ]
    for kw, cat_name in cat_keywords:
        if kw in cleaned:
            category = cat_name
            break

    wood_type = "All"
    for w in ("Teak", "Sheesham", "Walnut", "Oak", "Mango", "Acacia", "Engineered Wood"):
        if w.lower() in cleaned:
            wood_type = w
            break

    stop_words = {"show", "me", "find", "a", "an", "the", "with", "in", "for", "of", "wooden", "wood", "furniture", "solid"}
    tokens = [t.strip(".,!?") for t in cleaned.split() if t.strip(".,!?")]
    core_tokens = [t for t in tokens if t not in stop_words]
    search_query = " ".join(core_tokens).strip() or cleaned.strip() or raw
    return {
        "raw": raw,
        "query": search_query,
        "category": category,
        "wood_type": wood_type,
    }


@products_bp.route("/api/search/voice")
def api_voice_search():
    """Convert spoken voice transcript into structured furniture catalog search results."""
    transcript = request.args.get("transcript", "").strip()
    if not transcript:
        return jsonify({"ok": False, "error": "No spoken phrase received."}), 400

    parsed = _parse_voice_transcript(transcript)
    owner_key = get_owner_key()
    user = get_current_user()
    SearchHistoryRepository.record(owner_key, parsed["query"], user["user_id"] if user else None)

    products = ProductRepository.list_products(
        query=parsed["query"],
        category=parsed["category"],
        wood_type=parsed["wood_type"],
        limit=12,
    )
    if not products:
        products = ProductRepository.list_products(
            category=parsed["category"],
            wood_type=parsed["wood_type"],
            limit=12,
        )
    return jsonify(
        {
            "ok": True,
            "parsed": parsed,
            "count": len(products),
            "redirect_url": url_for(
                "products.shop",
                q="" if parsed["category"] != "All" and not parsed["query"] else parsed["query"],
                category=parsed["category"],
                wood_type=parsed["wood_type"],
            ),
            "products": [
                {
                    "product_id": p["product_id"],
                    "slug": p["slug"],
                    "name": p["name"],
                    "category": p["category"],
                    "wood_type": p["wood_type"],
                    "price": p["price"],
                    "price_formatted": format_inr(p["price"]),
                    "image_url": p["image_url"],
                }
                for p in products
            ],
        }
    )
