"""Data access repositories for FurnishFusion.

Implements SQLite persistence with clean owner_key partitioning (`user:<id>` or
`guest:<token>`) so AWS DynamoDB migration maps cleanly to the same repository API.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash

from app.aws.dynamodb_service import get_dynamodb_provider
from app.aws.s3_service import get_media_storage
from app.config import Config
from app.db import get_db


def _is_dynamodb_backend() -> bool:
    return (current_app.config.get("STORAGE_BACKEND") or "sqlite").lower() == "dynamodb"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(text: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return base or f"furniture-{uuid.uuid4().hex[:6]}"


def _match_texture_asset(material: str) -> tuple[str, str]:
    mat = (material or "").lower()
    if "engineered" in mat:
        return "images/textures/engineered-wood.jpg", "Precision Engineered Wood Finish"
    if "walnut" in mat:
        return "images/textures/walnut-wood.jpg", "American Walnut Grain Close-Up"
    if "teak" in mat:
        return "images/textures/teak-wood.jpg", "Burmese Teak Wood Grain Photo"
    if "sheesham" in mat or "rosewood" in mat:
        return "images/textures/sheesham-wood.jpg", "Sheesham Rosewood Grain Photo"
    if "mango" in mat:
        return "images/textures/mango-wood.jpg", "Solid Mango Wood Grain Close-Up"
    if "acacia" in mat:
        return "images/textures/acacia-wood.jpg", "Natural Acacia Grain Close-Up"
    return "images/textures/oak-wood.jpg", "European White Oak Grain Close-Up"


def _serialize_product(row) -> dict[str, Any]:
    media = get_media_storage()
    item = dict(row)
    item["image_url"] = media.get_image_url(item["image_key"])
    tex_key, tex_caption = _match_texture_asset(item.get("material", ""))
    item["gallery_items"] = [
        {
            "url": item["image_url"],
            "caption": f"Product View — {item['name']}",
            "kind": "Product View",
        },
        {
            "url": media.get_image_url(tex_key),
            "caption": f"{tex_caption} ({item.get('material', '')})",
            "kind": "Wood & Material Finish",
        },
        {
            "url": f"/product/{item['slug']}/spec-sheet.svg",
            "caption": f"Dimensions & Blueprint — {item['dimensions']}",
            "kind": "Dimensions & Details",
        },
    ]
    item["gallery_urls"] = [g["url"] for g in item["gallery_items"]]
    item["has_discount"] = bool(
        item.get("original_price") and item["original_price"] > item["price"]
    )
    if item["has_discount"]:
        item["discount_percent"] = round(
            (1 - (item["price"] / item["original_price"])) * 100
        )
    else:
        item["discount_percent"] = 0

    qty = int(item.get("stock_qty", 0))
    item["stock_qty"] = qty
    item["in_stock"] = qty > 0
    if qty <= 0:
        item["stock_status"] = "Out of Stock"
        item["stock_badge_class"] = "stock-out"
    elif qty <= 4:
        item["stock_status"] = f"Limited Stock ({qty} left)"
        item["stock_badge_class"] = "stock-low"
    else:
        item["stock_status"] = f"In Stock ({qty} available)"
        item["stock_badge_class"] = "stock-in"

    rev_cnt = int(item.get("review_count") or 0)
    item["review_count"] = rev_cnt
    item["has_genuine_reviews"] = rev_cnt > 0 and float(item.get("rating") or 0) > 0
    return item


class CategoryRepository:
    """Furniture category metadata."""

    @staticmethod
    def list_all() -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute("SELECT * FROM categories ORDER BY sort_order ASC, id ASC").fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def get_by_name(name: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            "SELECT * FROM categories WHERE LOWER(name) = LOWER(?)", (name.strip(),)
        ).fetchone()
        return dict(row) if row else None


class ProductRepository:
    """Furniture catalog queries, filtering, and admin CRUD."""

    @staticmethod
    def list_products(
        query: str = "",
        category: str = "",
        style: str = "",
        wood_type: str = "",
        material: str = "",
        color: str = "",
        brand: str = "",
        size: str = "",
        availability: str = "",
        section: str = "",
        min_price: float | None = None,
        max_price: float | None = None,
        sort: str = "featured",
        featured_only: bool = False,
        trending_only: bool = False,
        bestseller_only: bool = False,
        new_arrival_only: bool = False,
        in_stock_only: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        db = get_db()
        sql = "SELECT * FROM products WHERE 1=1"
        params: list[Any] = []

        if category and category.lower() != "all":
            sql += " AND LOWER(category) = LOWER(?)"
            params.append(category.strip())

        if style and style.lower() != "all":
            sql += " AND LOWER(style) = LOWER(?)"
            params.append(style.strip())

        if wood_type and wood_type.lower() != "all":
            sql += " AND LOWER(wood_type) = LOWER(?)"
            params.append(wood_type.strip())

        if material and material.lower() != "all":
            sql += " AND LOWER(material) LIKE LOWER(?)"
            params.append(f"%{material.strip()}%")

        if color and color.lower() != "all":
            sql += " AND (LOWER(color) LIKE LOWER(?) OR LOWER(finish) LIKE LOWER(?))"
            params.extend([f"%{color.strip()}%", f"%{color.strip()}%"])

        if brand and brand.lower() != "all":
            sql += " AND LOWER(brand) = LOWER(?)"
            params.append(brand.strip())

        if size and size.lower() != "all":
            sz = size.strip().lower()
            if sz == "compact":
                sql += " AND width_cm < 100"
            elif sz == "medium":
                sql += " AND width_cm BETWEEN 100 AND 179"
            elif sz == "large":
                sql += " AND width_cm >= 180"

        if availability == "in_stock" or in_stock_only:
            sql += " AND stock_qty > 0"
        elif availability == "limited_stock":
            sql += " AND stock_qty BETWEEN 1 AND 4"
        elif availability == "out_of_stock":
            sql += " AND stock_qty = 0"

        if section:
            sec = section.strip().lower()
            if sec == "trending":
                sql += " AND is_trending = 1"
            elif sec == "bestsellers":
                sql += " AND is_bestseller = 1"
            elif sec == "new_arrivals":
                sql += " AND is_new_arrival = 1"
            elif sec == "luxury":
                sql += " AND price >= 90000"
            elif sec == "budget":
                sql += " AND price <= 37500"
            elif sec == "solid_wood":
                sql += " AND wood_type IN ('Teak', 'Sheesham', 'Walnut', 'Oak', 'Mango', 'Acacia', 'Ash', 'Beechwood')"
            elif sec == "engineered_wood":
                sql += " AND LOWER(wood_type) = 'engineered wood'"
            elif sec in ("teak", "sheesham", "walnut", "oak", "mango", "acacia"):
                sql += " AND LOWER(wood_type) = ?"
                params.append(sec)
            elif sec == "modern":
                sql += " AND style IN ('Modern Furniture', 'Nordic Minimalist', 'Contemporary', 'Japandi', 'Architectural Modern', 'Mid-Century Modern', 'Industrial Loft', 'Scandinavian', 'Organic Modern', 'Sculptural Luxury')"
            elif sec == "traditional":
                sql += " AND style IN ('Traditional Furniture', 'Modern Classic')"

        if min_price is not None and min_price >= 0:
            sql += " AND price >= ?"
            params.append(min_price)

        if max_price is not None and max_price > 0:
            sql += " AND price <= ?"
            params.append(max_price)

        if featured_only:
            sql += " AND is_featured = 1"

        if trending_only:
            sql += " AND is_trending = 1"

        if bestseller_only:
            sql += " AND is_bestseller = 1"

        if new_arrival_only:
            sql += " AND is_new_arrival = 1"

        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += (
                " AND (name LIKE ? OR category LIKE ? OR brand LIKE ? OR wood_type LIKE ? "
                "OR material LIKE ? OR color LIKE ? OR finish LIKE ? OR style LIKE ? "
                "OR dimensions LIKE ? OR short_description LIKE ?)"
            )
            params.extend([like] * 10)

        order_clauses = {
            "featured": "is_featured DESC, is_bestseller DESC, id ASC",
            "trending": "is_trending DESC, is_bestseller DESC, id ASC",
            "price_asc": "price ASC, id ASC",
            "price_desc": "price DESC, id ASC",
            "popularity": "(SELECT COALESCE(SUM(oi.quantity), 0) FROM order_items oi WHERE oi.product_id = products.product_id) DESC, review_count DESC, is_bestseller DESC, id ASC",
            "rating": "review_count DESC, rating DESC, id ASC",
            "newest": "is_new_arrival DESC, id DESC",
        }
        sql += f" ORDER BY {order_clauses.get(sort, order_clauses['featured'])}"

        if limit is not None and limit > 0:
            sql += " LIMIT ? OFFSET ?"
            params.extend([int(limit), max(0, int(offset))])

        rows = db.execute(sql, params).fetchall()
        return [_serialize_product(row) for row in rows]

    @staticmethod
    def get_by_slug(slug: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute("SELECT * FROM products WHERE slug = ?", (slug,)).fetchone()
        return _serialize_product(row) if row else None

    @staticmethod
    def get_by_product_id(product_id: str) -> dict[str, Any] | None:
        if _is_dynamodb_backend():
            return get_dynamodb_provider().get_product_by_id(product_id)
        db = get_db()
        row = db.execute(
            "SELECT * FROM products WHERE product_id = ?", (product_id,)
        ).fetchone()
        return _serialize_product(row) if row else None

    @staticmethod
    def get_related(category: str, exclude_product_id: str, limit: int = 3) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            """
            SELECT * FROM products
            WHERE category = ? AND product_id != ?
            ORDER BY is_featured DESC, rating DESC
            LIMIT ?
            """,
            (category, exclude_product_id, limit),
        ).fetchall()
        if len(rows) < limit:
            extra = db.execute(
                """
                SELECT * FROM products
                WHERE product_id != ? AND category != ?
                ORDER BY is_featured DESC, rating DESC
                LIMIT ?
                """,
                (exclude_product_id, category, limit - len(rows)),
            ).fetchall()
            rows = list(rows) + list(extra)
        return [_serialize_product(r) for r in rows]

    @staticmethod
    def get_category_counts() -> dict[str, int]:
        db = get_db()
        rows = db.execute(
            "SELECT category, COUNT(*) AS cnt FROM products GROUP BY category"
        ).fetchall()
        return {row["category"]: row["cnt"] for row in rows}

    @staticmethod
    def get_styles() -> list[str]:
        db = get_db()
        rows = db.execute("SELECT DISTINCT style FROM products ORDER BY style ASC").fetchall()
        return [row["style"] for row in rows if row["style"]]

    @staticmethod
    def get_materials() -> list[str]:
        db = get_db()
        rows = db.execute("SELECT DISTINCT material FROM products ORDER BY material ASC").fetchall()
        return [row["material"] for row in rows if row["material"]]

    @staticmethod
    def get_colors() -> list[str]:
        db = get_db()
        rows = db.execute("SELECT DISTINCT color FROM products ORDER BY color ASC").fetchall()
        return [row["color"] for row in rows if row["color"]]

    @staticmethod
    def get_wood_types() -> list[str]:
        db = get_db()
        rows = db.execute("SELECT DISTINCT wood_type FROM products ORDER BY wood_type ASC").fetchall()
        return [row["wood_type"] for row in rows if row["wood_type"]]

    @staticmethod
    def suggest(query: str, limit: int = 7) -> dict[str, Any]:
        """Return live search suggestions across products, categories, materials, brands, and styles."""
        clean = (query or "").strip()
        if not clean:
            return {"products": [], "facets": []}

        like = f"%{clean}%"
        db = get_db()
        rows = db.execute(
            """
            SELECT * FROM products
            WHERE name LIKE ? OR category LIKE ? OR wood_type LIKE ?
               OR material LIKE ? OR brand LIKE ? OR style LIKE ? OR color LIKE ?
            ORDER BY is_trending DESC, is_bestseller DESC, id ASC
            LIMIT ?
            """,
            (like, like, like, like, like, like, like, int(limit)),
        ).fetchall()
        products = [_serialize_product(r) for r in rows]

        facets: list[dict[str, str]] = []
        seen_facets: set[tuple[str, str]] = set()
        for col, kind in [
            ("category", "Category"),
            ("wood_type", "Wood"),
            ("material", "Material"),
            ("brand", "Brand"),
            ("style", "Style"),
        ]:
            f_rows = db.execute(
                f"SELECT DISTINCT {col} AS val FROM products WHERE {col} LIKE ? ORDER BY {col} ASC LIMIT 3",
                (like,),
            ).fetchall()
            for fr in f_rows:
                val = str(fr["val"] or "").strip()
                if val and (kind, val) not in seen_facets:
                    seen_facets.add((kind, val))
                    facets.append({"kind": kind, "value": val})
        return {
            "products": [
                {
                    "product_id": p["product_id"],
                    "slug": p["slug"],
                    "name": p["name"],
                    "category": p["category"],
                    "material": p["material"],
                    "brand": p["brand"],
                    "price": p["price"],
                    "image_url": p["image_url"],
                }
                for p in products
            ],
            "facets": facets[:8],
        }

    @staticmethod
    def get_brands() -> list[str]:
        db = get_db()
        rows = db.execute("SELECT DISTINCT brand FROM products ORDER BY brand ASC").fetchall()
        return [row["brand"] for row in rows if row["brand"]]

    @staticmethod
    def create_product(data: dict[str, Any]) -> dict[str, Any]:
        db = get_db()
        product_id = f"ff-custom-{uuid.uuid4().hex[:8]}"
        base_slug = _slugify(data["name"])
        slug = base_slug
        if db.execute("SELECT 1 FROM products WHERE slug = ?", (slug,)).fetchone():
            slug = f"{base_slug}-{uuid.uuid4().hex[:4]}"

        cat = CategoryRepository.get_by_name(data["category"])
        category_id = cat["id"] if cat else None
        width_cm = int(data["width_cm"])
        depth_cm = int(data["depth_cm"])
        height_cm = int(data["height_cm"])
        dimensions = f"{width_cm} × {depth_cm} × {height_cm} cm"
        image_key = data.get("image_key") or (cat["image_key"] if cat else "images/products/oslo-cloud-boucle-sofa.svg")

        db.execute(
            """
            INSERT INTO products (
                product_id, slug, name, category_id, category, brand, price, original_price,
                dimensions, width_cm, depth_cm, height_cm, wood_type, material, color, finish,
                style, short_description, description, safety_info, image_key, gallery_keys,
                badge, is_featured, is_trending, is_bestseller, is_new_arrival, is_sample,
                stock_qty, rating, review_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 0, ?)
            """,
            (
                product_id,
                slug,
                data["name"].strip(),
                category_id,
                data["category"].strip(),
                (data.get("brand") or "FurnishFusion Atelier").strip(),
                float(data["price"]),
                float(data["original_price"]) if data.get("original_price") else None,
                dimensions,
                width_cm,
                depth_cm,
                height_cm,
                (data.get("wood_type") or "Oak").strip(),
                data["material"].strip(),
                data["color"].strip(),
                (data.get("finish") or data["color"]).strip(),
                (data.get("style") or "Modern Furniture").strip(),
                data["short_description"].strip(),
                data["description"].strip(),
                (data.get("safety_info") or "Standard indoor furniture care; verify room clearances prior to delivery.").strip(),
                image_key,
                image_key,
                (data.get("badge") or "").strip(),
                1 if data.get("is_featured") else 0,
                1 if data.get("is_trending") else 0,
                1 if data.get("is_bestseller") else 0,
                1 if data.get("is_new_arrival") else 0,
                1 if data.get("is_sample", False) else 0,
                max(0, int(data.get("stock_qty", 10))),
                _now_iso(),
            ),
        )
        db.commit()
        return ProductRepository.get_by_product_id(product_id)  # type: ignore

    @staticmethod
    def update_product(product_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        db = get_db()
        existing = ProductRepository.get_by_product_id(product_id)
        if not existing:
            return None

        cat = CategoryRepository.get_by_name(data["category"])
        width_cm = int(data["width_cm"])
        depth_cm = int(data["depth_cm"])
        height_cm = int(data["height_cm"])
        dimensions = f"{width_cm} × {depth_cm} × {height_cm} cm"

        db.execute(
            """
            UPDATE products SET
                name = ?, category_id = ?, category = ?, brand = ?, price = ?, original_price = ?,
                dimensions = ?, width_cm = ?, depth_cm = ?, height_cm = ?,
                wood_type = ?, material = ?, color = ?, finish = ?, style = ?,
                short_description = ?, description = ?, safety_info = ?,
                image_key = ?, badge = ?, is_featured = ?, is_trending = ?,
                is_bestseller = ?, is_new_arrival = ?, stock_qty = ?
            WHERE product_id = ?
            """,
            (
                data["name"].strip(),
                cat["id"] if cat else existing.get("category_id"),
                data["category"].strip(),
                (data.get("brand") or existing["brand"]).strip(),
                float(data["price"]),
                float(data["original_price"]) if data.get("original_price") else None,
                dimensions,
                width_cm,
                depth_cm,
                height_cm,
                (data.get("wood_type") or existing.get("wood_type") or "Oak").strip(),
                data["material"].strip(),
                data["color"].strip(),
                (data.get("finish") or data["color"]).strip(),
                (data.get("style") or existing["style"]).strip(),
                data["short_description"].strip(),
                data["description"].strip(),
                (data.get("safety_info") or existing["safety_info"]).strip(),
                (data.get("image_key") or existing["image_key"]).strip(),
                (data.get("badge") or "").strip(),
                1 if data.get("is_featured") else 0,
                1 if data.get("is_trending") else 0,
                1 if data.get("is_bestseller") else 0,
                1 if data.get("is_new_arrival") else 0,
                max(0, int(data.get("stock_qty", existing["stock_qty"]))),
                product_id,
            ),
        )
        db.commit()
        return ProductRepository.get_by_product_id(product_id)

    @staticmethod
    def quick_update_inventory(
        product_id: str,
        price: float,
        original_price: float | None,
        stock_qty: int,
    ) -> bool:
        db = get_db()
        cur = db.execute(
            "UPDATE products SET price = ?, original_price = ?, stock_qty = ? WHERE product_id = ?",
            (float(price), float(original_price) if original_price else None, max(0, int(stock_qty)), product_id),
        )
        db.commit()
        return cur.rowcount > 0

    @staticmethod
    def delete_product(product_id: str) -> bool:
        db = get_db()
        cur = db.execute("DELETE FROM products WHERE product_id = ?", (product_id,))
        db.commit()
        return cur.rowcount > 0


AVATAR_PALETTE = [
    "#A95C38", "#55685A", "#6D4F37", "#3D5A6C", "#7C4D58", "#5B6644",
]


def _reviewer_avatar_meta(name: str) -> tuple[str, str]:
    parts = [p for p in (name or "FF").strip().split() if p]
    if len(parts) >= 2:
        initials = (parts[0][0] + parts[-1][0]).upper()
    elif parts:
        initials = parts[0][:2].upper()
    else:
        initials = "FF"
    color = AVATAR_PALETTE[sum(ord(ch) for ch in initials) % len(AVATAR_PALETTE)]
    return initials, color


class ReviewRepository:
    """Product reviews & dynamic rating breakdowns backed by SQLite."""

    @staticmethod
    def has_verified_purchase(user_id: str | None, product_id: str) -> bool:
        if not user_id:
            return False
        db = get_db()
        row = db.execute(
            """
            SELECT 1
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.id
            WHERE o.user_id = ? AND oi.product_id = ? AND o.status != 'Cancelled'
            LIMIT 1
            """,
            (user_id, product_id),
        ).fetchone()
        return row is not None

    @staticmethod
    def list_for_product(
        product_id: str,
        sort: str = "recent",
        viewer_owner_key: str = "",
    ) -> list[dict[str, Any]]:
        db = get_db()
        order_map = {
            "recent": "created_at DESC, id DESC",
            "helpful": "helpful_count DESC, created_at DESC, id DESC",
            "highest": "rating DESC, helpful_count DESC, created_at DESC",
        }
        order_sql = order_map.get(sort, order_map["recent"])
        rows = db.execute(
            f"SELECT * FROM product_reviews WHERE product_id = ? ORDER BY {order_sql}",
            (product_id,),
        ).fetchall()

        votes_by_review: dict[int, str] = {}
        if viewer_owner_key and rows:
            review_ids = [int(r["id"]) for r in rows]
            placeholders = ",".join("?" for _ in review_ids)
            v_rows = db.execute(
                f"SELECT review_id, vote_type FROM review_votes WHERE owner_key = ? AND review_id IN ({placeholders})",
                [viewer_owner_key, *review_ids],
            ).fetchall()
            votes_by_review = {int(v["review_id"]): str(v["vote_type"]) for v in v_rows}

        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            initials, bg = _reviewer_avatar_meta(item.get("reviewer_name", ""))
            item["avatar_initials"] = initials
            item["avatar_bg"] = bg
            item["viewer_vote"] = votes_by_review.get(int(item["id"]), "")
            result.append(item)
        return result

    @staticmethod
    def get_rating_summary(product_id: str) -> dict[str, Any]:
        db = get_db()
        rows = db.execute(
            "SELECT rating, is_sample, is_verified_purchase FROM product_reviews WHERE product_id = ?",
            (product_id,),
        ).fetchall()
        total = len(rows)
        counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
        sample_count = 0
        genuine_count = 0
        verified_count = 0
        rating_sum = 0
        for r in rows:
            star = max(1, min(5, int(r["rating"])))
            counts[star] += 1
            rating_sum += star
            if int(r["is_sample"] or 0) == 1:
                sample_count += 1
            else:
                genuine_count += 1
            if int(r["is_verified_purchase"] or 0) == 1:
                verified_count += 1

        avg_rating = round(rating_sum / total, 1) if total > 0 else 0.0
        breakdown = [
            {
                "star": star,
                "count": counts[star],
                "percent": round((counts[star] / total) * 100) if total > 0 else 0,
            }
            for star in (5, 4, 3, 2, 1)
        ]
        return {
            "avg_rating": avg_rating,
            "total_count": total,
            "sample_count": sample_count,
            "genuine_count": genuine_count,
            "verified_count": verified_count,
            "breakdown": breakdown,
        }

    @staticmethod
    def add_review(
        product_id: str,
        user_id: str | None,
        reviewer_name: str,
        rating: int,
        comment: str,
        title: str = "",
    ) -> None:
        db = get_db()
        clean_rating = max(1, min(5, int(rating)))
        verified = 1 if ReviewRepository.has_verified_purchase(user_id, product_id) else 0
        clean_title = title.strip() or (
            "Verified customer feedback" if verified else "Customer review"
        )
        db.execute(
            """
            INSERT INTO product_reviews (
                product_id, user_id, reviewer_name, rating, title, comment,
                is_verified_purchase, is_sample, helpful_count, not_helpful_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?)
            """,
            (
                product_id,
                user_id,
                reviewer_name.strip(),
                clean_rating,
                clean_title,
                comment.strip(),
                verified,
                _now_iso(),
            ),
        )
        agg = db.execute(
            "SELECT AVG(rating) AS avg_r, COUNT(*) AS cnt FROM product_reviews WHERE product_id = ?",
            (product_id,),
        ).fetchone()
        avg_rating = round(float(agg["avg_r"] or 0.0), 1)
        cnt = int(agg["cnt"] or 0)
        db.execute(
            "UPDATE products SET rating = ?, review_count = ? WHERE product_id = ?",
            (avg_rating, cnt, product_id),
        )
        db.commit()

    @staticmethod
    def vote_review(
        review_id: int,
        owner_key: str,
        vote_type: str,
    ) -> dict[str, Any] | None:
        if vote_type not in ("helpful", "not_helpful"):
            return None
        db = get_db()
        rev = db.execute("SELECT * FROM product_reviews WHERE id = ?", (review_id,)).fetchone()
        if not rev:
            return None

        existing = db.execute(
            "SELECT id, vote_type FROM review_votes WHERE review_id = ? AND owner_key = ?",
            (review_id, owner_key),
        ).fetchone()

        helpful = int(rev["helpful_count"] or 0)
        not_helpful = int(rev["not_helpful_count"] or 0)
        active_vote = vote_type

        if existing:
            prev = existing["vote_type"]
            if prev == vote_type:
                db.execute("DELETE FROM review_votes WHERE id = ?", (existing["id"],))
                if vote_type == "helpful":
                    helpful = max(0, helpful - 1)
                else:
                    not_helpful = max(0, not_helpful - 1)
                active_vote = ""
            else:
                db.execute(
                    "UPDATE review_votes SET vote_type = ?, created_at = ? WHERE id = ?",
                    (vote_type, _now_iso(), existing["id"]),
                )
                if vote_type == "helpful":
                    helpful += 1
                    not_helpful = max(0, not_helpful - 1)
                else:
                    not_helpful += 1
                    helpful = max(0, helpful - 1)
        else:
            db.execute(
                "INSERT INTO review_votes (review_id, owner_key, vote_type, created_at) VALUES (?, ?, ?, ?)",
                (review_id, owner_key, vote_type, _now_iso()),
            )
            if vote_type == "helpful":
                helpful += 1
            else:
                not_helpful += 1

        db.execute(
            "UPDATE product_reviews SET helpful_count = ?, not_helpful_count = ? WHERE id = ?",
            (helpful, not_helpful, review_id),
        )
        db.commit()
        return {
            "review_id": review_id,
            "helpful_count": helpful,
            "not_helpful_count": not_helpful,
            "viewer_vote": active_vote,
        }


class UserRepository:
    """User account, profile, and role management."""

    @staticmethod
    def get_by_email(email: str) -> dict[str, Any] | None:
        if _is_dynamodb_backend():
            return get_dynamodb_provider().get_user_by_email(email)
        db = get_db()
        row = db.execute(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def get_by_identifier(identifier: str) -> dict[str, Any] | None:
        """Find a user by email address or exact username/full name."""
        clean = identifier.strip()
        if not clean:
            return None
        user = UserRepository.get_by_email(clean)
        if user:
            return user
        if _is_dynamodb_backend():
            return None
        db = get_db()
        matches = db.execute(
            "SELECT * FROM users WHERE LOWER(full_name) = LOWER(?)", (clean,)
        ).fetchall()
        if len(matches) == 1:
            return dict(matches[0])
        return None

    @staticmethod
    def get_by_user_id(user_id: str) -> dict[str, Any] | None:
        if _is_dynamodb_backend():
            return get_dynamodb_provider().get_user_by_id(user_id)
        db = get_db()
        row = db.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def create_user(
        full_name: str,
        email: str,
        password: str,
        role: str = "customer",
        phone: str = "",
    ) -> dict[str, Any]:
        if _is_dynamodb_backend():
            user = get_dynamodb_provider().create_user(
                full_name=full_name,
                email=email,
                password=password,
                role=role,
            )
            return user
        db = get_db()
        user_id = str(uuid.uuid4())
        clean_email = email.strip().lower()
        now = _now_iso()
        db.execute(
            """
            INSERT INTO users (
                user_id, full_name, email, password_hash, role, membership_tier, phone, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'free', ?, ?, ?)
            """,
            (
                user_id,
                full_name.strip(),
                clean_email,
                generate_password_hash(password),
                role if role in ("customer", "admin") else "customer",
                phone.strip(),
                now,
                now,
            ),
        )
        db.commit()
        return UserRepository.get_by_user_id(user_id)  # type: ignore

    @staticmethod
    def verify_credentials(identifier: str, password: str) -> dict[str, Any] | None:
        user = UserRepository.get_by_identifier(identifier)
        if not user:
            return None
        if check_password_hash(user["password_hash"], password):
            return user
        return None

    @staticmethod
    def update_profile(
        user_id: str,
        full_name: str,
        phone: str = "",
        address: str = "",
        city: str = "",
        postal_code: str = "",
        email: str | None = None,
    ) -> dict[str, Any] | None:
        db = get_db()
        if email is not None and email.strip():
            db.execute(
                """
                UPDATE users
                SET full_name = ?, email = ?, phone = ?, address = ?, city = ?, postal_code = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    full_name.strip(),
                    email.strip().lower(),
                    phone.strip(),
                    address.strip(),
                    city.strip(),
                    postal_code.strip(),
                    _now_iso(),
                    user_id,
                ),
            )
        else:
            db.execute(
                """
                UPDATE users
                SET full_name = ?, phone = ?, address = ?, city = ?, postal_code = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    full_name.strip(),
                    phone.strip(),
                    address.strip(),
                    city.strip(),
                    postal_code.strip(),
                    _now_iso(),
                    user_id,
                ),
            )
        db.commit()
        return UserRepository.get_by_user_id(user_id)

    @staticmethod
    def email_in_use_by_other(email: str, user_id: str) -> bool:
        db = get_db()
        row = db.execute(
            "SELECT 1 FROM users WHERE LOWER(email) = LOWER(?) AND user_id != ? LIMIT 1",
            (email.strip(), user_id),
        ).fetchone()
        return row is not None

    @staticmethod
    def update_password(user_id: str, new_password: str) -> None:
        db = get_db()
        db.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE user_id = ?",
            (generate_password_hash(new_password), _now_iso(), user_id),
        )
        db.commit()

    @staticmethod
    def update_membership(user_id: str, tier_id: str) -> dict[str, Any] | None:
        db = get_db()
        db.execute(
            "UPDATE users SET membership_tier = ?, updated_at = ? WHERE user_id = ?",
            (tier_id, _now_iso(), user_id),
        )
        db.commit()
        return UserRepository.get_by_user_id(user_id)

    @staticmethod
    def update_language(user_id: str, lang_code: str) -> dict[str, Any] | None:
        db = get_db()
        db.execute(
            "UPDATE users SET preferred_language = ?, updated_at = ? WHERE user_id = ?",
            (lang_code.strip().lower(), _now_iso(), user_id),
        )
        db.commit()
        return UserRepository.get_by_user_id(user_id)


class AddressRepository:
    """Customer saved delivery address book."""

    @staticmethod
    def list_for_user(user_id: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            "SELECT * FROM customer_addresses WHERE user_id = ? ORDER BY is_default DESC, id DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def get_for_user(address_id: str, user_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            "SELECT * FROM customer_addresses WHERE address_id = ? AND user_id = ?",
            (address_id, user_id),
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def create_address(
        user_id: str,
        label: str,
        recipient_name: str,
        phone: str,
        street_address: str,
        city: str,
        postal_code: str,
        is_default: bool = False,
    ) -> dict[str, Any]:
        db = get_db()
        now = _now_iso()
        existing_count = db.execute(
            "SELECT COUNT(*) FROM customer_addresses WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        make_default = bool(is_default or existing_count == 0)
        if make_default:
            db.execute("UPDATE customer_addresses SET is_default = 0 WHERE user_id = ?", (user_id,))
        addr_id = f"ADDR-{uuid.uuid4().hex[:8].upper()}"
        db.execute(
            """
            INSERT INTO customer_addresses (
                address_id, user_id, label, recipient_name, phone,
                street_address, city, postal_code, is_default, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                addr_id,
                user_id,
                (label or "Home").strip()[:40],
                recipient_name.strip(),
                phone.strip(),
                street_address.strip(),
                city.strip(),
                postal_code.strip(),
                1 if make_default else 0,
                now,
                now,
            ),
        )
        if make_default:
            db.execute(
                "UPDATE users SET address = ?, city = ?, postal_code = ?, updated_at = ? WHERE user_id = ?",
                (street_address.strip(), city.strip(), postal_code.strip(), now, user_id),
            )
        db.commit()
        return AddressRepository.get_for_user(addr_id, user_id)  # type: ignore

    @staticmethod
    def set_default(address_id: str, user_id: str) -> bool:
        addr = AddressRepository.get_for_user(address_id, user_id)
        if not addr:
            return False
        db = get_db()
        now = _now_iso()
        db.execute("UPDATE customer_addresses SET is_default = 0 WHERE user_id = ?", (user_id,))
        db.execute(
            "UPDATE customer_addresses SET is_default = 1, updated_at = ? WHERE address_id = ? AND user_id = ?",
            (now, address_id, user_id),
        )
        db.execute(
            "UPDATE users SET address = ?, city = ?, postal_code = ?, updated_at = ? WHERE user_id = ?",
            (addr["street_address"], addr["city"], addr["postal_code"], now, user_id),
        )
        db.commit()
        return True

    @staticmethod
    def delete_for_user(address_id: str, user_id: str) -> bool:
        addr = AddressRepository.get_for_user(address_id, user_id)
        if not addr:
            return False
        db = get_db()
        db.execute(
            "DELETE FROM customer_addresses WHERE address_id = ? AND user_id = ?",
            (address_id, user_id),
        )
        if addr["is_default"]:
            next_row = db.execute(
                "SELECT * FROM customer_addresses WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            now = _now_iso()
            if next_row:
                db.execute(
                    "UPDATE customer_addresses SET is_default = 1, updated_at = ? WHERE address_id = ?",
                    (now, next_row["address_id"]),
                )
                db.execute(
                    "UPDATE users SET address = ?, city = ?, postal_code = ?, updated_at = ? WHERE user_id = ?",
                    (next_row["street_address"], next_row["city"], next_row["postal_code"], now, user_id),
                )
        db.commit()
        return True


class SearchHistoryRepository:
    """Recent search queries stored per owner/user."""

    @staticmethod
    def record(owner_key: str, query: str, user_id: str | None = None) -> None:
        clean = (query or "").strip()
        if len(clean) < 2:
            return
        db = get_db()
        db.execute(
            "DELETE FROM search_history WHERE owner_key = ? AND LOWER(query) = LOWER(?)",
            (owner_key, clean),
        )
        db.execute(
            "INSERT INTO search_history (owner_key, user_id, query, created_at) VALUES (?, ?, ?, ?)",
            (owner_key, user_id, clean[:80], _now_iso()),
        )
        # Keep only the 10 most recent entries per owner
        db.execute(
            """
            DELETE FROM search_history
            WHERE owner_key = ? AND id NOT IN (
                SELECT id FROM search_history WHERE owner_key = ? ORDER BY id DESC LIMIT 10
            )
            """,
            (owner_key, owner_key),
        )
        db.commit()

    @staticmethod
    def list_recent(owner_key: str, limit: int = 8) -> list[str]:
        db = get_db()
        rows = db.execute(
            "SELECT query FROM search_history WHERE owner_key = ? ORDER BY id DESC LIMIT ?",
            (owner_key, int(limit)),
        ).fetchall()
        return [str(r["query"]) for r in rows]

    @staticmethod
    def remove_term(owner_key: str, query: str) -> None:
        db = get_db()
        db.execute(
            "DELETE FROM search_history WHERE owner_key = ? AND LOWER(query) = LOWER(?)",
            (owner_key, (query or "").strip()),
        )
        db.commit()

    @staticmethod
    def clear(owner_key: str) -> None:
        db = get_db()
        db.execute("DELETE FROM search_history WHERE owner_key = ?", (owner_key,))
        db.commit()


class MembershipRepository:
    """Subscription lifecycle for Free & Premium plans."""

    @staticmethod
    def get_active_for_user(user_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            """
            SELECT * FROM memberships
            WHERE user_id = ? AND status = 'active'
            ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return None
        sub = dict(row)
        try:
            expiry = datetime.fromisoformat(sub["expiry_date"])
            if expiry < datetime.now(timezone.utc):
                db.execute(
                    "UPDATE memberships SET status = 'expired' WHERE id = ?",
                    (sub["id"],),
                )
                db.execute(
                    "UPDATE users SET membership_tier = 'free' WHERE user_id = ?",
                    (user_id,),
                )
                db.commit()
                return None
        except ValueError:
            pass
        return sub

    @staticmethod
    def list_history(user_id: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            "SELECT * FROM memberships WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def subscribe(
        user_id: str,
        plan_id: str,
        billing_cycle: str = "monthly",
        app_config: dict | None = None,
    ) -> dict[str, Any]:
        plans = Config.get_membership_plans(app_config)
        plan = plans.get(plan_id, plans["free"])
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        cycle = "annual" if billing_cycle == "annual" else "monthly"
        days = 365 if cycle == "annual" else 30
        expiry = (now_dt + timedelta(days=days)).isoformat()
        price_paid = plan["price_annual"] if cycle == "annual" else plan["price_monthly"]

        db = get_db()
        db.execute(
            "UPDATE memberships SET status = 'superseded' WHERE user_id = ? AND status = 'active'",
            (user_id,),
        )
        sub_id = f"SUB-{uuid.uuid4().hex[:8].upper()}"
        db.execute(
            """
            INSERT INTO memberships (
                subscription_id, user_id, plan_id, billing_cycle, status,
                price_paid, start_date, expiry_date, created_at
            ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
            """,
            (sub_id, user_id, plan["id"], cycle, price_paid, now, expiry, now),
        )
        db.execute(
            "UPDATE users SET membership_tier = ?, updated_at = ? WHERE user_id = ?",
            (plan["id"], now, user_id),
        )
        db.commit()
        row = db.execute(
            "SELECT * FROM memberships WHERE subscription_id = ?", (sub_id,)
        ).fetchone()
        return dict(row)  # type: ignore

    @staticmethod
    def cancel_active(user_id: str) -> bool:
        db = get_db()
        now = _now_iso()
        cur = db.execute(
            """
            UPDATE memberships
            SET status = 'cancelled', cancelled_at = ?
            WHERE user_id = ? AND status = 'active'
            """,
            (now, user_id),
        )
        db.execute(
            "UPDATE users SET membership_tier = 'free', updated_at = ? WHERE user_id = ?",
            (now, user_id),
        )
        db.commit()
        return cur.rowcount > 0


class CartRepository:
    """Shopping cart operations scoped by owner_key with stock checks."""

    @staticmethod
    def _ensure_cart(owner_key: str) -> int:
        db = get_db()
        row = db.execute(
            "SELECT id FROM carts WHERE owner_key = ?", (owner_key,)
        ).fetchone()
        if row:
            return int(row["id"])
        now = _now_iso()
        cur = db.execute(
            "INSERT INTO carts (owner_key, created_at, updated_at) VALUES (?, ?, ?)",
            (owner_key, now, now),
        )
        return int(cur.lastrowid)

    @staticmethod
    def get_cart_items(owner_key: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            """
            SELECT c.id AS cart_item_id, c.quantity, c.selected_finish, p.*
            FROM cart_items c
            JOIN products p ON p.product_id = c.product_id
            WHERE c.owner_key = ?
            ORDER BY c.id DESC
            """,
            (owner_key,),
        ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            prod = _serialize_product(row)
            prod["cart_item_id"] = row["cart_item_id"]
            prod["quantity"] = row["quantity"]
            prod["selected_finish"] = row["selected_finish"]
            prod["line_total"] = round(prod["price"] * row["quantity"], 2)
            items.append(prod)
        return items

    @staticmethod
    def add_item(
        owner_key: str,
        product_id: str,
        quantity: int = 1,
        selected_finish: str | None = None,
    ) -> tuple[bool, str]:
        product = ProductRepository.get_by_product_id(product_id)
        if not product:
            return False, "Furniture piece not found."
        if product["stock_qty"] <= 0:
            return False, f"{product['name']} is currently out of stock."

        finish = (selected_finish or product["finish"]).strip()
        qty = max(1, min(20, int(quantity)))
        max_allowed = min(20, int(product["stock_qty"]))
        if _is_dynamodb_backend():
            get_dynamodb_provider().add_cart_item(
                owner_key=owner_key,
                product_id=product_id,
                quantity=min(max_allowed, qty),
                finish=finish,
            )
            return True, f"Added {product['name']} to your cart."

        db = get_db()
        cart_id = CartRepository._ensure_cart(owner_key)
        existing = db.execute(
            """
            SELECT id, quantity FROM cart_items
            WHERE owner_key = ? AND product_id = ? AND selected_finish = ?
            """,
            (owner_key, product_id, finish),
        ).fetchone()
        if existing:
            new_qty = min(max_allowed, existing["quantity"] + qty)
            db.execute(
                "UPDATE cart_items SET cart_id = ?, quantity = ?, updated_at = ? WHERE id = ?",
                (cart_id, new_qty, _now_iso(), existing["id"]),
            )
        else:
            db.execute(
                """
                INSERT INTO cart_items (cart_id, owner_key, product_id, quantity, selected_finish, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cart_id, owner_key, product_id, min(max_allowed, qty), finish, _now_iso()),
            )
        db.execute("UPDATE carts SET updated_at = ? WHERE id = ?", (_now_iso(), cart_id))
        db.commit()
        return True, f"Added {product['name']} to your cart."

    @staticmethod
    def update_quantity(owner_key: str, cart_item_id: int, quantity: int) -> None:
        db = get_db()
        if quantity <= 0:
            db.execute(
                "DELETE FROM cart_items WHERE id = ? AND owner_key = ?",
                (cart_item_id, owner_key),
            )
        else:
            row = db.execute(
                """
                SELECT p.stock_qty
                FROM cart_items c
                JOIN products p ON p.product_id = c.product_id
                WHERE c.id = ? AND c.owner_key = ?
                """,
                (cart_item_id, owner_key),
            ).fetchone()
            max_qty = min(20, int(row["stock_qty"])) if row else 20
            db.execute(
                "UPDATE cart_items SET quantity = ?, updated_at = ? WHERE id = ? AND owner_key = ?",
                (max(1, min(max_qty, quantity)), _now_iso(), cart_item_id, owner_key),
            )
        db.commit()

    @staticmethod
    def remove_item(owner_key: str, cart_item_id: int) -> None:
        db = get_db()
        db.execute(
            "DELETE FROM cart_items WHERE id = ? AND owner_key = ?",
            (cart_item_id, owner_key),
        )
        db.commit()

    @staticmethod
    def clear_cart(owner_key: str) -> None:
        db = get_db()
        db.execute("DELETE FROM cart_items WHERE owner_key = ?", (owner_key,))
        db.commit()

    @staticmethod
    def get_cart_count(owner_key: str) -> int:
        db = get_db()
        row = db.execute(
            "SELECT COALESCE(SUM(quantity), 0) AS total_qty FROM cart_items WHERE owner_key = ?",
            (owner_key,),
        ).fetchone()
        return int(row["total_qty"]) if row else 0

    @staticmethod
    def calculate_totals(
        items: list[dict[str, Any]],
        membership_tier: str = "free",
        delivery_option: str = "standard",
    ) -> dict[str, Any]:
        plans = Config.get_membership_plans(current_app.config if current_app else None)
        tier_key = "premium" if membership_tier in ("premium", "studio_plus", "trade_atelier") else "free"
        tier = plans[tier_key]
        subtotal = round(sum(item["line_total"] for item in items), 2)
        discount_amount = round(subtotal * tier["discount_rate"], 2)
        taxable = max(0.0, subtotal - discount_amount)
        tax_rate = 0.12 if subtotal > 0 else 0.0
        tax_amount = round(taxable * tax_rate, 2)

        if subtotal == 0:
            shipping_fee = 0.0
        elif delivery_option == "priority":
            shipping_fee = 1499.0 if tier_key == "premium" else 3999.0
        else:
            shipping_fee = float(tier["standard_shipping_fee"])

        total = round(taxable + tax_amount + shipping_fee, 2)
        return {
            "subtotal": subtotal,
            "discount_rate": tier["discount_rate"],
            "discount_amount": discount_amount,
            "tax_rate": tax_rate,
            "tax_amount": tax_amount,
            "shipping_fee": shipping_fee,
            "total": total,
            "tier_name": tier["name"],
            "tier_id": tier_key,
        }

    @staticmethod
    def merge_guest_into_user(guest_owner_key: str, user_owner_key: str) -> None:
        if guest_owner_key == user_owner_key:
            return
        db = get_db()
        guest_cart = db.execute(
            "SELECT product_id, quantity, selected_finish FROM cart_items WHERE owner_key = ?",
            (guest_owner_key,),
        ).fetchall()
        for row in guest_cart:
            CartRepository.add_item(
                user_owner_key,
                row["product_id"],
                row["quantity"],
                row["selected_finish"],
            )
        db.execute("DELETE FROM cart_items WHERE owner_key = ?", (guest_owner_key,))

        guest_wish = db.execute(
            "SELECT product_id FROM wishlist_items WHERE owner_key = ?",
            (guest_owner_key,),
        ).fetchall()
        for row in guest_wish:
            WishlistRepository.add(user_owner_key, row["product_id"])
        db.execute("DELETE FROM wishlist_items WHERE owner_key = ?", (guest_owner_key,))
        db.execute("DELETE FROM carts WHERE owner_key = ?", (guest_owner_key,))

        target_user_id = (
            user_owner_key[len("user:"):] if user_owner_key.startswith("user:") else None
        )
        for tbl in ("saved_designs", "ai_preview_history", "uploaded_files"):
            db.execute(
                f"UPDATE {tbl} SET owner_key = ?, user_id = COALESCE(user_id, ?) WHERE owner_key = ?",
                (user_owner_key, target_user_id, guest_owner_key),
            )
        db.commit()


class WishlistRepository:
    """Wishlist persistence scoped by owner_key."""

    @staticmethod
    def list_items(owner_key: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            """
            SELECT p.*
            FROM wishlist_items w
            JOIN products p ON p.product_id = w.product_id
            WHERE w.owner_key = ?
            ORDER BY w.id DESC
            """,
            (owner_key,),
        ).fetchall()
        return [_serialize_product(row) for row in rows]

    @staticmethod
    def get_product_ids(owner_key: str) -> set[str]:
        db = get_db()
        rows = db.execute(
            "SELECT product_id FROM wishlist_items WHERE owner_key = ?",
            (owner_key,),
        ).fetchall()
        return {row["product_id"] for row in rows}

    @staticmethod
    def add(owner_key: str, product_id: str) -> None:
        db = get_db()
        db.execute(
            """
            INSERT OR IGNORE INTO wishlist_items (owner_key, product_id, created_at)
            VALUES (?, ?, ?)
            """,
            (owner_key, product_id, _now_iso()),
        )
        db.commit()

    @staticmethod
    def toggle(owner_key: str, product_id: str) -> bool:
        db = get_db()
        existing = db.execute(
            "SELECT id FROM wishlist_items WHERE owner_key = ? AND product_id = ?",
            (owner_key, product_id),
        ).fetchone()
        if existing:
            db.execute("DELETE FROM wishlist_items WHERE id = ?", (existing["id"],))
            db.commit()
            return False
        WishlistRepository.add(owner_key, product_id)
        return True

    @staticmethod
    def count(owner_key: str) -> int:
        db = get_db()
        row = db.execute(
            "SELECT COUNT(*) AS cnt FROM wishlist_items WHERE owner_key = ?",
            (owner_key,),
        ).fetchone()
        return int(row["cnt"]) if row else 0


class OrderRepository:
    """Order creation, snapshot preservation, cancellation, refunds, and status timeline."""

    TIMELINE_STATUSES = ("Pending", "Confirmed", "Processing", "Shipped", "Delivered")
    VALID_STATUSES = ("Pending", "Confirmed", "Processing", "Shipped", "Delivered", "Cancelled")
    ELIGIBLE_CANCEL_STATUSES = ("Pending", "Confirmed", "Processing")
    CANCEL_WINDOW_HOURS = 48
    CANCEL_REASONS = (
        "Ordered by mistake",
        "Found a better alternative",
        "Delivery timeline is longer than needed",
        "Need to change delivery address or wood finish",
        "Price or budget changed",
        "Other",
    )
    RETURN_REASONS = (
        "Arrived with minor transit damage",
        "Dimensions did not fit my room",
        "Wood tone / finish differed from expectations",
        "Ordered wrong furniture size or variant",
        "Other",
    )

    @staticmethod
    def is_cod(payment_method: str) -> bool:
        pm = (payment_method or "").lower()
        return "cod" in pm or "cash on delivery" in pm

    @staticmethod
    def build_payment_status(payment_method: str) -> str:
        clean = (payment_method or "").strip()
        if OrderRepository.is_cod(clean):
            return "COD Pending Collection (Demo)"
        if not clean or clean.lower().startswith("mock "):
            return "Demo Paid (Simulated)"
        return f"Paid via {clean} (Demo)"

    @staticmethod
    def create_order(
        owner_key: str,
        user_id: str | None,
        customer_name: str,
        customer_email: str,
        shipping_address: str,
        city: str,
        postal_code: str,
        delivery_option: str,
        payment_method: str,
        items: list[dict[str, Any]],
        totals: dict[str, Any],
        idempotency_key: str = "",
        clear_cart: bool = True,
    ) -> tuple[dict[str, Any] | None, str | None]:
        clean_payment = payment_method.strip() or "Credit Card"
        payment_status = OrderRepository.build_payment_status(clean_payment)
        now = _now_iso()

        if _is_dynamodb_backend():
            provider = get_dynamodb_provider()
            for item in items:
                prod = provider.get_product_by_id(item["product_id"])
                if not prod or int(prod.get("stock_qty", 0)) < int(item["quantity"]):
                    avail = int(prod.get("stock_qty", 0)) if prod else 0
                    return None, f"Insufficient stock for {item['name']} (only {avail} available)."
            order_number = f"FF-{uuid.uuid4().hex[:8].upper()}"
            order_payload = {
                "order_number": order_number,
                "owner_key": owner_key,
                "user_id": user_id,
                "customer_name": customer_name.strip(),
                "customer_email": customer_email.strip(),
                "shipping_address": shipping_address.strip(),
                "city": city.strip(),
                "postal_code": postal_code.strip(),
                "delivery_option": delivery_option,
                "payment_method": clean_payment,
                "payment_status": payment_status,
                "subtotal": totals["subtotal"],
                "discount_amount": totals["discount_amount"],
                "tax_amount": totals.get("tax_amount", 0.0),
                "shipping_fee": totals["shipping_fee"],
                "total": totals["total"],
                "status": "Confirmed",
                "idempotency_key": idempotency_key,
                "items": items,
                "created_at": now,
                "updated_at": now,
            }
            return provider.create_order(order_payload), None

        db = get_db()
        if idempotency_key:
            dup = db.execute(
                "SELECT order_number FROM orders WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if dup:
                return OrderRepository.get_by_order_number(dup["order_number"]), None

        # Validate stock availability and capture immutable product snapshot metadata
        prod_snapshots: dict[str, tuple[str, str]] = {}
        for item in items:
            prod = db.execute(
                "SELECT stock_qty, name, slug, image_key FROM products WHERE product_id = ?",
                (item["product_id"],),
            ).fetchone()
            if not prod or int(prod["stock_qty"]) < int(item["quantity"]):
                avail = int(prod["stock_qty"]) if prod else 0
                return None, f"Insufficient stock for {item['name']} (only {avail} available)."
            prod_snapshots[item["product_id"]] = (
                str(prod["slug"] or ""),
                str(prod["image_key"] or ""),
            )

        order_number = f"FF-{uuid.uuid4().hex[:8].upper()}"
        cursor = db.execute(
            """
            INSERT INTO orders (
                order_number, owner_key, user_id, customer_name, customer_email,
                shipping_address, city, postal_code, delivery_option, payment_method,
                payment_status, subtotal, discount_amount, tax_amount, shipping_fee,
                total, status, idempotency_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?, ?, ?)
            """,
            (
                order_number,
                owner_key,
                user_id,
                customer_name.strip(),
                customer_email.strip(),
                shipping_address.strip(),
                city.strip(),
                postal_code.strip(),
                delivery_option,
                clean_payment,
                payment_status,
                totals["subtotal"],
                totals["discount_amount"],
                totals.get("tax_amount", 0.0),
                totals["shipping_fee"],
                totals["total"],
                idempotency_key,
                now,
                now,
            ),
        )
        order_id = cursor.lastrowid
        for item in items:
            snap_slug, snap_img = prod_snapshots.get(item["product_id"], ("", ""))
            db.execute(
                """
                INSERT INTO order_items (
                    order_id, product_id, product_name, selected_finish,
                    product_slug, product_image, unit_price, quantity, line_total
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    item["product_id"],
                    item["name"],
                    item["selected_finish"],
                    item.get("slug") or snap_slug,
                    item.get("image_key") or snap_img,
                    item["price"],
                    item["quantity"],
                    item["line_total"],
                ),
            )
            db.execute(
                "UPDATE products SET stock_qty = MAX(0, stock_qty - ?) WHERE product_id = ?",
                (int(item["quantity"]), item["product_id"]),
            )

        db.execute(
            """
            INSERT INTO order_status_history (order_id, order_number, status, note, changed_by, created_at)
            VALUES (?, ?, 'Confirmed', ?, ?, ?)
            """,
            (
                order_id,
                order_number,
                f"Order placed via {clean_payment} ({payment_status}).",
                customer_email.strip() or "Customer",
                now,
            ),
        )
        if clear_cart:
            CartRepository.clear_cart(owner_key)
        db.commit()
        return OrderRepository.get_by_order_number(order_number), None

    @staticmethod
    def get_by_order_number(order_number: str) -> dict[str, Any] | None:
        db = get_db()
        order_row = db.execute(
            "SELECT * FROM orders WHERE order_number = ?", (order_number,)
        ).fetchone()
        if not order_row:
            return None
        return OrderRepository._attach_items(db, [order_row])[0]

    @staticmethod
    def list_for_user(user_id: str, status_filter: str = "") -> list[dict[str, Any]]:
        db = get_db()
        if status_filter and status_filter in OrderRepository.VALID_STATUSES:
            rows = db.execute(
                "SELECT * FROM orders WHERE user_id = ? AND status = ? ORDER BY id DESC",
                (user_id, status_filter),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return OrderRepository._attach_items(db, rows)

    @staticmethod
    def list_all(limit: int = 100, status_filter: str = "") -> list[dict[str, Any]]:
        db = get_db()
        if status_filter and status_filter in OrderRepository.VALID_STATUSES:
            rows = db.execute(
                "SELECT * FROM orders WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status_filter, limit),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return OrderRepository._attach_items(db, rows)

    @staticmethod
    def update_status(
        order_number: str,
        status: str,
        changed_by: str = "Admin",
        note: str = "",
    ) -> bool:
        if status not in OrderRepository.VALID_STATUSES:
            return False
        db = get_db()
        order_row = db.execute(
            "SELECT id, status, payment_method, total, user_id FROM orders WHERE order_number = ?",
            (order_number,),
        ).fetchone()
        if not order_row:
            return False
        now = _now_iso()
        if status == "Cancelled" and order_row["status"] != "Cancelled":
            is_cod = OrderRepository.is_cod(order_row["payment_method"])
            refund_status = (
                "No Refund Required (COD Not Collected)"
                if is_cod
                else "Refund Initiated (Demo — 5–7 business days)"
            )
            refund_amount = 0.0 if is_cod else float(order_row["total"] or 0.0)
            pay_status = "Cancelled (COD Not Collected)" if is_cod else "Refund Initiated (Demo)"
            reason_note = note.strip() or "Cancelled by administrator."
            db.execute(
                """
                UPDATE orders
                SET status = 'Cancelled', payment_status = ?, cancel_reason = ?,
                    cancelled_at = ?, refund_status = ?, refund_amount = ?, updated_at = ?
                WHERE order_number = ?
                """,
                (pay_status, reason_note, now, refund_status, refund_amount, now, order_number),
            )
            OrderRepository._restore_stock_for_order(db, order_row["id"])
        else:
            db.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE order_number = ?",
                (status, now, order_number),
            )
        clean_note = note.strip() or f"Order status updated to {status}."
        db.execute(
            """
            INSERT INTO order_status_history (order_id, order_number, status, note, changed_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (order_row["id"], order_number, status, clean_note, changed_by or "Admin", now),
        )
        db.commit()
        return True

    @staticmethod
    def _restore_stock_for_order(db, order_id: int) -> None:
        items = db.execute(
            "SELECT product_id, quantity FROM order_items WHERE order_id = ?", (order_id,)
        ).fetchall()
        for it in items:
            db.execute(
                "UPDATE products SET stock_qty = stock_qty + ? WHERE product_id = ?",
                (int(it["quantity"] or 0), it["product_id"]),
            )

    @staticmethod
    def evaluate_cancellation_eligibility(order: dict[str, Any]) -> tuple[bool, str, str]:
        """Return (eligible, reason_if_blocked, deadline_iso)."""
        created_raw = str(order.get("created_at") or "")
        deadline_iso = ""
        within_window = True
        try:
            created_dt = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=timezone.utc)
            deadline_dt = created_dt + timedelta(hours=OrderRepository.CANCEL_WINDOW_HOURS)
            deadline_iso = deadline_dt.isoformat()
            within_window = datetime.now(timezone.utc) <= deadline_dt
        except ValueError:
            within_window = True

        status = str(order.get("status") or "")
        if status == "Cancelled":
            return False, "This order has already been cancelled.", deadline_iso
        if status not in OrderRepository.ELIGIBLE_CANCEL_STATUSES:
            return (
                False,
                f"Orders in '{status}' status are no longer eligible for self-service cancellation.",
                deadline_iso,
            )
        if not within_window:
            return (
                False,
                f"The {OrderRepository.CANCEL_WINDOW_HOURS}-hour cancellation deadline has passed.",
                deadline_iso,
            )
        return True, "", deadline_iso

    @staticmethod
    def cancel_order(
        order_number: str,
        user_id: str,
        reason: str,
        notes: str = "",
        changed_by: str = "",
    ) -> tuple[dict[str, Any] | None, str | None]:
        order = OrderRepository.get_by_order_number(order_number)
        if not order:
            return None, "Order not found."
        if order.get("user_id") != user_id:
            return None, "Forbidden"

        eligible, block_msg, _ = OrderRepository.evaluate_cancellation_eligibility(order)
        if not eligible:
            return None, block_msg

        clean_reason = (reason or "").strip()
        if not clean_reason:
            return None, "Please select a cancellation reason."

        now = _now_iso()
        is_cod = OrderRepository.is_cod(order.get("payment_method", ""))
        refund_status = (
            "No Refund Required (COD Not Collected)"
            if is_cod
            else "Refund Initiated (Demo — 5–7 business days)"
        )
        refund_amount = 0.0 if is_cod else float(order.get("total") or 0.0)
        new_payment_status = (
            "Cancelled (COD Not Collected)" if is_cod else "Refund Initiated (Demo)"
        )

        db = get_db()
        db.execute(
            """
            UPDATE orders
            SET status = 'Cancelled',
                payment_status = ?,
                cancel_reason = ?,
                cancelled_at = ?,
                refund_status = ?,
                refund_amount = ?,
                updated_at = ?
            WHERE order_number = ?
            """,
            (
                new_payment_status,
                clean_reason,
                now,
                refund_status,
                refund_amount,
                now,
                order_number,
            ),
        )
        db.execute(
            """
            INSERT INTO order_cancellations (
                order_id, order_number, user_id, reason, notes, refund_status, refund_amount, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_number) DO UPDATE SET
                reason = excluded.reason,
                notes = excluded.notes,
                refund_status = excluded.refund_status,
                refund_amount = excluded.refund_amount,
                created_at = excluded.created_at
            """,
            (
                order["id"],
                order_number,
                user_id,
                clean_reason,
                (notes or "").strip()[:300],
                refund_status,
                refund_amount,
                now,
            ),
        )
        OrderRepository._restore_stock_for_order(db, order["id"])
        hist_note = f"Cancelled by customer — Reason: {clean_reason}. {refund_status}."
        if notes.strip():
            hist_note += f" Note: {notes.strip()[:120]}"
        db.execute(
            """
            INSERT INTO order_status_history (order_id, order_number, status, note, changed_by, created_at)
            VALUES (?, ?, 'Cancelled', ?, ?, ?)
            """,
            (order["id"], order_number, hist_note, changed_by or order.get("customer_email") or "Customer", now),
        )
        db.commit()
        return OrderRepository.get_by_order_number(order_number), None

    @staticmethod
    def _attach_items(db, rows) -> list[dict[str, Any]]:
        media = get_media_storage()
        orders: list[dict[str, Any]] = []
        for row in rows:
            o = dict(row)
            raw_items = db.execute(
                "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
                (row["id"],),
            ).fetchall()
            items: list[dict[str, Any]] = []
            for raw in raw_items:
                item = dict(raw)
                img_key = item.get("product_image") or ""
                if not img_key:
                    prod_row = db.execute(
                        "SELECT slug, image_key FROM products WHERE product_id = ?",
                        (item["product_id"],),
                    ).fetchone()
                    if prod_row:
                        img_key = prod_row["image_key"] or ""
                        if not item.get("product_slug"):
                            item["product_slug"] = prod_row["slug"] or ""
                item["image_url"] = (
                    media.get_image_url(img_key)
                    if img_key
                    else media.get_image_url("images/hero-living.jpg")
                )
                items.append(item)
            o["items"] = items
            o["item_count"] = sum(int(i.get("quantity") or 0) for i in items)
            o["payment_status"] = o.get("payment_status") or OrderRepository.build_payment_status(o.get("payment_method", ""))
            o["is_cod"] = OrderRepository.is_cod(o.get("payment_method", ""))
            o["is_prepaid"] = not o["is_cod"]
            o["updated_at"] = o.get("updated_at") or o.get("created_at") or ""
            o["refund_status"] = o.get("refund_status") or "None"
            o["refund_amount"] = float(o.get("refund_amount") or 0.0)
            eligible, block_msg, deadline_iso = OrderRepository.evaluate_cancellation_eligibility(o)
            o["can_cancel"] = eligible
            o["cancel_block_reason"] = block_msg
            o["cancel_deadline_at"] = deadline_iso
            history_rows = db.execute(
                "SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id ASC",
                (row["id"],),
            ).fetchall()
            o["status_history"] = [dict(h) for h in history_rows]
            ret_rows = db.execute(
                "SELECT * FROM return_requests WHERE order_id = ? ORDER BY id DESC",
                (row["id"],),
            ).fetchall()
            o["return_requests"] = [dict(r) for r in ret_rows]
            o["can_request_return"] = o.get("status") == "Delivered" and len(ret_rows) == 0
            o["timeline_steps"] = list(OrderRepository.TIMELINE_STATUSES)
            orders.append(o)
        return orders


class ReturnRepository:
    """Customer returns and refunds requests for Delivered orders."""

    @staticmethod
    def list_for_user(user_id: str) -> list[dict[str, Any]]:
        db = get_db()
        rows = db.execute(
            """
            SELECT r.*, o.payment_method, o.total AS order_total
            FROM return_requests r
            JOIN orders o ON o.id = r.order_id
            WHERE r.user_id = ?
            ORDER BY r.id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def create_request(
        order_number: str,
        user_id: str,
        reason: str,
        details: str = "",
    ) -> tuple[dict[str, Any] | None, str | None]:
        order = OrderRepository.get_by_order_number(order_number)
        if not order:
            return None, "Order not found."
        if order.get("user_id") != user_id:
            return None, "Forbidden"
        if order.get("status") != "Delivered":
            return None, "Returns can only be requested for Delivered orders."

        clean_reason = (reason or "").strip()
        if not clean_reason:
            return None, "Please select a return reason."

        db = get_db()
        existing = db.execute(
            "SELECT 1 FROM return_requests WHERE order_id = ?", (order["id"],)
        ).fetchone()
        if existing:
            return None, "A return request already exists for this order."

        now = _now_iso()
        return_id = f"RET-{uuid.uuid4().hex[:8].upper()}"
        refund_amt = float(order.get("total") or 0.0)
        db.execute(
            """
            INSERT INTO return_requests (
                return_id, order_id, order_number, user_id, reason, details,
                status, refund_amount, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'Return Requested', ?, ?, ?)
            """,
            (
                return_id,
                order["id"],
                order_number,
                user_id,
                clean_reason,
                (details or "").strip()[:350],
                refund_amt,
                now,
                now,
            ),
        )
        db.commit()
        row = db.execute(
            "SELECT * FROM return_requests WHERE return_id = ?", (return_id,)
        ).fetchone()
        return dict(row) if row else None, None


class UploadRepository:
    """Private user upload tracking and ownership checks."""

    @staticmethod
    def create_record(
        file_id: str,
        owner_key: str,
        user_id: str | None,
        purpose: str,
        original_filename: str,
        stored_filename: str,
        content_type: str,
        size_bytes: int,
        width_px: int | None = None,
        height_px: int | None = None,
        storage_backend: str = "local",
        s3_key: str = "",
    ) -> dict[str, Any]:
        db = get_db()
        db.execute(
            """
            INSERT INTO uploaded_files (
                file_id, owner_key, user_id, purpose, original_filename, stored_filename,
                content_type, size_bytes, width_px, height_px, storage_backend, s3_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                owner_key,
                user_id,
                purpose,
                original_filename,
                stored_filename,
                content_type,
                size_bytes,
                width_px,
                height_px,
                storage_backend,
                s3_key,
                _now_iso(),
            ),
        )
        db.commit()
        return UploadRepository.get_by_file_id(file_id)  # type: ignore

    @staticmethod
    def get_by_file_id(file_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            "SELECT * FROM uploaded_files WHERE file_id = ?", (file_id,)
        ).fetchone()
        return dict(row) if row else None


class SavedDesignRepository:
    """Saved AI Home Stylist and Complete My Room design collections."""

    @staticmethod
    def save_design(
        owner_key: str,
        user_id: str | None,
        design_type: str,
        title: str,
        room_type: str,
        style: str,
        budget: float,
        total_cost: float,
        payload: dict[str, Any],
        preview_file_id: str = "",
    ) -> dict[str, Any]:
        db = get_db()
        design_id = f"DES-{uuid.uuid4().hex[:8].upper()}"
        db.execute(
            """
            INSERT INTO saved_designs (
                design_id, owner_key, user_id, design_type, title, room_type,
                style, budget, total_cost, payload_json, preview_file_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                design_id,
                owner_key,
                user_id,
                design_type,
                title.strip(),
                room_type,
                style,
                float(budget or 0),
                float(total_cost or 0),
                json.dumps(payload),
                preview_file_id,
                _now_iso(),
            ),
        )
        db.commit()
        return SavedDesignRepository.get_by_design_id(design_id)  # type: ignore

    @staticmethod
    def get_by_design_id(design_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            "SELECT * FROM saved_designs WHERE design_id = ?", (design_id,)
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["payload"] = json.loads(d["payload_json"])
        except Exception:
            d["payload"] = {}
        return d

    @staticmethod
    def list_for_owner(owner_key: str, user_id: str | None = None) -> list[dict[str, Any]]:
        db = get_db()
        if user_id:
            rows = db.execute(
                "SELECT * FROM saved_designs WHERE owner_key = ? OR user_id = ? ORDER BY id DESC",
                (owner_key, user_id),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM saved_designs WHERE owner_key = ? ORDER BY id DESC",
                (owner_key,),
            ).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            try:
                d["payload"] = json.loads(d["payload_json"])
            except Exception:
                d["payload"] = {}
            results.append(d)
        return results

    @staticmethod
    def count_for_owner(owner_key: str, user_id: str | None = None) -> int:
        db = get_db()
        if user_id:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM saved_designs WHERE owner_key = ? OR user_id = ?",
                (owner_key, user_id),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM saved_designs WHERE owner_key = ?",
                (owner_key,),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    @staticmethod
    def delete_for_owner(design_id: str, owner_key: str, user_id: str | None = None) -> bool:
        db = get_db()
        if user_id:
            cur = db.execute(
                "DELETE FROM saved_designs WHERE design_id = ? AND (owner_key = ? OR user_id = ?)",
                (design_id, owner_key, user_id),
            )
        else:
            cur = db.execute(
                "DELETE FROM saved_designs WHERE design_id = ? AND owner_key = ?",
                (design_id, owner_key),
            )
        db.commit()
        return cur.rowcount > 0


class AIPreviewRepository:
    """Saved AI Room Preview history with ownership controls."""

    @staticmethod
    def create_preview(
        owner_key: str,
        user_id: str | None,
        product_id: str,
        room_file_id: str,
        preview_filename: str,
        placement: str,
        notes: str = "",
        is_ai_generated: bool = False,
    ) -> dict[str, Any]:
        db = get_db()
        preview_id = f"PRV-{uuid.uuid4().hex[:8].upper()}"
        db.execute(
            """
            INSERT INTO ai_preview_history (
                preview_id, owner_key, user_id, product_id, room_file_id,
                preview_filename, placement, notes, is_ai_generated, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                preview_id,
                owner_key,
                user_id,
                product_id,
                room_file_id,
                preview_filename,
                placement,
                notes,
                1 if is_ai_generated else 0,
                _now_iso(),
            ),
        )
        db.commit()
        return AIPreviewRepository.get_by_preview_id(preview_id)  # type: ignore

    @staticmethod
    def get_by_preview_id(preview_id: str) -> dict[str, Any] | None:
        db = get_db()
        row = db.execute(
            """
            SELECT a.*, p.name AS product_name, p.slug AS product_slug,
                   p.dimensions AS product_dimensions, p.price AS product_price
            FROM ai_preview_history a
            LEFT JOIN products p ON p.product_id = a.product_id
            WHERE a.preview_id = ?
            """,
            (preview_id,),
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def list_for_owner(owner_key: str, user_id: str | None = None) -> list[dict[str, Any]]:
        db = get_db()
        if user_id:
            rows = db.execute(
                """
                SELECT a.*, p.name AS product_name, p.slug AS product_slug,
                       p.dimensions AS product_dimensions, p.price AS product_price
                FROM ai_preview_history a
                LEFT JOIN products p ON p.product_id = a.product_id
                WHERE a.owner_key = ? OR a.user_id = ?
                ORDER BY a.id DESC
                """,
                (owner_key, user_id),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT a.*, p.name AS product_name, p.slug AS product_slug,
                       p.dimensions AS product_dimensions, p.price AS product_price
                FROM ai_preview_history a
                LEFT JOIN products p ON p.product_id = a.product_id
                WHERE a.owner_key = ?
                ORDER BY a.id DESC
                """,
                (owner_key,),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def count_for_owner(owner_key: str, user_id: str | None = None) -> int:
        db = get_db()
        if user_id:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM ai_preview_history WHERE owner_key = ? OR user_id = ?",
                (owner_key, user_id),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM ai_preview_history WHERE owner_key = ?",
                (owner_key,),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    @staticmethod
    def delete_for_owner(preview_id: str, owner_key: str, user_id: str | None = None) -> bool:
        db = get_db()
        if user_id:
            cur = db.execute(
                "DELETE FROM ai_preview_history WHERE preview_id = ? AND (owner_key = ? OR user_id = ?)",
                (preview_id, owner_key, user_id),
            )
        else:
            cur = db.execute(
                "DELETE FROM ai_preview_history WHERE preview_id = ? AND owner_key = ?",
                (preview_id, owner_key),
            )
        db.commit()
        return cur.rowcount > 0
