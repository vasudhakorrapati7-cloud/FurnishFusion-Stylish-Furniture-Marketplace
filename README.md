# FurnishFusion — AI-Powered Furniture Marketplace

**"Imagine It. Match It. Fit It. Furnish It."**

FurnishFusion is a full-stack, responsive, AI-powered furniture marketplace built with **Python, Flask, REST APIs, SQLite, HTML5, CSS3, and JavaScript**, with production deployment artifacts for **AWS EC2, S3, DynamoDB, Lambda, SES, IAM, CloudWatch, Application Load Balancer (ALB), and Auto Scaling Group (ASG)**.

> **Strictly Furniture:** FurnishFusion exclusively curates furniture across **10 categories** (Sofas, Beds, Wardrobes, Dining Tables, Chairs, Coffee Tables, Study Tables, Cabinets, Bookshelves, and Shelves). Appliances and electronics are never included. All seeded items are clearly labelled as **sample products with demo INR (₹) pricing**.

---

## Objectives

1. Combine online furniture shopping with dimension-verified room fitting and interior styling.
2. Prevent costly furniture sizing errors by anchoring fit calculations on confirmed user measurements.
3. Provide honest AI integration that explicitly states when external AI Vision API keys are unconfigured rather than fabricating AI results.
4. Keep local development 100% functional using SQLite and private local storage while maintaining a clean migration path to AWS cloud services.

---

## Key Features

- **Login-First Authentication & Security (`/login`, `/register`, `/forgot-password`, `/account`)**: Visitors authenticate first before accessing the homepage, marketplace, AI studio tools, cart, wishlist, or checkout. Includes `Werkzeug` password hashing, HTTP-only sessions, CSRF protection on all mutating forms and JSON APIs, Show/Hide password toggles, and customer/admin role separation.
- **Homepage & Modern UI (`/`)**: Editorial furniture showcase in Indian Rupees (`₹`), search bar, 10 furniture categories, Trending & Featured collections, wood grain craftsmanship gallery, AI tool promotions, Complete My Room showcase, Free vs Premium membership highlights, and customer testimonials.
- **Furniture Marketplace (`/shop`, `/product/<slug>`, `/api/products`)**: Search, category filter, min/max INR price filter, wood/material & colour filters, style filter, sorting, real stock availability (`In Stock`, `Limited Stock`, `Out of Stock` with disabled cart buttons at zero stock), and clickable/swipeable 3-slide product galleries (`Product View`, `Wood & Material Finish`, and `Dimensions & Details`).
- **Ratings Breakdown & Customer Reviews**: Dynamic 5-star to 1-star rating breakdowns with percentage bars, distinct per-product review distributions, `Verified Purchase` badges for verified delivered orders vs clearly labelled `Sample Demo Review` entries, customer review submission, helpful/not-helpful voting, and sorting (`Most Recent`, `Most Helpful`, `Highest Rated`).
- **Admin Catalog & Order Management (`/admin/`)**: Role-restricted admin dashboard to create, edit, and delete furniture products, quick-update prices and stock, and update order statuses.
- **Shopping Cart & Sandbox Checkout (`/cart`, `/checkout`, `/orders/history`)**: Live cart calculations in `₹`, automatic Premium discount (`12%`) and shipping (`₹0` Premium vs `₹1,999` Free), 12% GST computation, shipping address validation, duplicate-order idempotency protection, simulated sandbox payment flow (`approved` / `declined`, no real card collection), atomic stock decrement, and order tracking.
- **Smart Space Scanner (`/smart-space-scanner`, `/api/smart-space-scanner`)**: Private room photo upload + confirmed width, height, and depth comparison against real catalog dimensions with clearance breakdown (`Comfortable Fit`, `Exact Fit`, `Tight Fit`, `Exceeds Space`).
- **My Dream Product (`/dream-product`)**: Reference photo upload + optional brand/model/category/budget/colour/material comparison. Reports an exact match only when supported by verifiable brand + model evidence.
- **AI Home Stylist (`/ai-home-stylist`)**: Curates catalog furniture based on room photo, room type, style, colour preference, categories, and budget, with combined cost tracking and Save Design.
- **AI Room Preview (`/ai-room-preview`)**: Preserves the user's uploaded room photo while generating a private illustrative composite preview with placement choice, explicitly labelled as an illustrative concept rather than proof of physical fit.
- **Complete My Room (`/complete-my-room`)**: Coordinates Bedroom, Living Room, Dining Room, and Study Room suites under room dimensions and budget, with per-slot piece replacement and one-click Add Collection to Cart.
- **Free & Premium Membership (`/membership`)**: Configurable demo INR pricing (`MEMBERSHIP_PREMIUM_MONTHLY=999`, `MEMBERSHIP_PREMIUM_ANNUAL=8999`), monthly/annual billing, mock subscription payment, start/expiry dates, cancellation, and unrestricted access to essential dimensions and safety info for Free users.
- **Wishlist & Design History (`/wishlist`, `/designs`)**: Private user-scoped wishlist, saved designs, and saved room previews with strict ownership verification and delete controls.

