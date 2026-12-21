
from decimal import Decimal
from django.contrib.auth.models import User
from rest_framework.test import APITestCase
from categories.models import Category
from products.models import Product
from inventory.models import StockMovement
from billing.models import Invoice


class ApiBillingTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="pw", is_staff=True)
        self.staff = User.objects.create_user("staff", password="pw")
        self.cat = Category.objects.create(name="Grocery")
        self.rice = Product.objects.create(name="Rice", sku="R1", category=self.cat, purchase_price=Decimal("50.00"),
                                           selling_price=Decimal("100.00"), gst_percent=Decimal("5.00"), stock=10)
        self.oil = Product.objects.create(name="Oil", sku="O1", category=self.cat, purchase_price=Decimal("80.00"),
                                          selling_price=Decimal("120.00"), gst_percent=Decimal("12.00"), stock=5)

    def auth(self, user):
        self.client.force_authenticate(user=user)

    def test_create_invoice_happy_path_and_rounding(self):
        self.auth(self.staff)
        # subtotal 100*2 + 120*1 = 320; discount 10% => 32.00; taxable 288.00 distributed proportionally
        # rice line 200 gets discount 20.00 => taxable 180.00 gst5%=9.00; oil line 120 gets discount 12.00 => taxable 108.00 gst12%=12.96
        payload = {"discount_percent": "10.00", "payment_mode": "CASH", "items": [
            {"product": self.rice.id, "quantity": 2},
            {"product": self.oil.id, "quantity": 1},
        ]}
        res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(res.status_code, 201)
        inv = Invoice.objects.get(pk=res.data["id"])
        self.assertEqual(inv.subtotal, Decimal("320.00"))
        self.assertEqual(inv.discount_amount, Decimal("32.00"))
        self.assertEqual(inv.gst_amount, Decimal("21.96"))
        self.assertEqual(inv.total, Decimal("309.96"))
        self.rice.refresh_from_db(); self.oil.refresh_from_db()
        self.assertEqual(self.rice.stock, 8)
        self.assertEqual(self.oil.stock, 4)
        self.assertTrue(StockMovement.objects.filter(product=self.rice, reason="SALE", change=-2).exists())

    def test_overselling_rejected_and_no_side_effects(self):
        self.auth(self.staff)
        payload = {"discount_percent": "0", "items": [{"product": self.oil.id, "quantity": 99}]}
        res = self.client.post("/api/invoices/", payload, format="json")
        self.assertEqual(res.status_code, 400)
        self.oil.refresh_from_db()
        self.assertEqual(self.oil.stock, 5)
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertFalse(StockMovement.objects.filter(reason="SALE").exists())

    def test_permissions_staff_vs_admin(self):
        # anon blocked
        res = self.client.get("/api/products/")
        self.assertEqual(res.status_code, 401)

        # staff can read products but cannot create
        self.auth(self.staff)
        self.assertEqual(self.client.get("/api/products/").status_code, 200)
        res = self.client.post("/api/products/", {"name": "X", "sku": "X1", "category": self.cat.id,
                                                  "purchase_price": "1", "selling_price": "2", "gst_percent": "0"}, format="json")
        self.assertEqual(res.status_code, 403)

        # admin can create product
        self.auth(self.admin)
        res = self.client.post("/api/products/", {"name": "X", "sku": "X1", "category": self.cat.id,
                                                  "purchase_price": "1", "selling_price": "2", "gst_percent": "0"}, format="json")
        self.assertEqual(res.status_code, 201)

    def test_cancel_invoice_restores_stock(self):
        self.auth(self.staff)
        res = self.client.post("/api/invoices/", {"discount_percent": "0", "items": [{"product": self.rice.id, "quantity": 2}]}, format="json")
        self.assertEqual(res.status_code, 201)
        inv_id = res.data["id"]
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 8)

        # cancel
        self.auth(self.staff)  # staff may not cancel
        self.assertEqual(self.client.post(f"/api/invoices/{inv_id}/cancel/", {"reason": "x"}, format="json").status_code, 403)
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 8)
        self.auth(self.admin)
        cancel = self.client.post(f"/api/invoices/{inv_id}/cancel/", {"reason": "mistake"}, format="json")
        self.assertEqual(cancel.status_code, 200)
        inv = Invoice.objects.get(pk=inv_id)
        self.assertEqual(inv.status, "CANCELLED")
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 10)
        self.assertTrue(StockMovement.objects.filter(product=self.rice, reason="RETURN", change=2).exists())

        # double cancel
        cancel2 = self.client.post(f"/api/invoices/{inv_id}/cancel/", {"reason": "again"}, format="json")
        self.assertEqual(cancel2.status_code, 400)

    def test_stock_adjustment_validation(self):
        self.auth(self.admin)
        # purchase ok
        res = self.client.post("/api/stock-movements/", {"product": self.rice.id, "change": 5, "reason": "PURCHASE", "note": ""}, format="json")
        self.assertEqual(res.status_code, 201)
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 15)
        # damage adjustment negative
        res = self.client.post("/api/stock-movements/", {"product": self.rice.id, "change": -3, "reason": "ADJUSTMENT", "note": "damaged"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 12)
        # cannot go negative
        res = self.client.post("/api/stock-movements/", {"product": self.rice.id, "change": -999, "reason": "ADJUSTMENT", "note": "count"}, format="json")
        self.assertEqual(res.status_code, 400)
        # note required
        res = self.client.post("/api/stock-movements/", {"product": self.rice.id, "change": -1, "reason": "ADJUSTMENT", "note": ""}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_reports_profit_uses_snapshot(self):
        self.auth(self.staff)
        self.client.post("/api/invoices/", {"discount_percent": "0", "items": [{"product": self.rice.id, "quantity": 2}]}, format="json")
        # change purchase price after sale
        Product.objects.filter(pk=self.rice.id).update(purchase_price=Decimal("999.00"))
        self.auth(self.admin)
        res = self.client.get("/api/reports/profit-by-product/")
        self.assertEqual(res.status_code, 200)
        row = [r for r in res.data if r["product"] == "Rice"][0]
        # revenue 200, cost based on snapshot 50*2=100, profit 100
        self.assertEqual(Decimal(row["profit"]), Decimal("100.00"))


    def test_cost_data_is_admin_only_and_profit_counts_discount(self):
        self.auth(self.staff)
        self.client.post("/api/invoices/", {"discount_percent": "10", "items": [{"product": self.rice.id, "quantity": 2}]}, format="json")
        for url in ["/api/reports/profit-by-product/", "/api/reports/stock-valuation/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.get("/api/reports/daily-sales/").status_code, 200)
        self.assertNotIn("purchase_price", self.client.get("/api/products/").data["results"][0])
        self.auth(self.admin)
        self.assertIn("purchase_price", self.client.get("/api/products/").data["results"][0])
        row = [r for r in self.client.get("/api/reports/profit-by-product/").data if r["product"] == "Rice"][0]
        # revenue 200 - 10% discount = 180, cost 100 -> profit 80 (not 100)
        self.assertEqual(Decimal(row["revenue"]), Decimal("180.00"))
        self.assertEqual(Decimal(row["profit"]), Decimal("80.00"))


class CustomerApiTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="pw", is_staff=True)
        self.staff = User.objects.create_user("staff", password="pw")
        cat = Category.objects.create(name="Grocery")
        self.rice = Product.objects.create(name="Rice", sku="R1", category=cat, purchase_price=Decimal("50.00"),
                                           selling_price=Decimal("100.00"), stock=10)

    def test_staff_can_add_a_customer_and_the_phone_is_cleaned(self):
        self.client.force_authenticate(self.staff)
        response = self.client.post("/api/customers/", {"name": "Asha", "phone": "98765 43210"}, format="json")
        self.assertEqual((response.status_code, response.data["phone"]), (201, "9876543210"))
        self.assertEqual(self.client.post("/api/customers/", {"name": "X", "phone": "98765-43210"}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/customers/", {"name": "X", "phone": "123"}, format="json").status_code, 400)

    def test_phone_on_an_api_bill_creates_and_reuses_the_customer(self):
        self.client.force_authenticate(self.staff)
        body = {"items": [{"product": self.rice.id, "quantity": 1}], "customer_phone": "98765 43210"}
        first = self.client.post("/api/invoices/", {**body, "customer_name": "Asha"}, format="json")
        second = self.client.post("/api/invoices/", body, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["customer"], second.data["customer"])
        self.assertEqual(second.data["customer_name"], "Asha")
        bad = self.client.post("/api/invoices/", {**body, "customer_phone": "12"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(Invoice.objects.count(), 2)

    def test_only_admin_deletes_and_never_a_customer_with_bills(self):
        self.client.force_authenticate(self.staff)
        body = {"items": [{"product": self.rice.id, "quantity": 1}], "customer_phone": "9876543210"}
        used = self.client.post("/api/invoices/", body, format="json").data["customer"]
        free = self.client.post("/api/customers/", {"name": "Ravi", "phone": "9123456789"}, format="json").data["id"]
        self.assertEqual(self.client.delete(f"/api/customers/{free}/").status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/customers/{used}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/customers/{free}/").status_code, 204)
