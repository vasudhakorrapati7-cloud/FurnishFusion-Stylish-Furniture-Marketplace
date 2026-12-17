"""FurnishFusion Flask application factory."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from flask import Flask, render_template

from app.admin import admin_bp
from app.ai import ai_bp
from app.ai.ai_client import get_ai_status
from app.auth import auth_bp
from app.aws.cloudwatch_service import configure_logging
from app.aws.s3_service import get_media_storage
from app.cart import cart_bp
from app.config import Config, format_inr
from app.db import close_db, init_db
from app.i18n import (
    SUPPORTED_LANGUAGES,
    get_language_meta,
    translate,
    translate_category,
    translate_product_description,
    translate_product_name,
    translate_stock_status,
    translate_style,
    translate_text,
    translate_wood,
)
from app.main_routes import main_bp
from app.orders import orders_bp
from app.products import products_bp
from app.repositories import CartRepository, WishlistRepository
from app.security import (
    apply_security_headers,
    csrf_protect_before_request,
    get_csrf_token,
    require_login_before_request,
)
from app.session_utils import (
    get_active_language,
    get_current_user,
    get_membership_tier,
    get_owner_key,
)


def create_app(config_class: type[Config] = Config) -> Flask:
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["PRIVATE_UPLOAD_DIR"], exist_ok=True)

    configure_logging(app)
    if (
        not app.debug
        and not app.testing
        and app.config.get("SECRET_KEY") == "furnishfusion-dev-secret-change-in-prod"
    ):
        app.logger.warning(
            "Using default development SECRET_KEY outside debug/testing. Set SECRET_KEY in environment before production deployment."
        )
    app.teardown_appcontext(close_db)
    app.before_request(csrf_protect_before_request)
    app.before_request(require_login_before_request)
    app.after_request(apply_security_headers)

    with app.app_context():
        init_db()

    app.register_blueprint(products_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(cart_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_global_context():
        owner_key = get_owner_key()
        current_user = get_current_user()
        active_tier_id = get_membership_tier()
        plans = Config.get_membership_plans(app.config)
        media = get_media_storage()
        active_lang = get_active_language()

        def t(key: str, fallback: str | None = None) -> str:
            return translate(key, active_lang, fallback=fallback)

        return {
            "current_user": current_user,
            "cart_count": CartRepository.get_cart_count(owner_key),
            "wishlist_count": WishlistRepository.count(owner_key),
            "wishlist_ids": WishlistRepository.get_product_ids(owner_key),
            "furniture_categories": app.config["FURNITURE_CATEGORIES"],
            "active_tier": plans.get(active_tier_id, plans["free"]),
            "media_url": media.get_image_url,
            "csrf_token": get_csrf_token,
            "ai_status": get_ai_status(),
            "active_lang": active_lang,
            "lang_meta": get_language_meta(active_lang),
            "supported_languages": SUPPORTED_LANGUAGES,
            "t": t,
        }

    @app.template_filter("currency")
    def format_currency(value: float | int | None) -> str:
        return format_inr(value)

    @app.template_filter("tr")
    def tr_filter(text: str | None) -> str:
        return translate_text(str(text or ""), get_active_language())

    @app.template_filter("t_cat")
    def t_cat_filter(name: str | None) -> str:
        return translate_category(str(name or ""), get_active_language())

    @app.template_filter("t_wood")
    def t_wood_filter(wood: str | None) -> str:
        return translate_wood(str(wood or ""), get_active_language())

    @app.template_filter("t_style")
    def t_style_filter(style: str | None) -> str:
        return translate_style(str(style or ""), get_active_language())

    @app.template_filter("t_stock")
    def t_stock_filter(status: str | None) -> str:
        return translate_stock_status(str(status or ""), get_active_language())

    @app.template_filter("t_prod_name")
    def t_prod_name_filter(name: str | None) -> str:
        return translate_product_name(str(name or ""), get_active_language())

    @app.template_filter("t_prod_desc")
    def t_prod_desc_filter(product: dict, mode: str = "full") -> str:
        return translate_product_description(product, get_active_language(), short=(mode == "short"))

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html", error=error), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large(error):
        return render_template("errors/403.html", error="Uploaded file exceeds maximum allowed size (5 MB)."), 413

    @app.errorhandler(500)
    def server_error(error):
        return render_template("errors/500.html"), 500

    return app