---

## Technology Stack

- **Frontend**: HTML5, CSS3 (responsive desktop, tablet, and mobile layouts), Vanilla JavaScript (CSRF-aware `fetch`, swipeable product galleries, review sorting/voting, dynamic checkout calculation, toast notifications).
- **Backend**: Python 3.12, Flask 3.1.0, REST APIs, Werkzeug Security.
- **Database**: SQLite with non-destructive versioned migrations (`schema_migrations`, seeded with **155 furniture products** across 10 categories and **460 sample demo reviews**) + AWS DynamoDB adapter routing (`STORAGE_BACKEND=dynamodb`, `app/aws/dynamodb_service.py`).
- **Cloud Preparation**: AWS EC2 (Gunicorn + Nginx), S3 (public assets + private encrypted uploads), DynamoDB, Lambda, SES, IAM least-privilege policies, CloudWatch structured JSON logging, ALB, and Auto Scaling Group.

---

## Installation & Local Development Setup

1. **Clone the repository and enter the project folder**:
   ```bash
   git clone <your-repository-url>
   cd furnishfusion
   ```
2. **Create and activate a virtual environment**:
   - **Windows (PowerShell)**:
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     pip install -r requirements.txt
     ```
   - **macOS / Linux**:
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     pip install -r requirements.txt
     ```
3. **Configure environment variables (optional for local mode)**:
   Copy `.env.example` to `.env` and set a strong `SECRET_KEY` (and optional `GEMINI_API_KEY` or `OPENAI_API_KEY`).
4. **Run the Flask application**:
   ```bash
   python run.py
   ```
   Open `http://127.0.0.1:5000` in your browser. It opens on the Login-First page (`/login`). Note that `127.0.0.1:5000` is a local development address only, not a public website link (see [docs/aws-deployment.md](docs/aws-deployment.md) for hosting on AWS).

### Demo Accounts (Sample Data — Local Demo Only)
Quick-fill demo sign-in options and sample accounts are seeded in `app/db.py` (`demo@furnishfusion.com` customer and `admin@furnishfusion.com` admin) strictly for local testing and evaluation. **Change or disable all seeded demo accounts before deploying to a live public environment.**

---

## Database Configuration

- By default, `STORAGE_BACKEND=sqlite` persists local data in `instance/furnishfusion.db` (ignored from Git via `.gitignore`).
- Tables (`users`, `categories`, `products`, `product_reviews`, `review_votes`, `carts`, `cart_items`, `orders`, `order_items`, `memberships`, `wishlist_items`, `uploaded_files`, `saved_designs`, `ai_preview_history`, `newsletter_subscribers`, `schema_migrations`) are created and migrated non-destructively on startup in `app/db.py`.
- For AWS DynamoDB, set `STORAGE_BACKEND=dynamodb` (`app/repositories.py` routes product lookups, users, cart additions, and order creation to `DynamoDBRepositoryProvider` in `app/aws/dynamodb_service.py`).

