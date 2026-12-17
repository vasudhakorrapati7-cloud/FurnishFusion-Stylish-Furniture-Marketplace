"""Automated tests for Smart Space Scanner, My Dream Product, AI Home Stylist,
AI Room Preview, Complete My Room, Wishlist, and Saved Designs.
"""

from __future__ import annotations

import io
import struct
import unittest
import zlib

from tests.test_app import BaseFFTestCase


def make_test_png(width: int = 4, height: int = 4, rgb: tuple[int, int, int] = (235, 225, 210)) -> bytes:
    """Create a valid minimal 8-bit RGB PNG in memory using stdlib zlib."""
    raw_rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


class AIFeaturesTests(BaseFFTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.login_as("demo@furnishfusion.com", "Furnish2026!")

    def test_smart_space_scanner_confirmed_measurements(self) -> None:
        token = self.get_csrf("/smart-space-scanner")
        # Confirmed space: 185 x 95 x 85 cm -> Milan Loveseat (176x90x76) fits, Oslo (228x98x78) exceeds
        resp = self.client.post(
            "/api/smart-space-scanner",
            json={
                "category": "Sofas",
                "width_cm": 185,
                "depth_cm": 95,
                "height_cm": 85,
                "budget": 125000,
            },
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()["result"]
        suitable_ids = [x["product"]["product_id"] for x in data["suitable"]]
        oversized_ids = [x["product"]["product_id"] for x in data["oversized"]]
        self.assertIn("ff-sofa-003", suitable_ids)
        self.assertNotIn("ff-sofa-001", suitable_ids)
        self.assertGreaterEqual(len(oversized_ids), 1)
        # Honest unconfigured AI message when no key is set
        self.assertFalse(data["ai_status"]["configured"])
        self.assertIn("not configured", data["ai_status"]["message"].lower())

    def test_my_dream_product_never_claims_fake_exact_match(self) -> None:
        token = self.get_csrf("/dream-product")
        png = make_test_png()
        # Without brand+model evidence, must NOT claim exact match
        resp = self.client.post(
            "/dream-product",
            data={
                "csrf_token": token,
                "category": "Sofas",
                "reference_image": (io.BytesIO(png), "sofa.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("Verified Exact Match", html)
        self.assertIn("No exact brand/model match confirmed", html)

        # With explicit matching brand + model evidence, exact match is supported
        resp2 = self.client.post(
            "/dream-product",
            data={
                "csrf_token": token,
                "brand": "NordicForm Studio",
                "model": "Oslo Cloud",
                "category": "Sofas",
                "reference_image": (io.BytesIO(png), "oslo.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertIn("Verified Exact Match", resp2.get_data(as_text=True))

    def test_ai_home_stylist_and_save_design(self) -> None:
        token = self.get_csrf("/ai-home-stylist")
        resp = self.client.post(
            "/ai-home-stylist",
            data={
                "csrf_token": token,
                "room_type": "Living Room",
                "style": "Nordic Minimalist",
                "budget": "200000",
                "categories": ["Sofas", "Coffee Tables", "Chairs"],
            },
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Combined Estimated Cost", html)
        self.assertIn("Save Recommendations", html)

        save = self.client.post(
            "/designs/save",
            data={
                "csrf_token": token,
                "design_type": "stylist",
                "title": "Nordic Living Concept",
                "room_type": "Living Room",
                "style": "Nordic Minimalist",
                "budget": "200000",
                "total_cost": "3610",
                "product_ids": "ff-sofa-001,ff-coffee-001,ff-chair-001",
            },
            follow_redirects=True,
        )
        self.assertEqual(save.status_code, 200)
        self.assertIn("Nordic Living Concept", save.get_data(as_text=True))

    def test_ai_room_preview_preserves_layout_and_labels_concept(self) -> None:
        token = self.get_csrf("/ai-room-preview")
        png = make_test_png(32, 24)
        resp = self.client.post(
            "/ai-room-preview",
            data={
                "csrf_token": token,
                "product_id": "ff-sofa-001",
                "placement": "Center",
                "room_photo": (io.BytesIO(png), "living.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Illustrative Concept Notice", html)
        self.assertIn("/uploads/preview/PRV-", html)

    def test_complete_my_room_bundle_and_cart(self) -> None:
        token = self.get_csrf("/complete-my-room")
        resp = self.client.post(
            "/complete-my-room",
            data={
                "csrf_token": token,
                "room_type": "Study Room",
                "width_cm": "350",
                "depth_cm": "300",
                "height_cm": "260",
                "budget": "160000",
                "style": "Any",
                "categories": ["Study Tables", "Chairs", "Bookshelves", "Shelves"],
            },
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Combined Collection Total", html)
        self.assertIn("Add Complete Collection to Cart", html)

        add_all = self.client.post(
            "/cart/add-collection",
            data={
                "csrf_token": token,
                "product_ids": "ff-study-001,ff-chair-001,ff-bookshelf-001",
            },
            follow_redirects=True,
        )
        self.assertEqual(add_all.status_code, 200)
        self.assertIn("Added 3 furniture piece(s)", add_all.get_data(as_text=True))

        # Verify coordinated floorplan SVG blueprint is included in Complete My Room
        self.assertIn("data:image/svg+xml", html)

    def test_client_rgb_fallback_for_jpeg_dream_product(self) -> None:
        token = self.get_csrf("/dream-product")
        minimal_jpeg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\x18\x00\x20\x03\x01\x11\x00\xff\xd9"
        resp = self.client.post(
            "/dream-product",
            data={
                "csrf_token": token,
                "category": "All",
                "client_rgb": "132,78,44",
                "reference_image": (io.BytesIO(minimal_jpeg), "walnut_chair.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Detected tone:", html)
        self.assertNotIn("Detected tone: Unknown", html)


if __name__ == "__main__":
    unittest.main()
