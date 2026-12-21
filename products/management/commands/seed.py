import datetime
import os
import random
import time
import zlib
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from billing.models import Customer, Invoice
from billing.services import cancel_invoice, create_invoice
from categories.models import Category
from inventory.models import StockMovement
from products.models import Product
from suppliers.models import Supplier

SUPPLIERS = [
    ("Sharma Wholesale Traders", "9810012345", "orders@sharmawholesale.in", "Sadar Bazaar, Delhi 110006"),
    ("Gupta Agro Foods", "9811023456", "sales@guptaagro.in", "APMC Market, Vashi, Navi Mumbai 400703"),
    ("Amul Dairy Distributor", "9820034567", "dist@amuldairy.in", "Dairy Road, Anand, Gujarat 388001"),
    ("Hindustan Consumer Supplies", "9830045678", "bulk@hcsupplies.in", "Park Street, Kolkata 700016"),
    ("Bharat Beverages Agency", "9840056789", "agency@bharatbev.in", "Mount Road, Chennai 600002"),
    ("Krishna Snacks & Biscuits", "9850067890", "krishna.snacks@gmail.com", "Gandhi Nagar, Jaipur 302015"),
    ("Patel Stationery House", "9860078901", "patelstationery@gmail.com", "Ashram Road, Ahmedabad 380009"),
    ("CleanCare Distributors", "9870089012", "orders@cleancare.in", "MG Road, Bengaluru 560001"),
]

