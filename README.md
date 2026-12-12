# Anvay — Online Plant Nursery & Gardening Services Platform

Anvay is a full-stack Django web application connecting **Customers**, **Gardeners (Nurseries)**, and **Platform Admins** with BCrypt-secured role authentication, Razorpay test-mode checkout (with interactive UPI/Card/Net Banking simulator fallback), PDF/HTML receipts & invoices, real-time order tracking, and a hybrid rule + database + plant-photo AI Chatbot.

## Tech Stack
- **Backend:** Python 3.x, Django 5.1.2, Django ORM, SQLite (`db.sqlite3`)
- **Security:** `bcrypt` password hashing for `Admin`, `Gardener`, and `Customer`
- **Frontend:** HTML5, CSS3, Bootstrap 5.3, Bootstrap Icons, Chart.js, Vanilla JavaScript
- **Payments & Docs:** Razorpay Test Mode + Interactive Fallback Modal, ReportLab PDF Receipts & Tax Invoices
- **Media:** Pillow-backed `MEDIA_ROOT` for product images (`media/products/`) and chatbot plant photo uploads (`media/chatbot_uploads/`)

## Setup & Run Instructions

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Apply database migrations**
   ```bash
   python manage.py migrate
   ```

3. **Seed initial data**
   ```bash
   python manage.py seed_anvay
   ```

4. **Configure Razorpay Test Mode (Optional — Interactive Simulator Works Without Keys)**
   - Sign in to the [Razorpay Dashboard](https://dashboard.razorpay.com/) and switch the top toggle to **Test Mode**.
   - Go to **Account & Settings -> API Keys -> Generate Test Key** to get your `Key Id` (`rzp_test_...`) and `Key Secret`.
   - Copy `.env.example` to `.env` in the project root and paste your keys:
     ```env
     RAZORPAY_KEY_ID=rzp_test_your_key_id_here
     RAZORPAY_KEY_SECRET=your_key_secret_here
     ```
   - Restart `python manage.py runserver`. Anvay automatically switches from the built-in interactive simulator modal to the official **Razorpay Checkout SDK** (`razorpay` Python SDK + `checkout.js`), verifying payment signatures with HMAC-SHA256, syncing payment method details (`UPI`, `Card`, `NetBanking`), and executing live refunds via Razorpay's Refunds API.
   - If `.env` is omitted or keys are blank, Anvay runs the interactive Razorpay Test-Mode Simulator supporting UPI (`success@razorpay`), Card, and Net Banking.

5. **Run the development server**
   ```bash
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000/` in your browser.

## Default Seeded Accounts
| Role | Login ID | Password |
| :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` |
| **Gardener 1** | `gardener1` | `gard123` |
| **Gardener 2** | `gardener2` | `gard123` |
| **Customer 1** | `cust1` | `cust123` |
| **Customer 2** | `cust2` | `cust123` |

## Modules Overview
- `profile_app`: Public botanical landing page, role-based registration/login/profile editing (including dynamic `login_id` updates), and Admin user CRUD & verification.
- `product_app`: Approved catalog search/filtering, Gardener product CRUD & live stock updates, and Admin approval queue.
- `order_app`: Session-backed shopping cart, stock-validated order placement with unique `ANV-XXXXXX` tracking numbers, order cancellation with stock restoration, Gardener fulfillment updates, and Admin order reports.
- `payment_app`: Razorpay test-mode & interactive simulated checkout (UPI/Card/Net Banking), Admin refunds, and printable/PDF Receipts & Tax Invoices.
- `chatbot_app`: Floating widget & full-page AI Plant Care Assistant combining `AIChatbot` keyword rules, live order/stock lookups, and Pillow foliage color diagnostics, plus Admin rule CRUD and Gardener tip contributions.

## Cloud Hosting (Backend: Render + Frontend: Vercel)

### Step 1 — Push Project to GitHub
```bash
git init
git add .
git commit -m "Initial Anvay deployment config"
# Create a GitHub repository and push main branch
```

### Step 2 — Deploy Django Backend on Render
1. Sign in to [Render](https://dashboard.render.com/) and click **New → Blueprint** (or **Web Service**).
2. Connect your GitHub repository — Render automatically detects `render.yaml` and `build.sh`.
3. Set optional environment variables (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `GOOGLE_MAPS_API_KEY`) in Render's Environment tab (or configure Razorpay keys later in **Admin → Razorpay**).
4. Once deployed, copy your Render backend URL (for example `https://anvay-backend.onrender.com`) and verify `https://anvay-backend.onrender.com/healthz/` returns `{"status": "ok"}`.

### Step 3 — Deploy Frontend Edge Proxy on Vercel
1. If your Render URL differs from `https://anvay-backend.onrender.com`, update the `destination` URL inside `vercel.json`.
2. Import the same GitHub repository in [Vercel](https://vercel.com/new) (Framework Preset: **Other**), or run `vercel --prod`.
3. Your live Vercel URL (`https://your-anvay.vercel.app`) will serve as the public frontend while routing backend requests, CSRF/HTTPS headers, Razorpay callbacks, and media to Render.