---

## AI API Configuration

- Set `GEMINI_API_KEY` (with optional `GEMINI_MODEL=gemini-2.5-flash`) **or** `OPENAI_API_KEY` (with optional `OPENAI_MODEL=gpt-4o-mini`) in `.env`.
- If no key is configured, FurnishFusion **honestly displays an unconfigured-API notice** and uses deterministic catalog matching, confirmed-dimension clearance calculations, pixel-tone comparison, and local illustrative SVG composite previews.

---

## Environment Variables

See [`.env.example`](.env.example) for the complete template:
- `FLASK_ENV`, `SECRET_KEY`, `CSRF_ENABLED`, `SESSION_COOKIE_SECURE`, `MAX_UPLOAD_BYTES`
- `STORAGE_BACKEND` (`sqlite` | `dynamodb`), `MEDIA_BACKEND` (`local` | `s3`)
- `SQLITE_DB_PATH`, `PRIVATE_UPLOAD_DIR`
- `MEMBERSHIP_PREMIUM_MONTHLY` (`999`), `MEMBERSHIP_PREMIUM_ANNUAL` (`8999`)
- `AI_PROVIDER`, `GEMINI_API_KEY`, `OPENAI_API_KEY`
- `AWS_REGION`, `DYNAMODB_*_TABLE`, `S3_BUCKET_NAME`, `S3_PRIVATE_BUCKET_NAME`, `S3_CDN_DOMAIN`, `LAMBDA_ROOM_PROCESSOR_ARN`, `SES_SENDER_EMAIL`, `CLOUDWATCH_LOG_GROUP`

---

## Testing Instructions

Run the full automated unit and integration test suite:
```bash
python -m unittest discover -s tests -v
```

---

## AWS Setup & Deployment Instructions

Deployment manifests and scripts are located under `deploy/` and documented in [docs/aws-deployment.md](docs/aws-deployment.md):
- Production dependency manifest for EC2: `deploy/requirements-prod.txt`
- Gunicorn & systemd service: `deploy/ec2/gunicorn.conf.py`, `deploy/ec2/furnishfusion.service`
- Nginx reverse proxy & ALB `/health` endpoint: `deploy/ec2/nginx-furnishfusion.conf`
- Least-privilege IAM policies: `deploy/iam/ec2-instance-policy.json`, `deploy/iam/lambda-execution-policy.json`
- Lambda processor: `deploy/lambda/room_processor.py`
- CloudFormation template (VPC, ALB, ASG, EC2, S3, DynamoDB, CloudWatch, IAM): `deploy/cloudformation/furnishfusion-aws.yaml`

> **Local vs. Public URL:** `http://127.0.0.1:5000` is local to your machine. To host FurnishFusion on a public HTTPS domain, follow [docs/aws-deployment.md](docs/aws-deployment.md) (deploying AWS EC2/ALB infrastructure incurs AWS billing charges).

---

## Known Limitations & Honest Notes

1. **External AI & AWS Offline by Default**: Without `GEMINI_API_KEY`/`OPENAI_API_KEY` or live AWS credentials, external vision analysis, S3 presigned URLs, Lambda async invocations, and SES email delivery run in documented local fallback mode.
2. **Illustrative Room Previews**: Without an external generative image-editing model, AI Room Preview generates a clean SVG composite preserving your uploaded room photograph; it is explicitly marked as an illustrative concept and not proof of exact perspective or physical fit.
3. **Sandbox Checkout & Payments**: Checkout and Premium membership billing are simulated sandbox flows (`approved` / `declined`) and intentionally never collect real payment card credentials.
4. **Local PNG/JPEG Analysis**: Pure-Python PNG header/pixel inspection handles uncompressed/filter-0 PNGs directly, while JPEG/WebP uploads use client-side browser `<canvas>` RGB tone sampling (with metadata/specification fallback when scripted without JS or when external AI Vision keys are unset).