# category: [(name, sku, buy, sell, opening stock, alert level, supplier index)]
CATALOG = {
    "Rice, Flour & Grains": [
        ("India Gate Basmati Rice 5 kg", "GR001", 560, 640, 40, 10, 1),
        ("Daawat Rozana Basmati 1 kg", "GR002", 95, 112, 60, 15, 1),
        ("Sona Masoori Rice 25 kg", "GR003", 1280, 1450, 12, 4, 1),
        ("Aashirvaad Whole Wheat Atta 5 kg", "GR004", 235, 268, 50, 12, 0),
        ("Pillsbury Chakki Atta 10 kg", "GR005", 430, 485, 25, 8, 0),
        ("Toor Dal 1 kg", "GR006", 140, 168, 45, 12, 1),
        ("Moong Dal 1 kg", "GR007", 118, 142, 40, 10, 1),
        ("Chana Dal 1 kg", "GR008", 88, 108, 40, 10, 1),
        ("Besan 500 g", "GR009", 48, 60, 35, 10, 0),
        ("Poha Thick 500 g", "GR010", 34, 45, 30, 8, 0),
    ],
    "Oil, Ghee & Spices": [
        ("Fortune Sunlite Sunflower Oil 1 L", "OS001", 128, 149, 60, 15, 0),
        ("Fortune Kachi Ghani Mustard Oil 1 L", "OS002", 150, 172, 36, 10, 0),
        ("Saffola Gold Oil 1 L", "OS003", 168, 195, 30, 8, 0),
        ("Amul Pure Ghee 500 ml", "OS004", 285, 325, 30, 8, 2),
        ("Tata Salt 1 kg", "OS005", 22, 28, 80, 20, 0),
        ("Everest Turmeric Powder 200 g", "OS006", 48, 62, 40, 10, 5),
        ("Everest Red Chilli Powder 200 g", "OS007", 70, 88, 40, 10, 5),
        ("MDH Garam Masala 100 g", "OS008", 68, 85, 35, 8, 5),
        ("Catch Jeera Whole 100 g", "OS009", 44, 58, 30, 8, 5),
        ("Tata Sugar 1 kg", "OS010", 41, 50, 3, 20, 0),
    ],
    "Dairy & Eggs": [
        ("Amul Taaza Milk 1 L", "DA001", 52, 56, 40, 15, 2),
        ("Amul Gold Full Cream Milk 500 ml", "DA002", 32, 36, 40, 12, 2),
        ("Amul Butter 100 g", "DA003", 54, 60, 36, 10, 2),
        ("Amul Cheese Slices 200 g", "DA004", 118, 135, 24, 6, 2),
        ("Mother Dairy Curd 400 g", "DA005", 32, 38, 30, 10, 2),
        ("Amul Paneer 200 g", "DA006", 72, 85, 20, 6, 2),
        ("Farm Fresh Eggs (tray of 30)", "DA007", 165, 195, 14, 4, 1),
    ],
    "Snacks & Biscuits": [
        ("Parle-G Biscuits 800 g", "SN001", 62, 75, 50, 12, 5),
        ("Britannia Good Day Cashew 200 g", "SN002", 34, 42, 45, 12, 5),
        ("Britannia Marie Gold 250 g", "SN003", 30, 38, 45, 12, 5),
        ("Oreo Vanilla Creme 120 g", "SN004", 28, 35, 40, 10, 5),
        ("Lay's Classic Salted 52 g", "SN005", 16, 20, 60, 15, 5),
        ("Kurkure Masala Munch 90 g", "SN006", 16, 20, 60, 15, 5),
        ("Haldiram's Bhujia Sev 400 g", "SN007", 98, 120, 24, 6, 5),
        ("Maggi 2-Minute Noodles 280 g", "SN008", 54, 66, 60, 15, 3),
        ("Dairy Milk Chocolate 52 g", "SN009", 42, 50, 50, 12, 5),
        ("Kissan Mixed Fruit Jam 500 g", "SN010", 128, 150, 18, 5, 3),
    ],
    "Beverages": [
        ("Tata Tea Gold 500 g", "BV001", 262, 305, 30, 8, 4),
        ("Red Label Tea 500 g", "BV002", 218, 252, 30, 8, 4),
        ("Nescafe Classic Coffee 100 g", "BV003", 295, 340, 20, 6, 4),
        ("Bru Instant Coffee 50 g", "BV004", 132, 155, 20, 6, 4),
        ("Coca-Cola 2 L", "BV005", 82, 95, 40, 12, 4),
        ("Pepsi 750 ml", "BV006", 34, 40, 48, 12, 4),
        ("Real Fruit Juice Mixed 1 L", "BV007", 92, 110, 24, 6, 4),
        ("Bisleri Mineral Water 1 L", "BV008", 15, 20, 96, 24, 4),
        ("Horlicks Classic Malt 500 g", "BV009", 245, 280, 20, 5, 3),
        ("Bournvita Health Drink 500 g", "BV010", 232, 265, 4, 6, 3),
    ],
    "Personal Care": [
        ("Dove Soap 100 g (pack of 3)", "PC001", 135, 165, 30, 8, 3),
        ("Lux Soft Touch Soap 100 g", "PC002", 32, 40, 50, 12, 3),
        ("Colgate Strong Teeth 200 g", "PC003", 98, 118, 40, 10, 3),
        ("Pepsodent Toothbrush Medium", "PC004", 28, 38, 40, 10, 3),
        ("Clinic Plus Shampoo 340 ml", "PC005", 168, 199, 24, 6, 3),
        ("Head & Shoulders Shampoo 180 ml", "PC006", 142, 170, 24, 6, 3),
        ("Parachute Coconut Oil 500 ml", "PC007", 188, 215, 30, 8, 0),
        ("Nivea Soft Cream 100 ml", "PC008", 125, 150, 16, 5, 3),
        ("Gillette Guard Razor", "PC009", 28, 38, 2, 8, 3),
    ],
    "Cleaning & Household": [
        ("Surf Excel Easy Wash 1 kg", "HH001", 118, 140, 40, 10, 7),
        ("Ariel Matic Front Load 1 kg", "HH002", 285, 330, 16, 5, 7),
        ("Vim Dishwash Gel 500 ml", "HH003", 88, 105, 30, 8, 7),
        ("Harpic Toilet Cleaner 500 ml", "HH004", 82, 98, 30, 8, 7),
        ("Lizol Floor Cleaner 975 ml", "HH005", 172, 199, 20, 6, 7),
        ("Colin Glass Cleaner 500 ml", "HH006", 82, 96, 18, 5, 7),
        ("Good Knight Mosquito Refill", "HH007", 62, 75, 36, 10, 7),
        ("Scotch-Brite Scrub Pad (pack of 3)", "HH008", 38, 50, 40, 10, 7),
        ("Garbage Bags Medium (30 pcs)", "HH009", 68, 85, 25, 8, 7),
    ],
    "Stationery": [
        ("Classmate Notebook 172 pages", "ST001", 38, 52, 60, 15, 6),
        ("Cello Gripper Ball Pen (pack of 10)", "ST002", 62, 80, 40, 10, 6),
        ("Apsara Platinum Pencils (pack of 10)", "ST003", 42, 55, 40, 10, 6),
        ("Fevicol MR 100 g", "ST004", 32, 42, 30, 8, 6),
        ("A4 Copier Paper 500 sheets", "ST005", 290, 345, 15, 5, 6),
        ("Camlin Geometry Box", "ST006", 78, 99, 20, 6, 6),
    ],
    "Fruits & Vegetables": [
        ("Onion 1 kg", "FV001", 24, 34, 120, 30, 1),
        ("Potato 1 kg", "FV002", 22, 30, 120, 30, 1),
        ("Tomato 1 kg", "FV003", 26, 38, 60, 20, 1),
        ("Banana (dozen)", "FV004", 36, 50, 40, 12, 1),
        ("Apple Shimla 1 kg", "FV005", 120, 150, 30, 8, 1),
        ("Lemon (6 pcs)", "FV006", 12, 20, 40, 12, 1),
    ],
}

