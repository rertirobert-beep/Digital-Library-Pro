# LIBRORA Enterprise — Digital & Physical Academic Library Platform

LIBRORA Enterprise is a full-stack academic and digital library platform built with **Django 5**, **PDF.js**, **Chart.js**, and a custom dual-theme Academic SaaS design system.

## Modular Architecture (11 Django Apps)

| App | Responsibility |
| --- | --- |
| `apps/core` | Health check, context processor, audit `ActivityLog`, `LibrarySetting`, `seed_librora` command, query template tags |
| `apps/accounts` | Custom `User` model (`STUDENT`, `LIBRARIAN`, `ADMIN`), auth, profile & avatar upload, `@role_required` & `RoleRequiredMixin` |
| `apps/catalog` | Categories, Authors, Books, Reviews, multi-field DB search, filters, sorting, pagination |
| `apps/reader` | Protected `FileResponse` PDF streaming, PDF.js canvas + text-layer reader, `ReadingProgress`, `ReadingSession` |
| `apps/annotations` | Owner-scoped Bookmarks, private Notes, and color-coded text Highlights with search |
| `apps/bookshelf` | Personal shelves (`Favorites`, `Reading`, `Completed`, `Want to Read`, `Recently Opened`) & Custom Collections |
| `apps/circulation` | Physical `BookCopy` inventory, atomic (`transaction.atomic` + `select_for_update`) Reservations & Borrowings |
| `apps/notifications` | Persistent DB Notification Center & reusable `create_notification` service |
| `apps/dashboard` | Personalized Home Dashboard, Librarian Operations Workspace (CRUD & Circulation), Admin Console (Users, Logs, Settings) |
| `apps/recommendations` | Pure Python + Django ORM weighted recommendation engine with cold-start fallback |
| `apps/analytics` | Student Reading Analytics & Staff/Admin System Analytics powered by live DB queries and Chart.js (`json_script`) |

## Tech Stack & Security Highlights

- **Backend**: Python 3.14, Django 5.2, `dj-database-url` (PostgreSQL or SQLite dev), WhiteNoise, Pillow, ReportLab
- **Frontend**: Custom Dark Navy / Clean Light CSS design system (`librora.css`), Inter font, Lucide icons, PDF.js `3.11.174`, Chart.js `4.4.3`
- **Security**:
  - Server-side RBAC (`@role_required`) returning HTTP 403 on unauthorized workspaces
  - Protected `@login_required` PDF streaming (`X-Content-Type-Options: nosniff`, `SAMEORIGIN`)
  - Strict `user=request.user` ownership enforcement on all annotations, collections, and notifications (IDOR protection)
  - Upload validation for cover images (extension + 5 MB) and PDFs (`.pdf`, 25 MB, and `%PDF-` magic-byte header verification)
  - Atomic concurrency control (`transaction.atomic()` + `select_for_update()`) on physical copy reservations, loans, and returns
  - Admin self-demotion and self-deactivation protection
  - Safe `json_script` serialization for all Chart.js datasets

## Quick Start

```bash
cd librora_enterprise

# 1. Activate virtual environment
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Seed demo accounts, 12 books, generated covers, PDFs, and sample activity (idempotent)
python manage.py seed_librora

# 4b. (Optional) Fetch real original book covers from Open Library / Google Books API
python manage.py fetch_real_covers --force

# 5. Run the automated test suite
python manage.py test --verbosity=2

# 6. Start the development server
python manage.py runserver 8000
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser.

## Demo Accounts

| Role | Username | Password | Access Scope |
| --- | --- | --- | --- |
| **Student** | `student` | `Student123!` | Home, Catalog, PDF Reader, Bookshelf, My Loans, My Notes, Reading Analytics, Notifications |
| **Librarian** | `librarian` | `Librarian123!` | All Student features + Books CRUD, Physical Copies, Circulation Desk, Taxonomy, Reviews, System Analytics |
| **Administrator** | `admin` | `Admin123!` | Full platform access + Users & Roles, Activity Logs, Library Settings, Django Admin |
