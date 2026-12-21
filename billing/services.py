from decimal import ROUND_HALF_UP, Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from inventory.models import StockMovement
from products.models import Product
from .models import Customer, Invoice, InvoiceItem, clean_phone, phone_validator

def round2(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def _link_customer(data):
    """A bill with a phone number belongs to that customer; the customer record is created on first use.
    Bills without a phone stay walk-in. Changes `data` in place."""
    phone = clean_phone(data.pop("customer_phone", ""))
    if phone:
        try:
            phone_validator(phone)
        except DjangoValidationError as exc:
            raise ValidationError({"customer_phone": exc.messages[0]})
        name = (data.get("customer_name") or "").strip()
        customer, _ = Customer.objects.get_or_create(phone=phone, defaults={"name": name or phone})
        data["customer"] = customer
    customer = data.get("customer")
    if customer and not (data.get("customer_name") or "").strip():
        data["customer_name"] = customer.name


@transaction.atomic
def create_invoice(user, items, **data):
    _link_customer(data)
    wanted = {}
    for item in items:  # merge repeated products
        wanted[item["product"]] = wanted.get(item["product"], 0) + item["quantity"]
    # Lock rows (in id order, to avoid deadlocks) until the bill is saved
    products = {p.id: p for p in Product.objects.select_for_update().filter(id__in=wanted).order_by("id")}
    for pid, qty in wanted.items():
        product = products.get(pid)
        if not product:
            raise ValidationError({"items": f"Product {pid} does not exist."})
        if qty > product.stock:
            raise ValidationError({"items": f"Only {product.stock} of {product.name} in stock."})

    invoice = Invoice.objects.create(created_by=user, **data)
    subtotal = Decimal("0")
    lines = []
    for pid, qty in wanted.items():
        product = products[pid]
        line = product.selling_price * qty
        subtotal += line
        lines.append((product, qty, line))
    discount_amount = round2(subtotal * invoice.discount_percent / 100)
    gst_amount = Decimal("0")
    # distribute discount proportionally by line, then apply per-product GST (discount then GST)
    remaining_discount = discount_amount
    for index, (product, qty, line) in enumerate(lines):
        if subtotal > 0 and index < len(lines) - 1:
            line_discount = round2(discount_amount * line / subtotal)
            remaining_discount -= line_discount
        else:
            line_discount = remaining_discount
        taxable = line - line_discount
        line_gst = round2(taxable * product.gst_percent / 100)
        gst_amount += line_gst
        InvoiceItem.objects.create(invoice=invoice, product=product, product_name=product.name,
                                   quantity=qty, price=product.selling_price,
                                   purchase_price=product.purchase_price, gst_percent=product.gst_percent,
                                   gst_amount=line_gst, line_total=line)
        product.stock -= qty
        product.save(update_fields=["stock"])
        StockMovement.objects.create(product=product, change=-qty, reason="SALE", user=user, note=f"Sale {invoice.id}")

    invoice.subtotal = subtotal
    invoice.discount_amount = discount_amount
    invoice.gst_amount = gst_amount
    invoice.total = (subtotal - discount_amount) + gst_amount
    invoice.number = f"INV-{invoice.id:06d}"
    # keep a summary gst_percent for display (effective)
    taxable_total = subtotal - discount_amount
    invoice.gst_percent = round2((gst_amount / taxable_total) * 100) if taxable_total > 0 else Decimal("0")
    invoice.save()
    # update sale movement notes with number
    StockMovement.objects.filter(user=user, reason="SALE", note=f"Sale {invoice.id}").update(note=f"Sale {invoice.number}")
    return invoice

def profit_by_product(invoices):
    """Per-product revenue/cost/profit for the given invoices. Revenue is net of the invoice discount
    (GST is tax collected for the government, so it is not revenue)."""
    buckets = {}
    rows = InvoiceItem.objects.filter(invoice__in=invoices).values_list(
        "product_name", "quantity", "purchase_price", "line_total", "invoice__discount_percent")
    for name, qty, purchase, line, discount_percent in rows:
        revenue = line - round2(line * discount_percent / 100)
        b = buckets.setdefault(name, {"product": name, "quantity": 0, "revenue": Decimal("0"),
                                      "cost": Decimal("0"), "profit": Decimal("0")})
        b["quantity"] += qty
        b["revenue"] += revenue
        b["cost"] += purchase * qty
        b["profit"] = b["revenue"] - b["cost"]
    return sorted(buckets.values(), key=lambda x: x["profit"], reverse=True)

@transaction.atomic
def cancel_invoice(user, invoice, reason=""):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status == Invoice.STATUS_CANCELLED:
        raise ValidationError({"detail": "Invoice is already cancelled."})
    items = list(invoice.items.select_related("product"))
    products = {p.id: p for p in Product.objects.select_for_update().filter(id__in=[i.product_id for i in items]).order_by("id")}
    for item in items:
        product = products[item.product_id]
        product.stock += item.quantity
        product.save(update_fields=["stock"])
        StockMovement.objects.create(product=product, change=item.quantity, reason="RETURN", user=user,
                                     note=f"Return for {invoice.number}")
    invoice.status = Invoice.STATUS_CANCELLED
    invoice.cancelled_by = user
    invoice.cancelled_at = timezone.now()
    invoice.cancel_reason = (reason or "")[:200]
    invoice.save(update_fields=["status", "cancelled_by", "cancelled_at", "cancel_reason"])
    return invoice