CUSTOMERS = ["", "", "", "", "", "Ramesh Kumar", "Sunita Verma", "Amit Patel", "Priya Nair", "Mohammed Irfan",
             "Kavita Joshi", "Rajesh Singh", "Anita Desai", "Vikram Mehta", "Lakshmi Iyer", "Suresh Reddy",
             "Neha Kapoor", "Harpreet Kaur", "Deepak Choudhary", "Pooja Bansal", "Sanjay Gupta"]

# GST rate per category (sample data; a few products override it in GST_OVERRIDES)
GST_BY_CATEGORY = {
    "Rice, Flour & Grains": 5, "Oil, Ghee & Spices": 5, "Dairy & Eggs": 5, "Snacks & Biscuits": 12,
    "Beverages": 12, "Personal Care": 18, "Cleaning & Household": 18, "Stationery": 12, "Fruits & Vegetables": 0,
}
GST_OVERRIDES = {"OS005": 0, "DA001": 0, "DA002": 0, "DA005": 0, "DA006": 0, "DA007": 0, "GR009": 0, "GR010": 0,
                 "BV001": 5, "BV002": 5, "BV003": 5, "BV004": 5, "BV008": 18}

# Every named customer gets a (made-up) phone number, so the Customers page has people in it
PHONES = {name: f"98{i:02d}{(i * 7919) % 1000000:06d}" for i, name in enumerate(sorted(set(CUSTOMERS) - {""}), start=10)}
PAYMENT_MODES = ["CASH", "CASH", "UPI", "UPI", "UPI", "CARD"]


