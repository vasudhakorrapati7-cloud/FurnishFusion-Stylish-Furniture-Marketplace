"""Core marketplace, authentication, CSRF, cart, checkout, and membership tests."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest

from app import create_app
from app.config import Config


def extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    if m:
        return m.group(1)
    m2 = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return m2.group(1) if m2 else ""


class BaseFFTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp(prefix="ff_test_")
        self.db_path = os.path.join(self.temp_dir, "test.db")
        self.upload_dir = os.path.join(self.temp_dir, "uploads")

        class TempConfig(Config):
            TESTING = True
            SECRET_KEY = "test-secret-key"
            SQLITE_DB_PATH = self.db_path
            PRIVATE_UPLOAD_DIR = self.upload_dir
            GEMINI_API_KEY = ""
            OPENAI_API_KEY = ""

        self.app = create_app(TempConfig)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def get_csrf(self, path: str = "/login") -> str:
        resp = self.client.get(path)
        return extract_csrf(resp.get_data(as_text=True))

    def login_as(self, email: str, password: str, follow_redirects: bool = True):
        token = self.get_csrf("/login")
        return self.client.post(
            "/login",
            data={"csrf_token": token, "email": email, "password": password},
            follow_redirects=follow_redirects,
        )


class MarketplaceAndAuthTests(BaseFFTestCase):
    def test_login_first_protection_and_authenticated_pages(self) -> None:
        # Public auth & health routes remain accessible without login
        for path in ("/login", "/register", "/forgot-password", "/health"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Public route failed: {path}")

        login_html = self.client.get("/login").get_data(as_text=True)
        self.assertIn("Furnish<span>Fusion</span>", login_html)
        self.assertIn('data-toggle-password="password"', login_html)
        self.assertIn("Forgot Password?", login_html)
        self.assertIn("Create an Account", login_html)

        # Opening root or protected routes logged out must redirect to /login
        root_resp = self.client.get("/")
        self.assertEqual(root_resp.status_code, 302)
        self.assertTrue(root_resp.headers["Location"].endswith("/login"))

        protected_routes = [
            "/shop",
            "/product/oslo-cloud-boucle-sofa",
            "/smart-space-scanner",
            "/dream-product",
            "/ai-home-stylist",
            "/ai-room-preview",
            "/complete-my-room",
            "/membership",
            "/designs",
            "/cart",
            "/wishlist",
            "/checkout",
            "/orders/history",
            "/account",
        ]
        for path in protected_routes:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 302, f"Route was not protected: {path}")
            self.assertIn("/login", resp.headers["Location"])

        # Protected APIs return 401 JSON when logged out
        self.assertEqual(self.client.get("/api/products").status_code, 401)
        self.assertEqual(self.client.get("/api/cart").status_code, 401)

        # Deep-link redirect: /login?next=/shop?category%3DSofas returns user to /shop?category=Sofas
        redir = self.client.get("/shop?category=Sofas")
        self.assertIn("/login?next=/shop?category%3DSofas", redir.headers["Location"])
        csrf = self.get_csrf("/login?next=/shop?category%3DSofas")
        signed_in = self.client.post(
            "/login",
            data={
                "csrf_token": csrf,
                "email": "demo@furnishfusion.com",
                "password": "Furnish2026!",
                "next": "/shop?category=Sofas",
            },
            follow_redirects=False,
        )
        self.assertEqual(signed_in.status_code, 302)
        self.assertTrue(signed_in.headers["Location"].endswith("/shop?category=Sofas"))

        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Imagine It. Match It. Fit It. Furnish It.", home_html)
        for cat in [
            "Sofas", "Beds", "Wardrobes", "Dining Tables", "Chairs",
            "Coffee Tables", "Study Tables", "Cabinets", "Bookshelves", "Shelves",
        ]:
            self.assertIn(cat, home_html)

        # Confirm strictly furniture and full category targets (155 total)
        api_all = self.client.get("/api/products").get_json()
        self.assertEqual(api_all["count"], 155)
        counts: dict[str, int] = {}
        for p in api_all["products"]:
            counts[p["category"]] = counts.get(p["category"], 0) + 1
            self.assertNotIn("refrigerator", p["name"].lower())
            self.assertNotIn("microwave", p["name"].lower())
            self.assertNotIn("television", p["name"].lower())

        self.assertGreaterEqual(counts["Sofas"], 20)
        self.assertGreaterEqual(counts["Beds"], 20)
        self.assertGreaterEqual(counts["Wardrobes"], 15)
        self.assertGreaterEqual(counts["Dining Tables"], 15)
        self.assertGreaterEqual(counts["Chairs"], 15)
        self.assertGreaterEqual(counts["Coffee Tables"], 10)
        self.assertGreaterEqual(counts["Study Tables"], 10)
        self.assertGreaterEqual(counts["Bookshelves"], 10)
        self.assertGreaterEqual(counts["Cabinets"], 10)
        self.assertGreaterEqual(counts["Shelves"], 10)

        # Logout clears session, redirects to /login, and blocks protected pages again
        out_token = self.get_csrf("/")
        logout_resp = self.client.post("/logout", data={"csrf_token": out_token}, follow_redirects=False)
        self.assertEqual(logout_resp.status_code, 302)
        self.assertTrue(logout_resp.headers["Location"].endswith("/login"))
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/shop").status_code, 302)

    def test_forgot_password_and_phone_registration_redirect_home(self) -> None:
        reg_token = self.get_csrf("/register")
        reg = self.client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Ananya Iyer",
                "email": "ananya@example.com",
                "phone": "+91 98765 43210",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=False,
        )
        self.assertEqual(reg.status_code, 302)
        self.assertTrue(reg.headers["Location"].endswith("/"))

        # Account shows saved optional phone number
        acct_html = self.client.get("/account").get_data(as_text=True)
        self.assertIn("+91 98765 43210", acct_html)

        # Sign out and reset password via /forgot-password
        out_token = self.get_csrf("/account")
        self.client.post("/logout", data={"csrf_token": out_token})

        fp_token = self.get_csrf("/forgot-password")
        reset = self.client.post(
            "/forgot-password",
            data={
                "csrf_token": fp_token,
                "email": "ananya@example.com",
                "full_name": "Ananya Iyer",
                "new_password": "NewPassword99",
                "confirm_password": "NewPassword99",
            },
            follow_redirects=False,
        )
        self.assertEqual(reset.status_code, 302)
        self.assertTrue(reset.headers["Location"].endswith("/login"))

        # Verify login works using username or email with new password
        relogin = self.login_as("Ananya Iyer", "NewPassword99", follow_redirects=False)
        self.assertEqual(relogin.status_code, 302)
        self.assertTrue(relogin.headers["Location"].endswith("/"))

    def test_search_and_multi_filters(self) -> None:
        self.login_as("demo@furnishfusion.com", "Furnish2026!")
        resp = self.client.get("/shop?category=Bookshelves&max_price=60000")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Bergen 4-Tier Modular Oak Bookshelf", html)
        self.assertNotIn("Monolith Closed-Base Library Bookshelf", html)
        self.assertIn("₹", html)

        api = self.client.get("/api/products?material=Travertine&color=Sandstone").get_json()
        self.assertGreaterEqual(api["count"], 1)
        for p in api["products"]:
            self.assertIn("travertine", p["material"].lower())

        # Shopping sections, wood_type, brand, and availability filters
        for sec in [
            "trending", "bestsellers", "new_arrivals", "luxury", "budget",
            "solid_wood", "engineered_wood", "teak", "sheesham", "walnut", "modern", "traditional",
        ]:
            sec_resp = self.client.get(f"/api/products?section={sec}").get_json()
            self.assertGreaterEqual(sec_resp["count"], 1, f"Empty section: {sec}")

        # Verify kids / youth furniture and Engineered Wood exist in catalog
        eng_resp = self.client.get("/api/products?section=engineered_wood").get_json()
        self.assertTrue(any("engineered wood" in p["material"].lower() for p in eng_resp["products"]))
        kids_resp = self.client.get("/api/products?q=Kids").get_json()
        self.assertGreaterEqual(kids_resp["count"], 1)

        out_api = self.client.get("/api/products?availability=out_of_stock").get_json()
        self.assertGreaterEqual(out_api["count"], 1)
        for p in out_api["products"]:
            self.assertEqual(p["stock_qty"], 0)
            self.assertFalse(p["in_stock"])

        low_api = self.client.get("/api/products?availability=limited_stock").get_json()
        self.assertGreaterEqual(low_api["count"], 1)
        for p in low_api["products"]:
            self.assertTrue(1 <= p["stock_qty"] <= 4)

    def test_out_of_stock_disabled_and_genuine_reviews(self) -> None:
        self.login_as("demo@furnishfusion.com", "Furnish2026!")
        # Out-of-stock item must disable Add to Cart and reject cart add
        out_html = self.client.get("/product/forma-tufted-walnut-midcentury-sofa").get_data(as_text=True)
        self.assertIn("Out of Stock", out_html)
        self.assertIn('aria-disabled="true"', out_html)
        self.assertIn("No customer reviews yet", out_html)

        token = self.get_csrf("/shop")
        bad_add = self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-013", "quantity": 1},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(bad_add.status_code, 400)

        rev_token = self.get_csrf("/product/oslo-cloud-boucle-sofa")
        rev = self.client.post(
            "/product/oslo-cloud-boucle-sofa/review",
            data={"csrf_token": rev_token, "rating": "5", "comment": "Solid oak plinth and plush boucle cushions."},
            follow_redirects=True,
        )
        self.assertEqual(rev.status_code, 200)
        rev_html = rev.get_data(as_text=True)
        self.assertIn("5.0 (1 verified review)", rev_html)
        self.assertIn("Solid oak plinth and plush boucle cushions.", rev_html)

    def test_csrf_protection_enforced(self) -> None:
        self.login_as("demo@furnishfusion.com", "Furnish2026!")
        # Missing CSRF token must be rejected
        bad = self.client.post("/cart/add", json={"product_id": "ff-sofa-001", "quantity": 1})
        self.assertEqual(bad.status_code, 403)

        token = self.get_csrf("/shop")
        good = self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.get_json()["cart_count"], 1)

    def test_cart_checkout_stock_decrement_and_order_history(self) -> None:
        token = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "full_name": "Elena Rostova",
                "email": "elena@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )

        # Check initial stock of ff-sofa-001 (9)
        before = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]

        token = self.get_csrf("/shop")
        add = self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 2},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(add.status_code, 200)

        cart_data = self.client.get("/api/cart").get_json()
        self.assertEqual(cart_data["totals"]["subtotal"], 189000.0)
        self.assertEqual(cart_data["totals"]["tax_amount"], round(189000.0 * 0.12, 2))
        self.assertEqual(cart_data["totals"]["shipping_fee"], 1999.0)  # Free tier delivery

        order_resp = self.client.post(
            "/orders/place",
            data={
                "csrf_token": token,
                "customer_name": "Elena Rostova",
                "customer_email": "elena@example.com",
                "shipping_address": "420 Mercer Street",
                "city": "Bengaluru",
                "postal_code": "560001",
                "delivery_option": "standard",
                "payment_method": "Mock Card Demo (Simulated)",
            },
            follow_redirects=True,
        )
        self.assertEqual(order_resp.status_code, 200)
        conf_html = order_resp.get_data(as_text=True)
        self.assertIn("Order Confirmed", conf_html)
        self.assertIn("Notification Status:", conf_html)
        self.assertIn("order-tracker", conf_html)
        self.assertIn("GST (12%)", conf_html)

        after = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]
        self.assertEqual(after, before - 2)

        hist = self.client.get("/orders/history")
        self.assertEqual(hist.status_code, 200)
        self.assertIn("420 Mercer Street", hist.get_data(as_text=True))

        # Now that Elena purchased ff-sofa-001, submitting a review earns Verified Purchase
        rev_token = self.get_csrf("/product/oslo-cloud-boucle-sofa")
        rev = self.client.post(
            "/product/oslo-cloud-boucle-sofa/review",
            data={
                "csrf_token": rev_token,
                "rating": "5",
                "title": "Plush comfort",
                "comment": "Solid oak plinth and verified buyer quality.",
            },
            follow_redirects=True,
        )
        self.assertIn("Verified Purchase", rev.get_data(as_text=True))

    def test_membership_free_and_premium_lifecycle_and_profile(self) -> None:
        token = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "full_name": "Marcus Chen",
                "email": "marcus@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )

        # Essential dimensions remain free on Free plan
        detail = self.client.get("/product/oslo-cloud-boucle-sofa").get_data(as_text=True)
        self.assertIn("228", detail)
        self.assertIn("Dimensions &amp; Safety Information", detail)

        # Upgrade to Premium annual
        token = self.get_csrf("/membership")
        up = self.client.post(
            "/membership/select",
            data={"csrf_token": token, "tier_id": "premium", "billing_cycle": "annual"},
            follow_redirects=True,
        )
        self.assertEqual(up.status_code, 200)
        self.assertIn("ACTIVE", up.get_data(as_text=True))

        # Verify 12% discount + free delivery in cart
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-coffee-001", "quantity": 1},
            headers={"X-CSRFToken": token},
        )
        cart_data = self.client.get("/api/cart").get_json()
        self.assertEqual(cart_data["totals"]["discount_rate"], 0.12)
        self.assertEqual(cart_data["totals"]["shipping_fee"], 0.0)

        # Cancel Premium
        cancel = self.client.post(
            "/membership/cancel",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("reverted to the Free plan", cancel.get_data(as_text=True))

        # Update profile
        prof = self.client.post(
            "/account/profile",
            data={
                "csrf_token": token,
                "full_name": "Marcus Vance",
                "phone": "555-0199",
                "address": "10 Oak Ave",
                "city": "Seattle",
                "postal_code": "98101",
            },
            follow_redirects=True,
        )
        self.assertIn("Marcus Vance", prof.get_data(as_text=True))

    def test_live_checkout_delivery_api_and_guest_design_merge(self) -> None:
        from app.repositories import CartRepository, SavedDesignRepository

        # Verify guest saved design & cart merging helper plus live authenticated delivery API
        guest_key = "guest:merge-check-1"
        with self.app.app_context():
            SavedDesignRepository.save_design(
                owner_key=guest_key,
                user_id=None,
                design_type="stylist",
                title="Guest Oak Living Suite",
                room_type="Living Room",
                style="Nordic Minimalist",
                budget=150000.0,
                total_cost=94500.0,
                payload={"products": []},
            )

        reg_token = self.get_csrf("/register")
        reg = self.client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Claire Bennett",
                "email": "claire@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg.status_code, 200)

        with self.app.app_context():
            from app.repositories import UserRepository
            user = UserRepository.get_by_email("claire@example.com")
            CartRepository.merge_guest_into_user(guest_key, f"user:{user['user_id']}")

        designs_html = self.client.get("/designs").get_data(as_text=True)
        self.assertIn("Guest Oak Living Suite", designs_html)

        token = self.get_csrf("/shop")
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-coffee-001", "quantity": 1},
            headers={"X-CSRFToken": token},
        )
        std = self.client.get("/api/cart?delivery=standard").get_json()
        prio = self.client.get("/api/cart?delivery=priority").get_json()
        self.assertGreater(prio["totals"]["shipping_fee"], std["totals"]["shipping_fee"])
        self.assertGreater(prio["totals"]["total"], std["totals"]["total"])

    def test_ratings_breakdown_helpful_votes_sorting_and_sample_labels(self) -> None:
        self.login_as("demo@furnishfusion.com", "Furnish2026!")
        # Verify varied product ratings across catalog (not identical)
        prods = self.client.get("/api/products").get_json()["products"]
        distinct_ratings = {p["rating"] for p in prods if p["review_count"] > 0}
        self.assertGreaterEqual(len(distinct_ratings), 3)

        # Product with seeded sample reviews shows Sample Demo Review (not Verified Purchase) + breakdown bars
        detail = self.client.get("/product/verona-modular-corner-sectional").get_data(as_text=True)
        self.assertIn("Sample Demo Review", detail)
        self.assertNotIn("badge-verified", detail)
        self.assertIn("rating-breakdown-list", detail)
        self.assertIn("Most Recent", detail)
        self.assertIn("Most Helpful", detail)
        self.assertIn("Highest Rated", detail)

        # Sorting endpoints respond 200
        self.assertEqual(
            self.client.get("/product/verona-modular-corner-sectional?review_sort=helpful").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/product/verona-modular-corner-sectional?review_sort=highest").status_code,
            200,
        )

        # Helpful vote AJAX endpoint increments vote count cleanly
        m_rev = re.search(r'data-review-vote="(\d+)"', detail)
        self.assertIsNotNone(m_rev)
        review_id = m_rev.group(1)
        csrf = extract_csrf(detail)
        vote_resp = self.client.post(
            f"/reviews/{review_id}/vote",
            json={"vote_type": "helpful"},
            headers={"X-CSRFToken": csrf},
        )
        self.assertEqual(vote_resp.status_code, 200)
        self.assertTrue(vote_resp.get_json()["ok"])

    def test_payment_sandbox_decline_and_duplicate_order_prevention(self) -> None:
        self.login_as("demo@furnishfusion.com", "Furnish2026!")
        token = self.get_csrf("/shop")
        before_stock = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]

        self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": token},
        )
        checkout_html = self.client.get("/checkout").get_data(as_text=True)
        m_chk = re.search(r'name="checkout_token" value="([^"]+)"', checkout_html)
        self.assertIsNotNone(m_chk)
        chk_token = m_chk.group(1)

        # 1. Sandbox decline must fail cleanly without creating an order or decrementing stock
        declined = self.client.post(
            "/orders/place",
            data={
                "csrf_token": token,
                "checkout_token": chk_token,
                "customer_name": "Clara Vance",
                "customer_email": "demo@furnishfusion.com",
                "shipping_address": "12 Indiranagar 100ft Rd",
                "city": "Bengaluru",
                "postal_code": "560038",
                "delivery_option": "standard",
                "payment_method": "Mock UPI / NetBanking Demo (Simulated)",
                "sandbox_outcome": "decline",
            },
        )
        self.assertEqual(declined.status_code, 402)
        self.assertIn("Sandbox payment declined", declined.get_data(as_text=True))
        self.assertEqual(self.client.get("/api/cart").get_json()["cart_count"], 1)

        # 2. Approve order once, then replay exact checkout_token -> duplicate blocked!
        ok1 = self.client.post(
            "/orders/place",
            data={
                "csrf_token": token,
                "checkout_token": chk_token,
                "customer_name": "Clara Vance",
                "customer_email": "demo@furnishfusion.com",
                "shipping_address": "12 Indiranagar 100ft Rd",
                "city": "Bengaluru",
                "postal_code": "560038",
                "delivery_option": "standard",
                "payment_method": "Mock UPI / NetBanking Demo (Simulated)",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok1.status_code, 200)
        self.assertIn("Order Confirmed", ok1.get_data(as_text=True))
        after_first = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]
        self.assertEqual(after_first, before_stock - 1)

        # Re-submitting same checkout_token must not double-decrement stock
        ok2 = self.client.post(
            "/orders/place",
            data={
                "csrf_token": token,
                "checkout_token": chk_token,
                "customer_name": "Clara Vance",
                "customer_email": "demo@furnishfusion.com",
                "shipping_address": "12 Indiranagar 100ft Rd",
                "city": "Bengaluru",
                "postal_code": "560038",
                "delivery_option": "standard",
                "payment_method": "Mock UPI / NetBanking Demo (Simulated)",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok2.status_code, 200)
        self.assertIn("Duplicate submission prevented", ok2.get_data(as_text=True))
        after_replay = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]
        self.assertEqual(after_replay, after_first)

    def test_my_orders_empty_detail_snapshot_idor_and_admin_timeline(self) -> None:
        # 1. Register Customer A and verify empty My Orders state & nav link
        reg_token = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Aarav Mehta",
                "email": "aarav@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )
        empty_resp = self.client.get("/my-orders")
        self.assertEqual(empty_resp.status_code, 200)
        empty_html = empty_resp.get_data(as_text=True)
        self.assertIn("My Orders", empty_html)
        self.assertIn("No furniture orders placed yet", empty_html)
        self.assertIn("Explore Furniture Catalog", empty_html)

        # 2. Add item to cart and place order
        csrf = self.get_csrf("/shop")
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": csrf},
        )
        placed = self.client.post(
            "/orders/place",
            data={
                "csrf_token": csrf,
                "customer_name": "Aarav Mehta",
                "customer_email": "aarav@example.com",
                "shipping_address": "18 Lavelle Road",
                "city": "Bengaluru",
                "postal_code": "560001",
                "delivery_option": "standard",
                "payment_method": "Mock Card Demo (Simulated)",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        self.assertEqual(placed.status_code, 200)
        m_ord = re.search(r"(FF-[A-Z0-9]{8})", placed.get_data(as_text=True))
        self.assertIsNotNone(m_ord)
        order_num = m_ord.group(1)

        # 3. Verify order appears in My Orders and Order Details with snapshot image & GST
        hist_html = self.client.get("/my-orders").get_data(as_text=True)
        self.assertIn(order_num, hist_html)
        self.assertIn("oslo-cloud-boucle-sofa.jpg", hist_html)
        self.assertIn("Demo Paid (Simulated)", hist_html)
        self.assertIn("GST (12%)", hist_html)

        detail_html = self.client.get(f"/orders/{order_num}").get_data(as_text=True)
        self.assertIn("Order Status Timeline", detail_html)
        self.assertIn("Status Update Log", detail_html)
        for st in ("Pending", "Confirmed", "Processing", "Shipped", "Delivered"):
            self.assertIn(st, detail_html)
        self.assertIn("Oslo Cloud Bouclé 3-Seater Sofa", detail_html)
        self.assertIn("oslo-cloud-boucle-sofa.jpg", detail_html)

        # Customer cannot post to admin order status update
        cust_csrf = self.get_csrf("/shop")
        cust_admin = self.client.post(
            f"/admin/orders/{order_num}/status",
            data={"csrf_token": cust_csrf, "status": "Shipped"},
        )
        self.assertEqual(cust_admin.status_code, 403)

        # 4. Logout & register Customer B -> IDOR check returns 403 on Customer A's order
        self.client.post("/logout", data={"csrf_token": cust_csrf})
        reg_b = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": reg_b,
                "full_name": "Priya Nair",
                "email": "priya@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )
        self.assertEqual(self.client.get(f"/orders/{order_num}").status_code, 403)
        self.assertEqual(self.client.get(f"/orders/{order_num}/confirmation").status_code, 403)
        self.assertNotIn(order_num, self.client.get("/my-orders").get_data(as_text=True))

        # 5. Admin logs in, updates order statuses with notes, and mutates product price
        self.client.post("/logout", data={"csrf_token": self.get_csrf("/shop")})
        adm_csrf = self.get_csrf("/login")
        self.client.post(
            "/login",
            data={
                "csrf_token": adm_csrf,
                "email": "admin@furnishfusion.com",
                "password": "AdminFusion2026!",
            },
            follow_redirects=True,
        )
        dash_html = self.client.get("/admin/").get_data(as_text=True)
        self.assertIn(order_num, dash_html)
        upd_csrf = extract_csrf(dash_html)

        for next_st, note in [
            ("Processing", "Crafted & packed at Bengaluru workshop"),
            ("Shipped", "Dispatched via white-glove freight carrier"),
            ("Delivered", "Signed & installed in living room"),
        ]:
            upd = self.client.post(
                f"/admin/orders/{order_num}/status",
                data={"csrf_token": upd_csrf, "status": next_st, "note": note},
                follow_redirects=True,
            )
            self.assertEqual(upd.status_code, 200)

        # Alter live catalog product price afterwards to confirm historical snapshot holds
        self.client.post(
            "/admin/products/ff-sofa-001/quick-update",
            data={"csrf_token": upd_csrf, "price": "125000", "stock_qty": "8"},
            follow_redirects=True,
        )

        # 6. Customer A logs back in -> order & timestamped history & original unit price intact
        self.client.post("/logout", data={"csrf_token": upd_csrf})
        a_login_csrf = self.get_csrf("/login")
        self.client.post(
            "/login",
            data={
                "csrf_token": a_login_csrf,
                "email": "aarav@example.com",
                "password": "Password123",
            },
            follow_redirects=True,
        )
        relogin_detail = self.client.get(f"/orders/{order_num}").get_data(as_text=True)
        self.assertIn("Delivered", relogin_detail)
        self.assertIn("Dispatched via white-glove freight carrier", relogin_detail)
        self.assertIn("Signed &amp; installed in living room", relogin_detail)
        self.assertIn("admin@furnishfusion.com", relogin_detail)
        self.assertIn("94,500", relogin_detail)
        self.assertNotIn("1,25,000", relogin_detail)

    def test_account_addresses_advanced_search_payments_and_cancellations(self) -> None:
        from app.db import get_db

        # 1. Register user & verify Account dropdown + NO Wallet link
        reg_token = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Rohan Kulkarni",
                "email": "rohan@example.com",
                "phone": "9876543210",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("accountMenuBtn", home_html)
        self.assertIn("Manage Delivery Addresses", home_html)
        self.assertIn("Track Orders", home_html)
        self.assertIn("Returns &amp; Refunds", home_html)
        self.assertNotIn("Wallet", home_html)

        # 2. Edit personal info (Name, Email, Phone) & manage saved delivery addresses
        acc_csrf = self.get_csrf("/account")
        prof_upd = self.client.post(
            "/account/profile",
            data={
                "csrf_token": acc_csrf,
                "full_name": "Rohan S. Kulkarni",
                "email": "rohan.k@example.com",
                "phone": "+91 98765 00001",
            },
            follow_redirects=True,
        )
        self.assertEqual(prof_upd.status_code, 200)
        self.assertIn("rohan.k@example.com", prof_upd.get_data(as_text=True))

        # Add Home + Office addresses & switch default
        self.client.post(
            "/account/addresses/add",
            data={
                "csrf_token": acc_csrf,
                "label": "Home",
                "recipient_name": "Rohan Kulkarni",
                "phone": "9876500001",
                "street_address": "24 Koregaon Park",
                "city": "Pune",
                "postal_code": "411001",
                "is_default": "1",
            },
            follow_redirects=True,
        )
        add_office = self.client.post(
            "/account/addresses/add",
            data={
                "csrf_token": acc_csrf,
                "label": "Office",
                "recipient_name": "Rohan Kulkarni",
                "phone": "9876500002",
                "street_address": "88 Magarpatta Tower",
                "city": "Pune",
                "postal_code": "411028",
            },
            follow_redirects=True,
        )
        office_html = add_office.get_data(as_text=True)
        self.assertIn("24 Koregaon Park", office_html)
        self.assertIn("88 Magarpatta Tower", office_html)

        # 3. Advanced Search: live suggestions API, recent search history, clear history, size filter
        suggest = self.client.get("/api/search/suggest?q=Walnut").get_json()
        self.assertTrue(suggest["ok"])
        self.assertGreater(len(suggest["products"]), 0)
        self.assertGreater(len(suggest["facets"]), 0)

        search_page = self.client.get("/search?q=Walnut&size=large&sort=popularity")
        self.assertEqual(search_page.status_code, 200)
        s_html = search_page.get_data(as_text=True)
        self.assertIn("Recent Searches:", s_html)
        self.assertIn("Clear History", s_html)

        suggest_after = self.client.get("/api/search/suggest?q=").get_json()
        self.assertIn("Walnut", suggest_after["recent"])
        self.client.post("/api/search/history/clear", headers={"X-CSRFToken": acc_csrf})
        suggest_cleared = self.client.get("/api/search/suggest?q=").get_json()
        self.assertEqual(suggest_cleared["recent"], [])

        # 4. Checkout: verify 5 payment methods, place prepaid UPI order, then cancel with reason
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": acc_csrf},
        )
        chk_html = self.client.get("/checkout").get_data(as_text=True)
        for pm in ("Cash on Delivery (COD)", "UPI", "Credit Card", "Debit Card", "Net Banking"):
            self.assertIn(pm, chk_html)
        self.assertIn("Selected Payment Method", chk_html)

        before_stock = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]
        upi_place = self.client.post(
            "/orders/place",
            data={
                "csrf_token": acc_csrf,
                "customer_name": "Rohan S. Kulkarni",
                "customer_email": "rohan.k@example.com",
                "shipping_address": "24 Koregaon Park",
                "city": "Pune",
                "postal_code": "411001",
                "delivery_option": "standard",
                "payment_method": "UPI",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        m_upi = re.search(r"(FF-[A-Z0-9]{8})", upi_place.get_data(as_text=True))
        self.assertIsNotNone(m_upi)
        upi_order = m_upi.group(1)

        # Prepaid cancellation requires confirmation & reason, sets Refund Initiated, restores stock
        no_conf = self.client.post(
            f"/orders/{upi_order}/cancel",
            data={"csrf_token": acc_csrf, "cancellation_reason": "Ordered by mistake"},
        )
        self.assertEqual(no_conf.status_code, 400)

        cancelled_upi = self.client.post(
            f"/orders/{upi_order}/cancel",
            data={
                "csrf_token": acc_csrf,
                "cancellation_reason": "Ordered by mistake",
                "confirm_cancel": "1",
            },
            follow_redirects=True,
        )
        self.assertEqual(cancelled_upi.status_code, 200)
        cu_html = cancelled_upi.get_data(as_text=True)
        self.assertIn("Cancelled", cu_html)
        self.assertIn("Refund Initiated (Demo", cu_html)
        restored_stock = self.client.get("/api/products?q=Oslo%20Cloud").get_json()["products"][0]["stock_qty"]
        self.assertEqual(restored_stock, before_stock)

        # 5. Place Cash on Delivery (COD) order, cancel it -> No Refund Required (COD Not Collected)
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": acc_csrf},
        )
        cod_place = self.client.post(
            "/orders/place",
            data={
                "csrf_token": acc_csrf,
                "customer_name": "Rohan S. Kulkarni",
                "customer_email": "rohan.k@example.com",
                "shipping_address": "24 Koregaon Park",
                "city": "Pune",
                "postal_code": "411001",
                "delivery_option": "standard",
                "payment_method": "Cash on Delivery (COD)",
            },
            follow_redirects=True,
        )
        cod_order = re.search(r"(FF-[A-Z0-9]{8})", cod_place.get_data(as_text=True)).group(1)
        cancelled_cod = self.client.post(
            f"/orders/{cod_order}/cancel",
            data={
                "csrf_token": acc_csrf,
                "cancellation_reason": "Found a better alternative",
                "confirm_cancel": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("No Refund Required (COD Not Collected)", cancelled_cod.get_data(as_text=True))

        # 6. Past-deadline order cannot be cancelled; Returns & Refunds / Track Orders pages work
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-sofa-001", "quantity": 1},
            headers={"X-CSRFToken": acc_csrf},
        )
        late_place = self.client.post(
            "/orders/place",
            data={
                "csrf_token": acc_csrf,
                "customer_name": "Rohan S. Kulkarni",
                "customer_email": "rohan.k@example.com",
                "shipping_address": "24 Koregaon Park",
                "city": "Pune",
                "postal_code": "411001",
                "delivery_option": "standard",
                "payment_method": "Net Banking",
            },
            follow_redirects=True,
        )
        late_order = re.search(r"(FF-[A-Z0-9]{8})", late_place.get_data(as_text=True)).group(1)

        with self.app.app_context():
            db = get_db()
            db.execute(
                "UPDATE orders SET created_at = '2020-01-01T00:00:00+00:00' WHERE order_number = ?",
                (late_order,),
            )
            db.commit()

        blocked_late = self.client.post(
            f"/orders/{late_order}/cancel",
            data={
                "csrf_token": acc_csrf,
                "cancellation_reason": "Ordered by mistake",
                "confirm_cancel": "1",
            },
        )
        self.assertEqual(blocked_late.status_code, 400)

        # Mark that order Delivered in DB to verify Return Request flow & Track Orders lookup
        with self.app.app_context():
            db = get_db()
            db.execute(
                "UPDATE orders SET status = 'Delivered' WHERE order_number = ?",
                (late_order,),
            )
            db.commit()

        track_html = self.client.get(f"/orders/track?order_number={late_order}").get_data(as_text=True)
        self.assertIn(late_order, track_html)
        self.assertIn("Delivered", track_html)

        ret_resp = self.client.post(
            f"/orders/{late_order}/return",
            data={
                "csrf_token": acc_csrf,
                "return_reason": "Dimensions did not fit my room",
                "return_details": "Requested pickup check.",
            },
            follow_redirects=True,
        )
        ret_html = ret_resp.get_data(as_text=True)
        self.assertIn("Return Requested", ret_html)
        self.assertIn("Refund Initiated (Demo", ret_html)
        self.assertIn("No Refund Required (COD Not Collected)", ret_html)

    def test_welcome_multilingual_persistence_camera_voice_search_and_buy_now(self) -> None:
        import io
        from tests.test_ai_features import make_test_png

        # 1. Public /welcome page shows FurnishFusion splash + native language selection cards
        welcome_resp = self.client.get("/welcome")
        self.assertEqual(welcome_resp.status_code, 200)
        w_html = welcome_resp.get_data(as_text=True)
        self.assertIn("Welcome to FurnishFusion", w_html)
        self.assertIn("Choose your preferred language to continue.", w_html)
        for native in ("English", "తెలుగు", "हिन्दी", "தமிழ்", "ಕನ್ನಡ", "മലയാളം"):
            self.assertIn(native, w_html)

        # 2. Selecting Telugu on /welcome sets cookie + translates UI when registered & returning
        w_csrf = extract_csrf(w_html)
        lang_resp = self.client.post(
            "/language",
            data={"csrf_token": w_csrf, "language": "te", "next": "/register"},
            follow_redirects=False,
        )
        self.assertEqual(lang_resp.status_code, 302)
        self.assertIn("ff_lang=te", lang_resp.headers.get("Set-Cookie", ""))

        reg_csrf = self.get_csrf("/register")
        self.client.post(
            "/register",
            data={
                "csrf_token": reg_csrf,
                "full_name": "Kavya Reddy",
                "email": "kavya@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=True,
        )
        te_home = self.client.get("/").get_data(as_text=True)
        self.assertIn("నా ఆర్డర్లు", te_home)
        self.assertIn("ఇప్పుడే కొనండి", te_home)
        # Duplicate top search strip was removed cleanly
        self.assertNotIn("header-search-strip", te_home)
        # Main homepage search bar upgraded with Camera + Voice icons
        self.assertIn("data-camera-search-open", te_home)
        self.assertIn("data-voice-search-btn", te_home)

        # Logout & log back in from a fresh browser session -> returning user keeps saved Telugu preference
        logout_csrf = extract_csrf(te_home)
        self.client.post("/logout", data={"csrf_token": logout_csrf})
        returning_client = self.app.test_client()
        l_csrf = extract_csrf(returning_client.get("/login").get_data(as_text=True))
        returning_client.post(
            "/login",
            data={"csrf_token": l_csrf, "email": "kavya@example.com", "password": "Password123"},
            follow_redirects=True,
        )
        self.assertIn("నా ఆర్డర్లు", returning_client.get("/").get_data(as_text=True))

        # Re-login primary client as Kavya and verify Account Settings language change to Hindi ('hi')
        self.login_as("kavya@example.com", "Password123")
        acc_csrf = self.get_csrf("/account")
        hi_acc = self.client.post(
            "/account/language",
            data={"csrf_token": acc_csrf, "language": "hi"},
            follow_redirects=True,
        ).get_data(as_text=True)
        self.assertIn("मेरे ऑर्डर", hi_acc)

        # Switch back to English cleanly
        self.client.post(
            "/account/language",
            data={"csrf_token": extract_csrf(hi_acc), "language": "en"},
            follow_redirects=True,
        )

        # 3. Voice Search API parses natural speech ("Show me solid teak wooden beds")
        voice_res = self.client.get("/api/search/voice?transcript=Show%20me%20solid%20teak%20wooden%20beds")
        self.assertEqual(voice_res.status_code, 200)
        v_json = voice_res.get_json()
        self.assertTrue(v_json["ok"])
        self.assertEqual(v_json["parsed"]["category"], "Beds")
        self.assertEqual(v_json["parsed"]["wood_type"], "Teak")
        self.assertGreater(v_json["count"], 0)

        # 4. Camera / Visual Search API validates bad uploads & matches valid furniture photos
        bad_cam = self.client.post(
            "/api/search/visual",
            data={"image": (io.BytesIO(b"not-an-img"), "bad.txt")},
            headers={"X-CSRFToken": self.get_csrf("/")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_cam.status_code, 400)

        png_bytes = make_test_png(24, 24, rgb=(140, 82, 48))
        good_cam = self.client.post(
            "/api/search/visual",
            data={"image": (io.BytesIO(png_bytes), "chair.png"), "category": "Beds"},
            headers={"X-CSRFToken": self.get_csrf("/")},
            content_type="multipart/form-data",
        )
        self.assertEqual(good_cam.status_code, 200)
        cam_json = good_cam.get_json()
        self.assertTrue(cam_json["ok"])
        self.assertGreater(cam_json["count"], 0)
        self.assertIn("price_formatted", cam_json["products"][0])

        # 5. Buy Now independent from Cart & prevents duplicate orders
        shop_csrf = self.get_csrf("/shop")
        # Add 1 item to Cart first to ensure Buy Now does NOT wipe existing cart items
        self.client.post(
            "/cart/add",
            json={"product_id": "ff-bed-001", "quantity": 1},
            headers={"X-CSRFToken": shop_csrf},
        )
        self.assertEqual(self.client.get("/api/cart").get_json()["cart_count"], 1)

        # Product card and detail page both display Buy Now alongside Add to Cart
        detail_html = self.client.get("/product/oslo-cloud-boucle-sofa").get_data(as_text=True)
        self.assertIn("Add to Cart", detail_html)
        self.assertIn("Buy Now", detail_html)

        bn_resp = self.client.post(
            "/buy-now",
            data={
                "csrf_token": shop_csrf,
                "product_id": "ff-sofa-001",
                "quantity": "2",
                "selected_finish": "Smoked Ash",
            },
            follow_redirects=True,
        )
        self.assertEqual(bn_resp.status_code, 200)
        bn_html = bn_resp.get_data(as_text=True)
        self.assertIn("Direct Buy Now Checkout", bn_html)
        self.assertIn("Oslo Cloud Bouclé 3-Seater Sofa", bn_html)
        self.assertIn("Smoked Ash", bn_html)
        self.assertIn("Place Order", bn_html)

        chk_token = re.search(r'name="checkout_token" value="([^"]+)"', bn_html).group(1)
        place_bn = self.client.post(
            "/orders/place",
            data={
                "csrf_token": extract_csrf(bn_html),
                "checkout_token": chk_token,
                "checkout_mode": "buy_now",
                "customer_name": "Kavya Reddy",
                "customer_email": "kavya@example.com",
                "shipping_address": "12 Jubilee Hills",
                "city": "Hyderabad",
                "postal_code": "500033",
                "delivery_option": "standard",
                "payment_method": "Credit Card",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        self.assertEqual(place_bn.status_code, 200)
        place_html = place_bn.get_data(as_text=True)
        self.assertIn("Order Confirmed", place_html)
        self.assertIn("Smoked Ash", place_html)

        # Regular shopping cart MUST still contain its 1 unrelated bed!
        self.assertEqual(self.client.get("/api/cart").get_json()["cart_count"], 1)

        # Duplicate replay of Buy Now checkout_token is blocked
        dup_bn = self.client.post(
            "/orders/place",
            data={
                "csrf_token": extract_csrf(place_html),
                "checkout_token": chk_token,
                "checkout_mode": "buy_now",
                "customer_name": "Kavya Reddy",
                "customer_email": "kavya@example.com",
                "shipping_address": "12 Jubilee Hills",
                "city": "Hyderabad",
                "postal_code": "500033",
                "delivery_option": "standard",
                "payment_method": "Credit Card",
                "sandbox_outcome": "approve",
            },
            follow_redirects=True,
        )
        self.assertIn("Duplicate submission prevented", dup_bn.get_data(as_text=True))

    def test_complete_telugu_localization_and_unwanted_voice_section_removed(self) -> None:
        # 1. Default language is English even on login screen & removed voice status/fallback container absent everywhere
        login_html = self.client.get("/login").get_data(as_text=True)
        self.assertIn("Sign In", login_html)
        self.assertIn("Noto+Sans+Telugu", login_html)

        self.login_as("demo@furnishfusion.com", "Furnish2026!")

        home_en = self.client.get("/").get_data(as_text=True)
        self.assertIn("Trending Furniture", home_en)
        self.assertIn("Best Sellers", home_en)
        self.assertIn("data-voice-search-btn", home_en)
        # Unwanted highlighted section completely removed from homepage HTML, CSS, and JS
        self.assertNotIn("voiceStatusBar", home_en)
        self.assertNotIn("voiceFallbackBox", home_en)
        self.assertNotIn("Stop Listening", home_en)
        self.assertNotIn("వింటున్నాము... మీ ఫర్నిచర్ అవసరాలను చెప్పండి", home_en)
        self.assertNotIn("వినడం ఆపండి", home_en)

        with self.client.get("/static/css/styles.css") as css_resp:
            css_text = css_resp.get_data(as_text=True)
        self.assertNotIn(".voice-status-bar", css_text)
        self.assertNotIn(".voice-fallback-box", css_text)
        with self.client.get("/static/js/main.js") as js_resp:
            js_text = js_resp.get_data(as_text=True)
        self.assertNotIn("voiceStatusBar", js_text)
        self.assertNotIn("voiceFallbackBox", js_text)
        self.assertNotIn("showVoiceFallback", js_text)

        # 2. Switch language to Telugu (te) and verify complete translation across website pages
        csrf = extract_csrf(home_en)
        lang_resp = self.client.post(
            "/language",
            data={"csrf_token": csrf, "language": "te", "next": "/"},
            follow_redirects=True,
        )
        self.assertEqual(lang_resp.status_code, 200)
        home_te = lang_resp.get_data(as_text=True)
        self.assertIn('lang="te"', home_te)
        # Exact Telugu section names requested
        for phrase in (
            "ట్రెండింగ్ ఫర్నిచర్",
            "అత్యధికంగా అమ్ముడైనవి",
            "కొత్తగా వచ్చినవి",
            "విలాసవంతమైన ఫర్నిచర్",
            "బడ్జెట్ ఫర్నిచర్",
            "ఘనమైన కలప",
            "శీషమ్ ఫర్నిచర్",
            "వాల్‌నట్ ఫర్నిచర్",
            "ఆధునిక ఫర్నిచర్",
            "సంప్రదాయ ఫర్నిచర్",
            "ఫర్నిచర్ షాపింగ్",
            "కార్ట్‌లో వేయండి",
            "ఇప్పుడే కొనండి",
            "సోఫా",
            "మంచం",
        ):
            self.assertIn(phrase, home_te)
        self.assertNotIn("voiceStatusBar", home_te)
        self.assertNotIn("వింటున్నాము... మీ ఫర్నిచర్ అవసరాలను చెప్పండి", home_te)
        self.assertNotIn("వినడం ఆపండి", home_te)

        # 3. Verify language persists across subsequent navigation to shop, product detail, cart, orders, account, and AI studio
        shop_te = self.client.get("/search").get_data(as_text=True)
        self.assertIn("అన్నీ చేతితో రూపొందించిన ఫర్నిచర్", shop_te)
        self.assertIn("ఫిల్టర్లు వర్తించు", shop_te)
        self.assertIn("ధర: తక్కువ నుండి ఎక్కువ", shop_te)

        detail_te = self.client.get("/product/oslo-cloud-boucle-sofa").get_data(as_text=True)
        self.assertIn("కొలతలు (వెడల్పు × లోతు × ఎత్తు)", detail_te)
        self.assertIn("కలప రకం &amp; మెటీరియల్", detail_te)
        self.assertIn("సమీక్ష రాయండి", detail_te)
        self.assertIn("విష్‌లిస్ట్‌లో సేవ్ చేయండి", detail_te)

        orders_te = self.client.get("/my-orders").get_data(as_text=True)
        self.assertIn("నా ఫర్నిచర్ ఆర్డర్లు", orders_te)

        account_te = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("వ్యక్తిగత సమాచారం", account_te)
        self.assertIn("భాష ఎంపిక", account_te)

        mem_te = self.client.get("/membership").get_data(as_text=True)
        self.assertIn("ఉచిత &amp; ప్రీమియం సభ్యత్వం", mem_te)

        # 4. Switching back to English restores English interface cleanly
        en_resp = self.client.post(
            "/language",
            data={"csrf_token": extract_csrf(account_te), "language": "en", "next": "/"},
            follow_redirects=True,
        )
        self.assertIn("Trending Furniture", en_resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
