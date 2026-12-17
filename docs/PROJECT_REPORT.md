# FurnishFusion — Complete Project Report

**Tagline:** *"Imagine It. Match It. Fit It. Furnish It."*

---

## 1. Abstract

FurnishFusion is an intelligent, full-stack web marketplace dedicated exclusively to furniture. Traditional furniture e-commerce platforms force buyers to manually cross-check product dimensions against room layouts, guess stylistic compatibility across disparate items, and struggle to locate pieces seen in inspiration photos. FurnishFusion unifies a 10-category furniture catalog with five specialized room-planning tools—**Smart Space Scanner**, **My Dream Product**, **AI Home Stylist**, **AI Room Preview**, and **Complete My Room**—alongside secure authentication, role-based catalog administration, mock checkout with live inventory updates, membership tiers, and cloud-ready AWS infrastructure abstractions.

---

## 2. Problem Statement

Online furniture shoppers routinely encounter three pain points:
1. **Dimensional Mismatches**: Buyers order sofas, beds, wardrobes, or desks that exceed room clearances, leading to costly returns.
2. **Visual & Stylistic Fragmentation**: Coordinating materials, finishes, and budgets across multiple room categories is time-consuming and error-prone.
3. **Opaque "AI" Claims**: Many platforms overclaim automated measurement accuracy or fake matches without verifiable evidence.

---

## 3. Proposed System

FurnishFusion solves these problems with a transparent, catalog-grounded architecture:
- **Verified Measurements First**: Smart Space Scanner always computes clearance (`width`, `depth`, `height`) from confirmed user measurements against real database product dimensions.
- **Honest AI Integration**: External Vision APIs (Google Gemini / OpenAI) enhance photo analysis when keys are configured; when unconfigured, the system explicitly notifies the user and executes deterministic catalog-backed matching without fabricating AI output.
- **Strictly Furniture**: Zero appliances or electronics across 10 curated categories (`Sofas`, `Beds`, `Wardrobes`, `Dining Tables`, `Chairs`, `Coffee Tables`, `Study Tables`, `Cabinets`, `Bookshelves`, `Shelves`).
- **Privacy & Security by Default**: Uploaded room photographs are validated via magic bytes and size caps, stored privately outside `static/`, and served only to their verified owner or an administrator.

---

## 4. System Architecture Diagram

```mermaid
flowchart LR
    U["Customer / Admin Browser"] -->|HTTPS / CSRF Token| N["Nginx + ALB"]
    N --> F["Flask Application Factory"]
    F --> BP["Blueprints: Auth, Products, Cart, Orders, AI Studio, Admin"]
    BP --> REPO["Repository Layer"]
    REPO -->|Local Mode| SQL["SQLite (instance/furnishfusion.db)"]
    REPO -->|Cloud Mode| DDB["AWS DynamoDB"]
    BP --> AI["AI Studio Engine"]
    AI -->|Key Configured| EXT["Gemini / OpenAI Vision API"]
    AI -->|No Key| DET["Deterministic Catalog & Clearance Engine"]
    BP --> MEDIA["Media & Upload Storage"]
    MEDIA -->|Local Mode| PRIV["Private Local Storage"]
    MEDIA -->|Cloud Mode| S3["AWS S3 + Presigned URLs"]
```

---

## 5. Use Case Diagram

```mermaid
flowchart TD
    G["Guest / Customer"] --> UC1["Browse, Search & Filter 10 Furniture Categories"]
    G --> UC2["Run Smart Space Scanner (Confirmed cm Fit)"]
    G --> UC3["Search via My Dream Product"]
    G --> UC4["Use AI Home Stylist & Complete My Room"]
    G --> UC5["Generate Illustrative AI Room Preview"]
    G --> UC6["Manage Cart, Wishlist & Mock Checkout"]
    C["Registered Customer"] --> UC7["Manage Profile, Orders & Saved Design History"]
    C --> UC8["Subscribe / Cancel Free & Premium Membership"]
    A["Admin User"] --> UC9["Create, Edit, Delete Furniture & Update Stock/Orders"]
```

---

## 6. Database Schema Diagram

```mermaid
erDiagram
    USERS ||--o{ ORDERS : places
    USERS ||--o{ MEMBERSHIPS : subscribes
    USERS ||--o{ SAVED_DESIGNS : owns
    USERS ||--o{ AI_PREVIEW_HISTORY : generates
    CATEGORIES ||--o{ PRODUCTS : contains
    ORDERS ||--|{ ORDER_ITEMS : includes
    CARTS ||--|{ CART_ITEMS : holds
    PRODUCTS ||--o{ CART_ITEMS : referenced_by
    PRODUCTS ||--o{ WISHLIST_ITEMS : saved_in
    PRODUCTS ||--o{ ORDER_ITEMS : ordered_as
```

