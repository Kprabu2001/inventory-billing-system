# Inventory & Billing System (backend + web screens)

## Setup
1. Install Python 3.10+ and MySQL 8+ (InnoDB), then create the database: `mysql -u root -p -e "CREATE DATABASE inventory CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"`
2. In `backend/`:
       python -m venv venv
       source venv/bin/activate        # Windows: venv\Scripts\activate
       pip install -r requirements.txt   # mysqlclient needs MySQL client libs on Linux: sudo apt install default-libmysqlclient-dev build-essential pkg-config
       cp .env.example .env            # set SECRET_KEY, DB_PASSWORD, SEED_PASSWORD (DEBUG=True is for local use only)
       python manage.py migrate
       python manage.py seed           # users "admin" and "staff", password = SEED_PASSWORD
       python manage.py runserver

## Web screens (Django templates + Bootstrap)
After `runserver`, open http://localhost:8000/ and log in with `admin` or `staff` (password = SEED_PASSWORD).

| Screen | URL | Who |
|---|---|---|
| Dashboard (sales today, low stock, recent invoices) | `/` | everyone |
| Products (search, category, low-stock filter) | `/products/` | everyone views; admin adds, edits, deletes |
| Categories, Suppliers | `/categories/`, `/suppliers/` | everyone views; admin manages |
| Stock history and Add stock | `/stock/`, `/stock/add/` | everyone views; admin adds stock |
| New bill (live totals) | `/billing/new/` | everyone |
| Invoices (search by number/date) and printable invoice | `/invoices/`, `/invoices/<id>/` | everyone |

The screens use session login and the same rules as the API (admin = `is_staff`). Bills go through
`billing.services.create_invoice`, so stock checks and totals are identical to the API.
Bootstrap and Bootstrap Icons load from the jsDelivr CDN, so the browser needs internet access.
Run the screen tests with `python manage.py test web`.

## Test in Postman (base URL http://localhost:8000/api)
- POST `auth/login/` {"username":"admin","password":"..."}; send `Authorization: Bearer <access>` afterwards
- POST `auth/logout/` {"refresh":"..."}
- GET `dashboard/`, `products/?search=rice`, `products/?category=1`, `products/?low_stock=1`
- POST `stock-movements/` {"product":2,"change":20,"supplier":1} (admin only)
- POST `invoices/` {"discount_percent":5,"gst_percent":18,"items":[{"product":1,"quantity":2}]}
- GET `invoices/?number=INV&date=YYYY-MM-DD`

New products start with 0 stock; add stock through `stock-movements/` so there is a history.
