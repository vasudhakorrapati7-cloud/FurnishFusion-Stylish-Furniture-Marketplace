"""SQLite database schema, non-destructive migrations, and 145-product catalog seeding."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

from app.catalog_seed import build_seed_products
from app.review_seed import build_sample_reviews


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with Row mapping."""
    if "db" not in g:
        db_path = Path(current_app.config["SQLITE_DB_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(e=None) -> None:
    """Close the request-scoped SQLite connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer',
    membership_tier TEXT NOT NULL DEFAULT 'free',
    preferred_language TEXT NOT NULL DEFAULT 'en',
    phone TEXT DEFAULT '',
    address TEXT DEFAULT '',
    city TEXT DEFAULT '',
    postal_code TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT UNIQUE NOT NULL,
    description TEXT NOT NULL,
    image_key TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT UNIQUE NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category_id INTEGER,
    category TEXT NOT NULL,
    brand TEXT NOT NULL DEFAULT 'FurnishFusion Demo Studio',
    price REAL NOT NULL,
    original_price REAL,
    dimensions TEXT NOT NULL,
    width_cm INTEGER NOT NULL,
    depth_cm INTEGER NOT NULL,
    height_cm INTEGER NOT NULL,
    wood_type TEXT NOT NULL DEFAULT 'Oak',
    material TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT 'Natural',
    finish TEXT NOT NULL,
    style TEXT NOT NULL,
    short_description TEXT NOT NULL,
    description TEXT NOT NULL,
    safety_info TEXT NOT NULL DEFAULT 'Standard indoor furniture care; verify floor & doorway clearances prior to delivery.',
    image_key TEXT NOT NULL,
    gallery_keys TEXT DEFAULT '',
    badge TEXT DEFAULT '',
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_trending INTEGER NOT NULL DEFAULT 0,
    is_bestseller INTEGER NOT NULL DEFAULT 0,
    is_new_arrival INTEGER NOT NULL DEFAULT 0,
    is_sample INTEGER NOT NULL DEFAULT 1,
    stock_qty INTEGER NOT NULL DEFAULT 10,
    rating REAL NOT NULL DEFAULT 0.0,
    review_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT '',
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS product_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL,
    user_id TEXT,
    reviewer_name TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    title TEXT DEFAULT '',
    comment TEXT NOT NULL,
    is_verified_purchase INTEGER NOT NULL DEFAULT 0,
    is_sample INTEGER NOT NULL DEFAULT 0,
    helpful_count INTEGER NOT NULL DEFAULT 0,
    not_helpful_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER NOT NULL,
    owner_key TEXT NOT NULL,
    vote_type TEXT NOT NULL CHECK(vote_type IN ('helpful', 'not_helpful')),
    created_at TEXT NOT NULL,
    UNIQUE(review_id, owner_key),
    FOREIGN KEY (review_id) REFERENCES product_reviews(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS carts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_key TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cart_id INTEGER,
    owner_key TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    selected_finish TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_key, product_id, selected_finish),
    FOREIGN KEY (cart_id) REFERENCES carts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS wishlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_key TEXT NOT NULL,
    product_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(owner_key, product_id)
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT UNIQUE NOT NULL,
    owner_key TEXT NOT NULL,
    user_id TEXT,
    customer_name TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    shipping_address TEXT NOT NULL,
    city TEXT NOT NULL,
    postal_code TEXT NOT NULL,
    delivery_option TEXT NOT NULL,
    payment_method TEXT NOT NULL DEFAULT 'Mock Card Demo',
    payment_status TEXT NOT NULL DEFAULT 'Demo Paid (Simulated)',
    subtotal REAL NOT NULL,
    discount_amount REAL NOT NULL,
    tax_amount REAL NOT NULL DEFAULT 0.0,
    shipping_fee REAL NOT NULL,
    total REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'Confirmed',
    idempotency_key TEXT DEFAULT '',
    cancel_reason TEXT DEFAULT '',
    cancelled_at TEXT DEFAULT '',
    refund_status TEXT DEFAULT 'None',
    refund_amount REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    updated_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    selected_finish TEXT NOT NULL,
    product_slug TEXT DEFAULT '',
    product_image TEXT DEFAULT '',
    unit_price REAL NOT NULL,
    quantity INTEGER NOT NULL,
    line_total REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS order_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    order_number TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT DEFAULT '',
    changed_by TEXT DEFAULT 'System',
    created_at TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id TEXT UNIQUE NOT NULL,
    user_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    billing_cycle TEXT NOT NULL DEFAULT 'monthly',
    status TEXT NOT NULL DEFAULT 'active',
    price_paid REAL NOT NULL DEFAULT 0.0,
    start_date TEXT NOT NULL,
    expiry_date TEXT NOT NULL,
    cancelled_at TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uploaded_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT UNIQUE NOT NULL,
    owner_key TEXT NOT NULL,
    user_id TEXT,
    purpose TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    width_px INTEGER,
    height_px INTEGER,
    storage_backend TEXT NOT NULL DEFAULT 'local',
    s3_key TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_designs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    design_id TEXT UNIQUE NOT NULL,
    owner_key TEXT NOT NULL,
    user_id TEXT,
    design_type TEXT NOT NULL,
    title TEXT NOT NULL,
    room_type TEXT DEFAULT '',
    style TEXT DEFAULT '',
    budget REAL DEFAULT 0.0,
    total_cost REAL DEFAULT 0.0,
    payload_json TEXT NOT NULL,
    preview_file_id TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_preview_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    preview_id TEXT UNIQUE NOT NULL,
    owner_key TEXT NOT NULL,
    user_id TEXT,
    product_id TEXT NOT NULL,
    room_file_id TEXT NOT NULL,
    preview_filename TEXT NOT NULL,
    placement TEXT NOT NULL,
    notes TEXT DEFAULT '',
    is_ai_generated INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS newsletter_subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    address_id TEXT UNIQUE NOT NULL,
    user_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT 'Home',
    recipient_name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    street_address TEXT NOT NULL,
    city TEXT NOT NULL,
    postal_code TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_key TEXT NOT NULL,
    user_id TEXT,
    query TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_cancellations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    order_number TEXT UNIQUE NOT NULL,
    user_id TEXT,
    reason TEXT NOT NULL,
    notes TEXT DEFAULT '',
    refund_status TEXT NOT NULL,
    refund_amount REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS return_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    return_id TEXT UNIQUE NOT NULL,
    order_id INTEGER NOT NULL,
    order_number TEXT NOT NULL,
    user_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    details TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Return Requested',
    refund_amount REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
CREATE INDEX IF NOT EXISTS idx_products_price ON products(price);
CREATE INDEX IF NOT EXISTS idx_products_color ON products(color);
CREATE INDEX IF NOT EXISTS idx_products_brand ON products(brand);
CREATE INDEX IF NOT EXISTS idx_reviews_product ON product_reviews(product_id);
CREATE INDEX IF NOT EXISTS idx_cart_owner ON cart_items(owner_key);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_order_history_order ON order_status_history(order_number);
CREATE INDEX IF NOT EXISTS idx_addresses_user ON customer_addresses(user_id);
CREATE INDEX IF NOT EXISTS idx_search_owner ON search_history(owner_key);
CREATE INDEX IF NOT EXISTS idx_returns_user ON return_requests(user_id);
CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_saved_designs_owner ON saved_designs(owner_key);
CREATE INDEX IF NOT EXISTS idx_ai_previews_owner ON ai_preview_history(owner_key);
CREATE INDEX IF NOT EXISTS idx_uploads_owner ON uploaded_files(owner_key);
"""


SEED_CATEGORIES = [
    ("sofas", "Sofas", "Modular sectionals, Chesterfields, daybeds, and bouclé lounges.", "images/catalog/oslo-cloud-boucle-sofa.jpg", 1),
    ("beds", "Beds", "Solid walnut platforms, teak canopy beds, Sheesham suites, and storage beds.", "images/catalog/kyoto-walnut-platform-bed.jpg", 2),
    ("wardrobes", "Wardrobes", "Fluted oak armoires, Burmese teak closets, and mirrored wardrobes.", "images/catalog/arbor-fluted-oak-wardrobe.jpg", 3),
    ("dining-tables", "Dining Tables", "Handcrafted oak, teak, walnut, and travertine gathering tables.", "images/catalog/sienna-solid-oak-dining-table.jpg", 4),
    ("chairs", "Chairs", "Sculpted lounge chairs, wishbone dining seats, and study swivel chairs.", "images/catalog/nora-sculpted-boucle-lounge-chair.jpg", 5),
    ("coffee-tables", "Coffee Tables", "Monolithic stone plinths, nesting tables, drums, and trunk tables.", "images/catalog/monolith-travertine-coffee-table.jpg", 6),
    ("study-tables", "Study Tables", "Executive writing desks, architect trestles, and corner worktables.", "images/catalog/atelier-walnut-executive-study-desk.jpg", 7),
    ("cabinets", "Cabinets", "Sideboards, fluted bar cabinets, glass vitrines, and media consoles.", "images/catalog/nordic-oak-3door-sideboard-cabinet.jpg", 8),
    ("bookshelves", "Bookshelves", "Modular oak bookcases, walnut ladder units, and teak library cabinets.", "images/catalog/bergen-modular-oak-bookshelf.jpg", 9),
    ("shelves", "Shelves", "Floating oak ledges, brass wall shelves, cubes, and corner tiers.", "images/catalog/solis-floating-oak-wall-shelf-pair.jpg", 10),
]


def _get_table_columns(db: sqlite3.Connection, table: str) -> set[str]:
    rows = db.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


def _apply_migrations(db: sqlite3.Connection) -> None:
    """Non-destructive schema upgrades preserving existing local SQLite data."""
    now = datetime.now(timezone.utc).isoformat()
    applied = {
        row["version"]
        for row in db.execute("SELECT version FROM schema_migrations").fetchall()
    }

    if 1 not in applied:
        user_cols = _get_table_columns(db, "users")
        for col, ddl in [
            ("role", "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'"),
            ("phone", "ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''"),
            ("address", "ALTER TABLE users ADD COLUMN address TEXT DEFAULT ''"),
            ("city", "ALTER TABLE users ADD COLUMN city TEXT DEFAULT ''"),
            ("postal_code", "ALTER TABLE users ADD COLUMN postal_code TEXT DEFAULT ''"),
            ("updated_at", "ALTER TABLE users ADD COLUMN updated_at TEXT DEFAULT ''"),
        ]:
            if col not in user_cols:
                db.execute(ddl)

        db.execute("UPDATE users SET membership_tier = 'free' WHERE membership_tier = 'standard'")
        db.execute(
            "UPDATE users SET membership_tier = 'premium' WHERE membership_tier IN ('studio_plus', 'trade_atelier')"
        )

        prod_cols = _get_table_columns(db, "products")
        for col, ddl in [
            ("category_id", "ALTER TABLE products ADD COLUMN category_id INTEGER"),
            ("brand", "ALTER TABLE products ADD COLUMN brand TEXT NOT NULL DEFAULT 'FurnishFusion Demo Studio'"),
            ("color", "ALTER TABLE products ADD COLUMN color TEXT NOT NULL DEFAULT 'Natural'"),
            ("safety_info", "ALTER TABLE products ADD COLUMN safety_info TEXT NOT NULL DEFAULT 'Standard indoor furniture care; verify floor & doorway clearances prior to delivery.'"),
            ("gallery_keys", "ALTER TABLE products ADD COLUMN gallery_keys TEXT DEFAULT ''"),
            ("is_trending", "ALTER TABLE products ADD COLUMN is_trending INTEGER NOT NULL DEFAULT 0"),
            ("is_sample", "ALTER TABLE products ADD COLUMN is_sample INTEGER NOT NULL DEFAULT 1"),
            ("created_at", "ALTER TABLE products ADD COLUMN created_at TEXT DEFAULT ''"),
        ]:
            if col not in prod_cols:
                db.execute(ddl)

        cart_cols = _get_table_columns(db, "cart_items")
        if "cart_id" not in cart_cols:
            db.execute("ALTER TABLE cart_items ADD COLUMN cart_id INTEGER")

        order_cols = _get_table_columns(db, "orders")
        if "payment_method" not in order_cols:
            db.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'Mock Card Demo'")

        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (1, ?, ?)",
            ("Initial v1 upgrade", now),
        )

    if 2 not in applied:
        prod_cols = _get_table_columns(db, "products")
        for col, ddl in [
            ("wood_type", "ALTER TABLE products ADD COLUMN wood_type TEXT NOT NULL DEFAULT 'Oak'"),
            ("is_bestseller", "ALTER TABLE products ADD COLUMN is_bestseller INTEGER NOT NULL DEFAULT 0"),
            ("is_new_arrival", "ALTER TABLE products ADD COLUMN is_new_arrival INTEGER NOT NULL DEFAULT 0"),
        ]:
            if col not in prod_cols:
                db.execute(ddl)

        # Clear unverified placeholder ratings on sample products that have zero actual reviews
        db.execute(
            """
            UPDATE products
            SET rating = 0.0, review_count = 0
            WHERE is_sample = 1
              AND product_id NOT IN (SELECT DISTINCT product_id FROM product_reviews)
            """
        )

        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (2, ?, ?)",
            ("Add wood_type, bestseller/new_arrival flags, product_reviews table, and 145-product catalog", now),
        )

    if 3 not in applied:
        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (3, ?, ?)",
            ("Expand catalog to 155 diverse items including Engineered Wood and Kids/Accent furniture", now),
        )

    if 4 not in applied:
        # Convert legacy USD demo prices to Indian Rupees (₹) for existing rows
        db.execute(
            """
            UPDATE products
            SET price = ROUND(price * 50),
                original_price = CASE WHEN original_price IS NOT NULL THEN ROUND(original_price * 50) ELSE NULL END
            WHERE price < 5000
            """
        )
        db.execute(
            """
            UPDATE orders
            SET subtotal = ROUND(subtotal * 50),
                discount_amount = ROUND(discount_amount * 50),
                shipping_fee = ROUND(shipping_fee * 50),
                total = ROUND(total * 50)
            WHERE total < 5000 AND total > 0
            """
        )
        db.execute(
            """
            UPDATE order_items
            SET unit_price = ROUND(unit_price * 50),
                line_total = ROUND(line_total * 50)
            WHERE unit_price < 5000 AND unit_price > 0
            """
        )
        db.execute(
            "UPDATE memberships SET price_paid = 999.0 WHERE price_paid = 19.0"
        )
        db.execute(
            "UPDATE memberships SET price_paid = 8999.0 WHERE price_paid = 180.0"
        )
        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (4, ?, ?)",
            ("Upgrade catalog imagery to unique real JPG photos and convert demo pricing to INR", now),
        )

    if 6 not in applied:
        rev_cols = _get_table_columns(db, "product_reviews")
        for col, ddl in [
            ("title", "ALTER TABLE product_reviews ADD COLUMN title TEXT DEFAULT ''"),
            ("is_verified_purchase", "ALTER TABLE product_reviews ADD COLUMN is_verified_purchase INTEGER NOT NULL DEFAULT 0"),
            ("is_sample", "ALTER TABLE product_reviews ADD COLUMN is_sample INTEGER NOT NULL DEFAULT 0"),
            ("helpful_count", "ALTER TABLE product_reviews ADD COLUMN helpful_count INTEGER NOT NULL DEFAULT 0"),
            ("not_helpful_count", "ALTER TABLE product_reviews ADD COLUMN not_helpful_count INTEGER NOT NULL DEFAULT 0"),
        ]:
            if col not in rev_cols:
                db.execute(ddl)

        ord_cols = _get_table_columns(db, "orders")
        for col, ddl in [
            ("tax_amount", "ALTER TABLE orders ADD COLUMN tax_amount REAL NOT NULL DEFAULT 0.0"),
            ("idempotency_key", "ALTER TABLE orders ADD COLUMN idempotency_key TEXT DEFAULT ''"),
        ]:
            if col not in ord_cols:
                db.execute(ddl)

        db.execute("CREATE INDEX IF NOT EXISTS idx_review_votes_review ON review_votes(review_id)")
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_idempotency ON orders(idempotency_key) WHERE idempotency_key != ''"
        )
        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (6, ?, ?)",
            ("Add review breakdown/voting columns, sample review labels, order GST tax, and idempotency key", now),
        )

    if 7 not in applied:
        ord_cols = _get_table_columns(db, "orders")
        for col, ddl in [
            ("payment_status", "ALTER TABLE orders ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'Demo Paid (Simulated)'"),
            ("updated_at", "ALTER TABLE orders ADD COLUMN updated_at TEXT DEFAULT ''"),
        ]:
            if col not in ord_cols:
                db.execute(ddl)

        oi_cols = _get_table_columns(db, "order_items")
        for col, ddl in [
            ("product_slug", "ALTER TABLE order_items ADD COLUMN product_slug TEXT DEFAULT ''"),
            ("product_image", "ALTER TABLE order_items ADD COLUMN product_image TEXT DEFAULT ''"),
        ]:
            if col not in oi_cols:
                db.execute(ddl)

        # Backfill item snapshot slug/image on pre-existing order items cleanly
        db.execute(
            """
            UPDATE order_items
            SET product_slug = COALESCE(
                    NULLIF(product_slug, ''),
                    (SELECT p.slug FROM products p WHERE p.product_id = order_items.product_id),
                    ''
                ),
                product_image = COALESCE(
                    NULLIF(product_image, ''),
                    (SELECT p.image_key FROM products p WHERE p.product_id = order_items.product_id),
                    ''
                )
            """
        )

        # Normalize legacy 'Dispatched' status to canonical 'Shipped'
        db.execute("UPDATE orders SET status = 'Shipped' WHERE status = 'Dispatched'")
        db.execute("UPDATE orders SET updated_at = created_at WHERE updated_at = '' OR updated_at IS NULL")

        # Backfill initial status timeline entries for existing orders
        existing_orders = db.execute(
            """
            SELECT id, order_number, status, payment_method, created_at
            FROM orders
            WHERE NOT EXISTS (
                SELECT 1 FROM order_status_history h WHERE h.order_id = orders.id
            )
            """
        ).fetchall()
        for o in existing_orders:
            db.execute(
                """
                INSERT INTO order_status_history (order_id, order_number, status, note, changed_by, created_at)
                VALUES (?, ?, ?, ?, 'System', ?)
                """,
                (
                    o["id"],
                    o["order_number"],
                    o["status"],
                    f"Order recorded ({o['payment_method']}).",
                    o["created_at"],
                ),
            )

        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (7, ?, ?)",
            ("Add order item snapshots, demo payment status, updated_at, and timestamped order status history", now),
        )

    if 8 not in applied:
        ord_cols = _get_table_columns(db, "orders")
        for col, ddl in [
            ("cancel_reason", "ALTER TABLE orders ADD COLUMN cancel_reason TEXT DEFAULT ''"),
            ("cancelled_at", "ALTER TABLE orders ADD COLUMN cancelled_at TEXT DEFAULT ''"),
            ("refund_status", "ALTER TABLE orders ADD COLUMN refund_status TEXT DEFAULT 'None'"),
            ("refund_amount", "ALTER TABLE orders ADD COLUMN refund_amount REAL NOT NULL DEFAULT 0.0"),
        ]:
            if col not in ord_cols:
                db.execute(ddl)

        # Backfill saved default delivery addresses from existing user profiles
        users_with_addr = db.execute(
            """
            SELECT user_id, full_name, phone, address, city, postal_code
            FROM users
            WHERE address != '' AND city != ''
              AND NOT EXISTS (
                  SELECT 1 FROM customer_addresses ca WHERE ca.user_id = users.user_id
              )
            """
        ).fetchall()
        for u in users_with_addr:
            db.execute(
                """
                INSERT INTO customer_addresses (
                    address_id, user_id, label, recipient_name, phone,
                    street_address, city, postal_code, is_default, created_at, updated_at
                ) VALUES (?, ?, 'Home', ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    f"ADDR-{uuid.uuid4().hex[:8].upper()}",
                    u["user_id"],
                    u["full_name"],
                    u["phone"] or "",
                    u["address"],
                    u["city"],
                    u["postal_code"] or "",
                    now,
                    now,
                ),
            )

        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (8, ?, ?)",
            ("Add saved delivery addresses, search history, order cancellations, refund tracking, and return requests", now),
        )

    if 9 not in applied:
        user_cols = _get_table_columns(db, "users")
        if "preferred_language" not in user_cols:
            db.execute(
                "ALTER TABLE users ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'en'"
            )
        db.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (9, ?, ?)",
            ("Add preferred_language column on users for multilingual persistence", now),
        )


def init_db() -> None:
    """Create tables, run non-destructive migrations, and seed initial data."""
    db = get_db()
    db.executescript(SCHEMA_SQL)
    _apply_migrations(db)
    db.execute("CREATE INDEX IF NOT EXISTS idx_products_wood ON products(wood_type)")

    # Seed / sync categories
    for slug, name, desc, img_key, sort_order in SEED_CATEGORIES:
        db.execute(
            """
            INSERT INTO categories (slug, name, description, image_key, sort_order)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET image_key = excluded.image_key, description = excluded.description
            """,
            (slug, name, desc, img_key, sort_order),
        )

    cat_map = {
        row["name"]: row["id"]
        for row in db.execute("SELECT id, name FROM categories").fetchall()
    }

    now = datetime.now(timezone.utc).isoformat()
    seed_products = build_seed_products()
    for p in seed_products:
        existing = db.execute(
            "SELECT id, stock_qty FROM products WHERE product_id = ?",
            (p["product_id"],),
        ).fetchone()
        cat_id = cat_map.get(p["category"])
        if existing is None:
            db.execute(
                """
                INSERT INTO products (
                    product_id, slug, name, category_id, category, brand, price, original_price,
                    dimensions, width_cm, depth_cm, height_cm, wood_type, material, color, finish,
                    style, short_description, description, safety_info, image_key, gallery_keys,
                    badge, is_featured, is_trending, is_bestseller, is_new_arrival, is_sample,
                    stock_qty, rating, review_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    p["product_id"],
                    p["slug"],
                    p["name"],
                    cat_id,
                    p["category"],
                    p["brand"],
                    p["price"],
                    p["original_price"],
                    p["dimensions"],
                    p["width_cm"],
                    p["depth_cm"],
                    p["height_cm"],
                    p["wood_type"],
                    p["material"],
                    p["color"],
                    p["finish"],
                    p["style"],
                    p["short_description"],
                    p["description"],
                    p["safety_info"],
                    p["image_key"],
                    p["image_key"],
                    p["badge"],
                    p["is_featured"],
                    p["is_trending"],
                    p["is_bestseller"],
                    p["is_new_arrival"],
                    p["stock_qty"],
                    p["rating"],
                    p["review_count"],
                    now,
                ),
            )
        else:
            # Update metadata & unique image_key on seeded items while preserving live stock_qty changes
            db.execute(
                """
                UPDATE products
                SET category_id = COALESCE(category_id, ?),
                    brand = ?,
                    wood_type = ?,
                    color = ?,
                    image_key = ?,
                    gallery_keys = ?,
                    is_bestseller = ?,
                    is_new_arrival = ?,
                    safety_info = ?
                WHERE product_id = ?
                """,
                (
                    cat_id,
                    p["brand"],
                    p["wood_type"],
                    p["color"],
                    p["image_key"],
                    p["image_key"],
                    p["is_bestseller"],
                    p["is_new_arrival"],
                    p["safety_info"],
                    p["product_id"],
                ),
            )

    # Seed distinct Sample Demo Reviews per product once and sync dynamic product ratings
    has_sample_reviews = db.execute(
        "SELECT 1 FROM product_reviews WHERE is_sample = 1 LIMIT 1"
    ).fetchone()
    if not has_sample_reviews:
        for r in build_sample_reviews():
            db.execute(
                """
                INSERT INTO product_reviews (
                    product_id, user_id, reviewer_name, rating, title, comment,
                    is_verified_purchase, is_sample, helpful_count, not_helpful_count, created_at
                ) VALUES (?, NULL, ?, ?, ?, ?, 0, 1, ?, ?, ?)
                """,
                (
                    r["product_id"],
                    r["reviewer_name"],
                    r["rating"],
                    r["title"],
                    r["comment"],
                    r["helpful_count"],
                    r["not_helpful_count"],
                    r["created_at"],
                ),
            )
        db.execute(
            """
            UPDATE products
            SET rating = COALESCE(
                    (SELECT ROUND(AVG(rating), 1) FROM product_reviews WHERE product_reviews.product_id = products.product_id),
                    0.0
                ),
                review_count = (
                    SELECT COUNT(*) FROM product_reviews WHERE product_reviews.product_id = products.product_id
                )
            """
        )

    # Seed demo customer account
    demo_email = "demo@furnishfusion.com"
    if db.execute("SELECT id FROM users WHERE email = ?", (demo_email,)).fetchone() is None:
        demo_uid = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO users (user_id, full_name, email, password_hash, role, membership_tier, address, city, postal_code, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'customer', 'premium', ?, ?, ?, ?, ?)
            """,
            (
                demo_uid,
                "Clara Vance",
                demo_email,
                generate_password_hash("Furnish2026!"),
                "420 Mercer Street, Apt 4B",
                "New York",
                "10013",
                now,
                now,
            ),
        )
        expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        db.execute(
            """
            INSERT INTO memberships (subscription_id, user_id, plan_id, billing_cycle, status, price_paid, start_date, expiry_date, created_at)
            VALUES (?, ?, 'premium', 'monthly', 'active', 999.0, ?, ?, ?)
            """,
            (f"SUB-{uuid.uuid4().hex[:8].upper()}", demo_uid, now, expiry, now),
        )

    # Seed demo admin account
    admin_email = "admin@furnishfusion.com"
    if db.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone() is None:
        admin_uid = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO users (user_id, full_name, email, password_hash, role, membership_tier, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'admin', 'premium', ?, ?)
            """,
            (
                admin_uid,
                "Atelier Admin",
                admin_email,
                generate_password_hash("AdminFusion2026!"),
                now,
                now,
            ),
        )

    db.commit()