---

## 7. AWS Cloud Architecture Diagram

```mermaid
flowchart TB
    Internet["HTTPS Users"] --> ALB["Application Load Balancer (ACM TLS)"]
    ALB --> ASG["Auto Scaling Group (EC2: Nginx + Gunicorn)"]
    ASG -->|IAM Role| DDB["Amazon DynamoDB (7 Tables)"]
    ASG -->|IAM Role| S3PUB["S3 Public Catalog Bucket + CloudFront"]
    ASG -->|IAM Role| S3PRIV["S3 Private Uploads (SSE-AES256 + Presigned URLs)"]
    ASG -->|Async Invoke| LAM["AWS Lambda (room_processor.py)"]
    ASG -->|Order Emails| SES["Amazon SES"]
    ASG -->|JSON Logs| CW["Amazon CloudWatch Logs"]
```

---

## 8. Module Descriptions

| Module | Responsibility | Key Files |
| :--- | :--- | :--- |
| **App Core & Security** | App factory, CSRF enforcement, RBAC decorators, HTTP security headers | `app/__init__.py`, `app/config.py`, `app/security.py` |
| **Database & Repositories** | Relational SQLite schema, non-destructive migrations, 30 sample products, CRUD repositories | `app/db.py`, `app/repositories.py` |
| **Marketplace & Admin** | Homepage, 10-category shop filters, product detail, role-restricted admin manager | `app/products/routes.py`, `app/admin/routes.py` |
| **Auth, Cart & Orders** | Password hashing, profile/password management, stock-checked cart, mock checkout & stock decrement | `app/auth/routes.py`, `app/cart/routes.py`, `app/orders/routes.py` |
| **AI Room Studio** | Smart Space Scanner, My Dream Product, AI Home Stylist, AI Room Preview, Complete My Room, Image validation | `app/ai/*.py` |
| **AWS Integration** | DynamoDB schemas, S3 private/public storage, Lambda async hook, SES emailer, CloudWatch logging | `app/aws/*.py`, `deploy/**` |

---

## 9. Testing Report

All automated tests were executed using Python `unittest` (`python -m unittest discover -s tests -v`) across an isolated temporary SQLite database and private upload directory:

| Test Suite | Coverage | Result |
| :--- | :--- | :--- |
| `tests/test_app.py` | Public routes, 10 categories, 30 furniture items, search & multi-filter queries, CSRF rejection/acceptance, cart totals, mock checkout stock decrement, Free/Premium membership lifecycle, profile updates | **5 Passed** |
| `tests/test_ai_features.py` | Smart Space Scanner confirmed fit & clearance math, My Dream Product no-fake-exact-match guard, AI Home Stylist + Save Design, AI Room Preview composite & disclaimer, Complete My Room bundle & Add Collection to Cart | **5 Passed** |
| `tests/test_admin_and_security.py` | Admin RBAC (403 for customers, CRUD for admins), upload extension & magic-byte validation, private upload & preview IDOR isolation (403 for other users), security headers, responsive CSS breakpoints | **3 Passed** |

**Total Automated Tests:** 13 passed, 0 failed.

---

## 10. Results

The resulting FurnishFusion platform runs locally with zero external dependencies beyond Python, Flask, Werkzeug, and python-dotenv, while offering complete REST APIs, interactive responsive templates across desktop/tablet/mobile viewports, and ready-to-deploy AWS configuration artifacts.

---

## 11. Future Enhancements

1. Connect live `GEMINI_API_KEY` or `OPENAI_API_KEY` in production for multi-modal room lighting and silhouette extraction.
2. Add WebGL / AR room measurement capture on supported mobile browsers (while retaining confirmed-dimension overrides).
3. Implement full `boto3` CRUD implementations inside `DynamoDBRepositoryProvider` for multi-region cloud scale.
4. Integrate a real PCI-compliant payment gateway (e.g., Stripe) when transitioning beyond mock demonstration mode.

---

## 12. Conclusion

FurnishFusion demonstrates how modern e-commerce, transparent AI assistance, strict data-privacy controls, and cloud-ready software engineering can be combined into a cohesive, trustworthy furniture marketplace.
