"""Security, RBAC admin management, private upload isolation, and UI checks."""

from __future__ import annotations

import io
import re
import unittest

from tests.test_ai_features import make_test_png
from tests.test_app import BaseFFTestCase, extract_csrf


class AdminAndSecurityTests(BaseFFTestCase):
    def _login(self, email: str, password: str) -> None:
        token = self.get_csrf("/login")
        self.client.post(
            "/login",
            data={"csrf_token": token, "email": email, "password": password},
            follow_redirects=True,
        )

    def test_admin_rbac_and_product_crud(self) -> None:
        # Customer cannot access admin
        self._login("demo@furnishfusion.com", "Furnish2026!")
        denied = self.client.get("/admin/")
        self.assertEqual(denied.status_code, 403)

        # Logout and login as Admin
        token = self.get_csrf("/account")
        self.client.post("/logout", data={"csrf_token": token})
        self._login("admin@furnishfusion.com", "AdminFusion2026!")

        dash = self.client.get("/admin/")
        self.assertEqual(dash.status_code, 200)
        token = extract_csrf(dash.get_data(as_text=True))

        created = self.client.post(
            "/admin/products/new",
            data={
                "csrf_token": token,
                "name": "Bespoke Cedar Bookshelf",
                "category": "Bookshelves",
                "brand": "CedarCraft",
                "price": "890",
                "width_cm": "100",
                "depth_cm": "35",
                "height_cm": "180",
                "stock_qty": "4",
                "material": "Solid Cedar",
                "color": "Natural Cedar",
                "style": "Nordic Minimalist",
                "short_description": "Compact cedar bookcase.",
                "description": "Hand-joined cedar bookshelf for study spaces.",
            },
            follow_redirects=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertIn("Bespoke Cedar Bookshelf", created.get_data(as_text=True))

    def test_upload_validation_and_private_ownership_isolation(self) -> None:
        # 1. Login required first, then reject fake extension or invalid magic bytes
        self._login("demo@furnishfusion.com", "Furnish2026!")
        token = self.get_csrf("/dream-product")
        bad_ext = self.client.post(
            "/dream-product",
            data={
                "csrf_token": token,
                "reference_image": (io.BytesIO(b"not an image"), "malware.exe"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_ext.status_code, 400)

        bad_magic = self.client.post(
            "/dream-product",
            data={
                "csrf_token": token,
                "reference_image": (io.BytesIO(b"fake png bytes"), "fake.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_magic.status_code, 400)

        # 2. User A uploads a private photo; User B must get 403 accessing it
        self._login("demo@furnishfusion.com", "Furnish2026!")
        token_a = self.get_csrf("/ai-room-preview")
        png = make_test_png(20, 20)
        prev = self.client.post(
            "/ai-room-preview",
            data={
                "csrf_token": token_a,
                "product_id": "ff-sofa-001",
                "placement": "Center",
                "room_photo": (io.BytesIO(png), "private-room.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(prev.status_code, 200)
        html = prev.get_data(as_text=True)
        m_upload = re.search(r"/uploads/private/(UPL-[A-Z0-9]+)", html)
        m_preview = re.search(r"/uploads/preview/(PRV-[A-Z0-9]+)", html)
        self.assertIsNotNone(m_upload)
        self.assertIsNotNone(m_preview)
        upload_url = m_upload.group(0)
        preview_url = m_preview.group(0)

        # Owner can access both
        r1 = self.client.get(upload_url)
        self.assertEqual(r1.status_code, 200)
        r1.close()
        r2 = self.client.get(preview_url)
        self.assertEqual(r2.status_code, 200)
        r2.close()

        # Logout & register a second independent user -> must receive 403
        self.client.post("/logout", data={"csrf_token": token_a})
        reg_token = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Other Shopper",
                "email": "other@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        self.assertEqual(self.client.get(upload_url).status_code, 403)
        self.assertEqual(self.client.get(preview_url).status_code, 403)

    def test_security_headers_and_responsive_assets(self) -> None:
        self._login("demo@furnishfusion.com", "Furnish2026!")
        resp = self.client.get("/")
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertIn("no-store", resp.headers.get("Cache-Control", ""))
        html = resp.get_data(as_text=True)
        self.assertIn('name="viewport"', html)
        self.assertNotIn("GEMINI_API_KEY", html)
        self.assertNotIn("AWS_SECRET", html)

        css_resp = self.client.get("/static/css/styles.css")
        css = css_resp.get_data(as_text=True)
        css_resp.close()
        self.assertIn("@media (max-width: 1180px)", css)
        self.assertIn("@media (max-width: 900px)", css)
        self.assertIn("@media (max-width: 620px)", css)
        self.assertIn(".hero-carousel", css)
        self.assertIn(".collection-banners-grid", css)
        self.assertIn(".horizontal-carousel", css)
        self.assertNotIn(".card-img-hover", css)

    def test_visual_galleries_wood_textures_and_unique_product_images(self) -> None:
        self._login("demo@furnishfusion.com", "Furnish2026!")
        home_html = self.client.get("/").get_data(as_text=True)
        for img in [
            "hero-living.jpg",
            "hero-bedroom.jpg",
            "hero-dining.jpg",
            "ai-studio-preview.jpg",
            "teak-wood.jpg",
            "sheesham-wood.jpg",
            "walnut-wood.jpg",
            "oak-wood.jpg",
            "mango-wood.jpg",
            "acacia-wood.jpg",
            "engineered-wood.jpg",
        ]:
            self.assertIn(img, home_html)
        self.assertNotIn("Demo Sample", home_html)
        self.assertNotIn("card-img-hover", home_html)

        shop_html = self.client.get("/shop").get_data(as_text=True)
        self.assertNotIn("card-img-hover", shop_html)

        detail_html = self.client.get("/product/oslo-cloud-boucle-sofa").get_data(as_text=True)
        self.assertIn("detailGalleryTrack", detail_html)
        self.assertIn("data-swipe-gallery", detail_html)
        self.assertIn("gallery-arrow", detail_html)
        self.assertIn("Product View", detail_html)
        self.assertIn("Wood &amp; Material Finish", detail_html)
        self.assertNotIn("Usage Context", detail_html)
        self.assertIn("Dimensions &amp; Details", detail_html)
        self.assertNotIn("Studio Sample", detail_html)

        spec_resp = self.client.get("/product/oslo-cloud-boucle-sofa/spec-sheet.svg")
        self.assertEqual(spec_resp.status_code, 200)
        self.assertIn("image/svg+xml", spec_resp.content_type)
        spec_resp.close()

        # Verify all 155 seeded products have distinct real .jpg interior image paths
        api_all = self.client.get("/api/products").get_json()
        keys = [p["image_key"] for p in api_all["products"]]
        self.assertEqual(len(keys), 155)
        self.assertEqual(len(set(keys)), 155)
        self.assertTrue(all(k.startswith("images/catalog/") and k.endswith(".jpg") for k in keys))

    def test_admin_quick_update_price_and_stock(self) -> None:
        self._login("admin@furnishfusion.com", "AdminFusion2026!")
        admin_page1 = self.client.get("/admin/").get_data(as_text=True)
        self.assertIn("Admin inventory pagination", admin_page1)

        admin_filtered = self.client.get("/admin/?q=Oslo%20Cloud").get_data(as_text=True)
        self.assertIn('<form id="quick-ff-sofa-001"', admin_filtered)
        self.assertIn('form="quick-ff-sofa-001"', admin_filtered)

        token = self.get_csrf("/admin/")
        resp = self.client.post(
            "/admin/products/ff-sofa-001/quick-update",
            data={
                "csrf_token": token,
                "price": "87500",
                "original_price": "107500",
                "stock_qty": "2",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        prod = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]
        self.assertEqual(prod["price"], 87500.0)
        self.assertEqual(prod["stock_qty"], 2)
        self.assertEqual(prod["stock_status"], "Limited Stock (2 left)")

    def test_dynamodb_storage_backend_routing_with_mock(self) -> None:
        from unittest.mock import MagicMock, patch
        from app.repositories import (
            CartRepository,
            OrderRepository,
            ProductRepository,
            UserRepository,
        )

        mock_provider = MagicMock()
        mock_provider.get_product_by_id.return_value = {
            "product_id": "ff-sofa-001",
            "name": "Oslo Cloud Boucle Sofa",
            "finish": "Natural Oak",
            "stock_qty": 5,
            "price": 1850.0,
        }
        mock_provider.get_user_by_email.return_value = {
            "user_id": "dyn-user-1",
            "email": "dyn@example.com",
        }
        mock_provider.create_order.return_value = {
            "order_number": "FF-DYN001",
            "status": "Confirmed",
            "total": 1850.0,
        }

        with self.app.app_context():
            with patch("app.repositories.get_dynamodb_provider", return_value=mock_provider):
                prev_backend = self.app.config.get("STORAGE_BACKEND")
                self.app.config["STORAGE_BACKEND"] = "dynamodb"
                try:
                    prod = ProductRepository.get_by_product_id("ff-sofa-001")
                    self.assertEqual(prod["product_id"], "ff-sofa-001")

                    usr = UserRepository.get_by_email("dyn@example.com")
                    self.assertEqual(usr["user_id"], "dyn-user-1")

                    ok, msg = CartRepository.add_item("user:dyn-user-1", "ff-sofa-001", 2)
                    self.assertTrue(ok)
                    self.assertIn("Added", msg)
                    mock_provider.add_cart_item.assert_called_once()

                    order, err = OrderRepository.create_order(
                        owner_key="user:dyn-user-1",
                        user_id="dyn-user-1",
                        customer_name="Dyn User",
                        customer_email="dyn@example.com",
                        shipping_address="10 Cloud Way",
                        city="Seattle",
                        postal_code="98101",
                        delivery_option="standard",
                        payment_method="Mock Card Demo",
                        items=[{
                            "product_id": "ff-sofa-001",
                            "name": "Oslo Cloud Boucle Sofa",
                            "selected_finish": "Natural Oak",
                            "price": 1850.0,
                            "quantity": 1,
                            "line_total": 1850.0,
                        }],
                        totals={"subtotal": 1850.0, "discount_amount": 0.0, "shipping_fee": 0.0, "total": 1850.0},
                    )
                    self.assertIsNone(err)
                    self.assertEqual(order["order_number"], "FF-DYN001")
                finally:
                    self.app.config["STORAGE_BACKEND"] = prev_backend


if __name__ == "__main__":
    unittest.main()