class Command(BaseCommand):
    help = "Creates the admin/staff users and realistic sample data (a general store with ~35 days of history)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=36,
                            help="Days of sales history to create (default 36). Use a small number, e.g. 7, for a quick run.")

    def handle(self, *args, **options):
        self.started = time.monotonic()
        with transaction.atomic():  # all or nothing, so a failed run never leaves half-made sample data behind
            self._seed(max(1, options["days"]))

    def log(self, message):
        self.stdout.write(f"[{time.monotonic() - self.started:6.1f}s] {message}")
        self.stdout.flush()

    def _seed(self, days):
        self.log("Connected. Seeding (every database call is a network round trip on a remote DB, so this can take a few minutes)...")
        password = os.environ.get("SEED_PASSWORD")
        if not password:
            raise CommandError("SEED_PASSWORD is not set. Add it to backend/.env (see .env.example) and run again.")
        users = {}
        for name, is_admin in [("admin", True), ("staff", False)]:
            user = User.objects.filter(username=name).first()
            if not user:
                user = User.objects.create_user(name, password=password,
                                                is_staff=is_admin, is_superuser=is_admin)
            users[name] = user

        if Product.objects.exists() and Product.objects.count() > 3:
            self.stdout.write("Sample data already present - nothing to add.")
            return
        rng = random.Random(2026)
        now = timezone.localtime()

        suppliers = [Supplier.objects.get_or_create(name=n, defaults=dict(phone=p, email=e, address=a))[0]
                     for n, p, e, a in SUPPLIERS]

        products, opening = [], []
        for cat_name, rows in CATALOG.items():
            category, _ = Category.objects.get_or_create(name=cat_name)
            for name, sku, buy, sell, stock, alert, sup in rows:
                product, created = Product.objects.get_or_create(sku=sku, defaults=dict(
                    name=name, category=category, purchase_price=buy, selling_price=sell,
                    gst_percent=GST_OVERRIDES.get(sku, GST_BY_CATEGORY[cat_name]),
                    stock=0, min_stock=alert, barcode=f"890{zlib.crc32(sku.encode()) % 10**10:010d}"))
                products.append((product, sup))
                if created:
                    opening.append((product, stock, sup))

        start = now - datetime.timedelta(days=days)

        def at(day_offset, hour=None, minute=None):
            base = (start + datetime.timedelta(days=day_offset)).replace(
                hour=hour if hour is not None else rng.randint(9, 20),
                minute=minute if minute is not None else rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0)
            return min(base, now)

        def purchase(product, qty, supplier, when, note):
            Product.objects.filter(pk=product.pk).update(stock=product.stock + qty)
            product.stock += qty
            m = StockMovement.objects.create(product=product, change=qty, reason="PURCHASE", supplier=supplier,
                                             note=note, user=users["admin"])
            StockMovement.objects.filter(pk=m.pk).update(created_at=when)

        # Opening stock, bought in the first two days.
        for product, qty, sup in opening:
            purchase(product, qty, suppliers[sup], at(rng.choice([0, 1]), rng.randint(9, 12)), "Opening stock")
        by_id = {p.id: p for p, _sup in products}
        first_bill, bill_count = {}, 0
        self.log(f"Catalog ready: {len(products)} products, {len(suppliers)} suppliers. Creating bills...")
        # Fast-moving products sell more often.
        weights = [3 if p.selling_price < 120 else 1 for p, _ in products]

        for day in range(days + 1):
            date = (start + datetime.timedelta(days=day)).date()
            if date > now.date():
                break
            weekend = date.weekday() >= 5
            bills = rng.randint(9, 16) if weekend else rng.randint(5, 11)
            if date == now.date():
                bills = min(bills, 4)
            # Weekly restock on Mondays for anything running low (except a few left low on purpose).
            if date.weekday() == 0 and day > 3:
                for product, sup in products:  # product.stock is tracked in memory, so no query is needed here
                    if product.stock <= product.min_stock * 2 and product.sku not in ("OS010", "BV010", "PC009"):
                        purchase(product, product.min_stock * rng.randint(3, 6), suppliers[sup],
                                 at(day, rng.randint(9, 11)), "Weekly restock")
            for _ in range(bills):
                when = at(day)
                if when.date() == now.date() and when > now:
                    continue
                items, seen = [], set()
                for p, _sup in rng.choices(products, weights=weights, k=rng.randint(1, 6)):
                    if p.id in seen:
                        continue
                    seen.add(p.id)
                    if p.stock <= 0:
                        continue
                    cap = 12 if p.selling_price < 60 else 4
                    items.append({"product": p.id, "quantity": min(rng.randint(1, cap), p.stock)})
                if not items:
                    continue
                customer = rng.choice(CUSTOMERS)
                invoice = create_invoice(
                    users[rng.choice(["admin", "staff", "staff"])], items, customer_name=customer,
                    customer_phone=PHONES.get(customer, ""), payment_mode=rng.choice(PAYMENT_MODES),
                    discount_percent=Decimal(rng.choice([0, 0, 0, 0, 2, 5, 10])))  # GST comes from each product
                for item in items:  # keep the in-memory stock in step with the database
                    by_id[item["product"]].stock -= item["quantity"]
                StockMovement.objects.filter(reason="SALE", note=f"Sale {invoice.number}").update(created_at=when)
                if invoice.customer_id and when < first_bill.get(invoice.customer_id, now):
                    first_bill[invoice.customer_id] = when  # a customer's "since" date is their first bill
                    Customer.objects.filter(pk=invoice.customer_id).update(created_at=when)
                invoice_fields = {"created_at": when}
                # A few older bills were cancelled (wrong bill / customer return), so those screens have data too.
                if date < now.date() and rng.random() < 0.03:
                    cancelled_at = min(when + datetime.timedelta(minutes=rng.randint(5, 90)), now)
                    cancel_invoice(users["admin"], invoice, rng.choice(["Wrong bill", "Customer returned items", "Duplicate bill"]))
                    for item in items:
                        by_id[item["product"]].stock += item["quantity"]
                    invoice_fields["cancelled_at"] = cancelled_at
                    StockMovement.objects.filter(reason="RETURN", note=f"Return for {invoice.number}").update(created_at=cancelled_at)
                Invoice.objects.filter(pk=invoice.pk).update(**invoice_fields)
                bill_count += 1
            self.log(f"Day {day + 1}/{days + 1} ({date}) done - {bill_count} bills so far")

        # A few stock adjustments (damage / expiry / count corrections) so that movement type shows up as well.
        for sku, qty, note in [("DA005", -2, "Expired - past best before date"), ("SN004", -1, "Packet damaged in storage"),
                               ("BV005", -3, "Stock count correction")]:
            product = Product.objects.get(sku=sku)
            qty = -min(-qty, product.stock)
            if qty:
                when = now - datetime.timedelta(days=rng.randint(1, 10))
                Product.objects.filter(pk=product.pk).update(stock=product.stock + qty)
                m = StockMovement.objects.create(product=product, change=qty, reason="ADJUSTMENT", note=note, user=users["admin"])
                StockMovement.objects.filter(pk=m.pk).update(created_at=when)

        self.stdout.write(self.style.SUCCESS(
            f"Sample data ready: {Category.objects.count()} categories, {Supplier.objects.count()} suppliers, "
            f"{Product.objects.count()} products, {Customer.objects.count()} customers, {Invoice.objects.count()} invoices."))