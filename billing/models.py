import re

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

phone_validator = RegexValidator(r"^\+?\d{10,15}$", "Enter a valid phone number (10 to 15 digits).")


def clean_phone(value):
    """Removes spaces, dashes and brackets so 98765 43210 and 9876543210 are the same customer."""
    return re.sub(r"[\s\-()]", "", value or "")

def money(**kw):
    return models.DecimalField(max_digits=12, decimal_places=2, **kw)

class Customer(models.Model):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True, validators=[phone_validator])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

class Invoice(models.Model):
    STATUS_ACTIVE = "ACTIVE"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [(STATUS_ACTIVE, "Active"), (STATUS_CANCELLED, "Cancelled")]
    PAYMENT_CASH = "CASH"
    PAYMENT_UPI = "UPI"
    PAYMENT_CARD = "CARD"
    PAYMENT_CHOICES = [(PAYMENT_CASH, "Cash"), (PAYMENT_UPI, "UPI"), (PAYMENT_CARD, "Card")]

    number = models.CharField(max_length=20, unique=True, null=True)
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices")
    customer_name = models.CharField(max_length=150, blank=True)
    payment_mode = models.CharField(max_length=10, choices=PAYMENT_CHOICES, default=PAYMENT_CASH)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    discount_percent = money(default=0)
    gst_percent = money(default=0)
    subtotal = money(default=0)
    discount_amount = money(default=0)
    gst_amount = money(default=0)
    total = money(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices_created")
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices_cancelled")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT)
    product_name = models.CharField(max_length=150)  # kept as sold
    quantity = models.PositiveIntegerField()
    price = money()
    purchase_price = money(default=0)  # cost at the time of sale, for profit reports
    gst_percent = money(default=0)
    gst_amount = money(default=0)
    line_total = money()
