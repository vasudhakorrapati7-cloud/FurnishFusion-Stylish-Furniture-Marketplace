"""Deterministic, varied Sample Demo Reviews per catalog product.

Every seeded review is explicitly flagged `is_sample = 1` and `is_verified_purchase = 0`
so the UI clearly labels them as Sample Demo Reviews and never presents them as
genuine verified orders.
"""

from __future__ import annotations

from typing import Any

from app.catalog_seed import CATALOG_SPECS

# Leave Oslo Cloud Sofa (ff-sofa-001) and Forma Tufted Sofa (ff-sofa-013) without
# seeded sample reviews so unreviewed display and genuine user review tests stay clean.
UNREVIEWED_DEMO_IDS = {"ff-sofa-001", "ff-sofa-013"}

REVIEWER_POOL = [
    "Rohan Mehta",
    "Priya Nair",
    "Vikram Singhania",
    "Kavita Kulkarni",
    "Arjun Deshmukh",
    "Sneha Chatterjee",
    "Meera Krishnan",
    "Siddharth Kapoor",
    "Divya Subramanian",
    "Nikhil Joshi",
    "Anjali Malhotra",
    "Karan Verma",
    "Neha Agarwal",
    "Aditya Rao",
    "Tanvi Parekh",
    "Suresh Iyer",
]

RATING_PROFILES = [
    [5, 4, 5, 3],      # avg 4.3
    [5, 5, 4],         # avg 4.7
    [4, 5],            # avg 4.5
    [5, 4, 4, 5],      # avg 4.5
    [4, 3, 5],         # avg 4.0
    [5, 5, 5],         # avg 5.0
    [4, 4, 5, 3],      # avg 4.0
    [5, 3, 4],         # avg 4.0
    [5],               # avg 5.0
    [4, 5, 4],         # avg 4.3
]

TITLE_TEMPLATES = {
    5: [
        "Rich {wood} grain and accurate {w} cm sizing",
        "Craftsmanship exceeded expectations in our {cat_low}",
        "Solid joinery and true-to-photo {finish} finish",
        "Fits our room layout seamlessly without crowding",
    ],
    4: [
        "Sturdy {wood} build with clean {finish} detailing",
        "Great proportions ({w} × {d} cm) for apartments",
        "Very happy with the comfort and timber quality",
        "Balanced design, delivery assembly took a bit of care",
    ],
    3: [
        "Good {wood} finish; double-check {d} cm depth first",
        "Attractive {style} silhouette, firmer feel than expected",
        "Solid frame, natural wood grain variation slightly darker",
    ],
}

BODY_TEMPLATES = {
    5: [
        "Ordered the {name} after checking the {w} × {d} × {h} cm measurements in Smart Space Scanner. The {material} craftsmanship and {finish} tone look warm in natural daylight.",
        "The proportions of this {cat_low} piece work wonderfully in our space. Zero wobble, smooth edges, and the {wood} grain gives the room an effortless architectural anchor.",
        "Delivered on schedule with white-glove placement. The {finish} finish matches the catalogue interior view closely and feels built to last.",
    ],
    4: [
        "We chose the {name} for its compact {w} × {d} cm footprint. Quality of the {material} is solid and everyday upkeep has been easy so far.",
        "Looks very refined once placed. Checking doorway clearance for the {h} cm height ahead of delivery saved us any hassle—solid recommendation overall.",
        "Clean lines and reliable build in {wood}. Cushioning and joinery feel sturdy, though pairing it with warm lighting really brings out the {color} finish.",
    ],
    3: [
        "Nice {style} styling on the {name} and well-packed timber frame. Note that the {color} shade leans slightly deeper in indoor warm lighting.",
        "Fits our floor plan cleanly at {w} × {d} cm. Would love slightly faster dispatch updates, though the finished furniture piece itself is dependable.",
    ],
}

DATES_POOL = [
    "2026-12-09T11:20:00+00:00",
    "2026-11-27T15:45:00+00:00",
    "2026-11-14T09:10:00+00:00",
    "2026-10-29T18:05:00+00:00",
    "2026-10-12T13:30:00+00:00",
    "2026-09-24T10:15:00+00:00",
]


def build_sample_reviews() -> list[dict[str, Any]]:
    """Build deterministic, unique sample/demo review records per seeded product."""
    records: list[dict[str, Any]] = []
    for p_idx, row in enumerate(CATALOG_SPECS):
        product_id, _slug, name, cat, _brand, _pr, _op, w, d, h, wood, mat, color, finish, style, *_ = row
        if product_id in UNREVIEWED_DEMO_IDS:
            continue

        profile = RATING_PROFILES[p_idx % len(RATING_PROFILES)]
        cat_low = cat.lower().rstrip("s") if cat.endswith("s") else cat.lower()
        for r_idx, stars in enumerate(profile):
            reviewer = REVIEWER_POOL[(p_idx * 3 + r_idx * 5) % len(REVIEWER_POOL)]
            titles = TITLE_TEMPLATES[stars]
            bodies = BODY_TEMPLATES[stars]
            title = titles[(p_idx + r_idx) % len(titles)].format(
                wood=wood, w=w, d=d, h=h, cat_low=cat_low, finish=finish, style=style
            )
            comment = bodies[(p_idx * 2 + r_idx) % len(bodies)].format(
                name=name,
                w=w,
                d=d,
                h=h,
                cat_low=cat_low,
                material=mat,
                finish=finish,
                wood=wood,
                color=color,
                style=style,
            )
            helpful = ((p_idx * 7 + r_idx * 3) % 14) + (3 if stars >= 4 else 1)
            not_helpful = 1 if (p_idx + r_idx) % 5 == 0 else 0
            created_at = DATES_POOL[(p_idx + r_idx) % len(DATES_POOL)]

            records.append(
                {
                    "product_id": product_id,
                    "reviewer_name": reviewer,
                    "rating": stars,
                    "title": title,
                    "comment": comment,
                    "is_verified_purchase": 0,
                    "is_sample": 1,
                    "helpful_count": helpful,
                    "not_helpful_count": not_helpful,
                    "created_at": created_at,
                }
            )
    return records
