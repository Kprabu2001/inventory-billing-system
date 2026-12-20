from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from billing.models import Invoice
from categories.models import Category
from inventory.models import StockMovement
from products.models import Product
from suppliers.models import Supplier


class WebScreensTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", password="pw", is_staff=True, is_superuser=True)
        cls.staff = User.objects.create_user("staff", password="pw")
        cls.category = Category.objects.create(name="Grocery")
        cls.supplier = Supplier.objects.create(name="Sample Traders", phone="9000000000")
        cls.rice = Product.objects.create(name="Rice 5kg", sku="R5", category=cls.category,
                                          purchase_price=280, selling_price=340, stock=10)
        cls.sugar = Product.objects.create(name="Sugar 1kg", sku="S1", category=cls.category,
                                           purchase_price=40, selling_price=48, stock=3)

    def test_pages_require_login(self):
        for name in ["dashboard", "product_list", "category_list", "supplier_list", "stock_list",
                     "bill_create", "invoice_list"]:
            response = self.client.get(reverse(f"web:{name}"))
            self.assertRedirects(response, f"{reverse('web:login')}?next={reverse(f'web:{name}')}")

    def test_login_and_every_screen_renders(self):
        self.assertTrue(self.client.login(username="admin", password="pw"))
        for name in ["dashboard", "product_list", "product_create", "category_list", "category_create",
                     "supplier_list", "supplier_create", "stock_list", "stock_add", "bill_create", "invoice_list"]:
            self.assertEqual(self.client.get(reverse(f"web:{name}")).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("web:product_edit", args=[self.rice.pk])).status_code, 200)

    def test_staff_cannot_write_catalog_or_stock(self):
        self.client.login(username="staff", password="pw")
        self.assertEqual(self.client.get(reverse("web:product_list")).status_code, 200)
        for url in [reverse("web:product_create"), reverse("web:stock_add"), reverse("web:category_create")]:
            self.assertRedirects(self.client.get(url), reverse("web:dashboard"))
        self.client.post(reverse("web:category_create"), {"name": "Nope"})
        self.assertFalse(Category.objects.filter(name="Nope").exists())

    def test_admin_creates_product_with_blank_barcode(self):
        self.client.login(username="admin", password="pw")
        data = {"name": "Oil", "sku": "O1", "barcode": "", "category": self.category.pk,
                "purchase_price": "120", "selling_price": "145", "min_stock": "5"}
        self.assertRedirects(self.client.post(reverse("web:product_create"), data), reverse("web:product_list"))
        self.assertIsNone(Product.objects.get(sku="O1").barcode)
        # a second product without barcode must not clash on the unique barcode column
        data.update(name="Salt", sku="S2")
        self.client.post(reverse("web:product_create"), data)
        self.assertTrue(Product.objects.filter(sku="S2").exists())

    def test_add_stock_updates_stock_and_history(self):
        self.client.login(username="admin", password="pw")
        self.client.post(reverse("web:stock_add"), {"product": self.sugar.pk, "quantity": 20,
                                                    "supplier": self.supplier.pk, "note": "weekly"})
        self.sugar.refresh_from_db()
        self.assertEqual(self.sugar.stock, 23)
        move = StockMovement.objects.get()
        self.assertEqual((move.change, move.reason, move.user), (20, "PURCHASE", self.admin))

    def test_bill_creates_invoice_and_reduces_stock(self):
        self.client.login(username="staff", password="pw")
        Product.objects.filter(pk__in=[self.rice.pk, self.sugar.pk]).update(gst_percent=Decimal("18.00"))
        response = self.client.post(reverse("web:bill_create"), {
            "customer_name": "Asha", "discount_percent": "5", "payment_mode": "CASH",
            "product": [self.rice.pk, self.sugar.pk], "quantity": ["2", "1"]})
        invoice = Invoice.objects.get()
        self.assertRedirects(response, reverse("web:invoice_detail", args=[invoice.pk]))
        self.assertEqual(invoice.subtotal, Decimal("728.00"))
        self.assertEqual(invoice.total, Decimal("816.09"))  # 728 - 36.40 = 691.60, + per-item GST 124.49
        self.rice.refresh_from_db()
        self.assertEqual(self.rice.stock, 8)
        self.assertContains(self.client.get(reverse("web:invoice_detail", args=[invoice.pk])), invoice.number)

    def test_bill_with_too_much_quantity_shows_error_and_changes_nothing(self):
        self.client.login(username="staff", password="pw")
        response = self.client.post(reverse("web:bill_create"), {
            "discount_percent": "0", "gst_percent": "0", "product": [self.sugar.pk], "quantity": ["9"]})
        self.assertContains(response, "Only 3 of Sugar 1kg in stock.")
        self.assertEqual(Invoice.objects.count(), 0)
        self.sugar.refresh_from_db()
        self.assertEqual(self.sugar.stock, 3)

    def test_bill_without_items_is_rejected(self):
        self.client.login(username="staff", password="pw")
        response = self.client.post(reverse("web:bill_create"), {"discount_percent": "0", "gst_percent": "0",
                                                                 "product": [""], "quantity": [""]})
        self.assertContains(response, "Add at least one product")

    def test_used_category_cannot_be_deleted(self):
        self.client.login(username="admin", password="pw")
        response = self.client.post(reverse("web:category_delete", args=[self.category.pk]), follow=True)
        self.assertContains(response, "other records use it")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_product_filters_and_invoice_filters(self):
        self.client.login(username="admin", password="pw")
        self.assertContains(self.client.get(reverse("web:product_list"), {"low_stock": "1"}), "Sugar 1kg")
        self.assertNotContains(self.client.get(reverse("web:product_list"), {"low_stock": "1"}), "Rice 5kg")
        self.assertEqual(self.client.get(reverse("web:invoice_list"), {"date_from": "garbage"}).status_code, 200)


class PriceAndProfitTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin2", password="pw", is_staff=True, is_superuser=True)
        cls.category = Category.objects.create(name="Misc")

    def test_form_rejects_selling_below_purchase(self):
        self.client.login(username="admin2", password="pw")
        data = {"name": "Bad", "sku": "B1", "barcode": "", "category": self.category.pk,
                "purchase_price": "100", "selling_price": "50", "min_stock": "5"}
        response = self.client.post(reverse("web:product_create"), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Product.objects.filter(sku="B1").exists())

    def test_api_rejects_selling_below_purchase(self):
        from rest_framework.test import APIClient
        api = APIClient()
        api.force_authenticate(self.admin)
        response = api.post("/api/products/", {"name": "Bad", "sku": "B2", "category": self.category.pk,
                                                "purchase_price": "100", "selling_price": "50"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("selling_price", response.data)

    def test_invoice_item_keeps_purchase_price(self):
        from billing.services import create_invoice
        product = Product.objects.create(name="Oil", sku="O9", category=self.category,
                                         purchase_price=120, selling_price=145, stock=10)
        invoice = create_invoice(self.admin, [{"product": product.id, "quantity": 2}],
                                 discount_percent=Decimal("0"), gst_percent=Decimal("0"))
        Product.objects.filter(pk=product.pk).update(purchase_price=999)  # later price change
        self.assertEqual(invoice.items.get().purchase_price, Decimal("120"))
