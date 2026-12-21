import csv
import datetime
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError
from django.http import JsonResponse
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from rest_framework.exceptions import ValidationError as ApiValidationError

from billing.models import Customer, Invoice, InvoiceItem, clean_phone
from billing.services import cancel_invoice, create_invoice, profit_by_product
from categories.models import Category
from inventory.models import StockMovement
from products.models import Product
from suppliers.models import Supplier

from .decorators import admin_required, is_admin
from .forms import (AddStockForm, BillHeaderForm, CategoryForm, CustomerForm, InvoiceFilterForm, ProductForm,
                    StockFilterForm, SupplierForm)

PAGE_SIZE = 20


def paginate(request, queryset):
    """Returns the page plus the query string (without `page`) so filters survive paging."""
    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return page, params.urlencode()


def delete_view(request, model, pk, back, label):
    """Shared confirm-and-delete screen. Records still in use are protected by the database."""
    obj = get_object_or_404(model, pk=pk)
    if request.method == "POST":
        try:
            obj.delete()
            messages.success(request, f"{label} deleted.")
        except ProtectedError:  # other records (products, invoices, ...) still use it
            messages.error(request, f"Cannot delete {obj}: other records use it.")
        return redirect(back)
    return render(request, "web/confirm_delete.html", {"object": obj, "label": label, "back": back})


def form_view(request, form_class, template, title, back, instance=None, saved=""):
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, saved)
        return redirect(back)
    return render(request, template, {"form": form, "title": title, "back": back})


# ---------- Dashboard ----------

@login_required
def dashboard(request):
    today_date = timezone.localdate()
    today_start = timezone.make_aware(datetime.datetime.combine(today_date, datetime.time.min))
    tomorrow = today_start + datetime.timedelta(days=1)
    month_start = today_start.replace(day=1)
    active = Invoice.objects.filter(status=Invoice.STATUS_ACTIVE)
    # Range filters (not __date) so MySQL needs no time-zone tables.
    today = active.filter(created_at__gte=today_start, created_at__lt=tomorrow)
    month = active.filter(created_at__gte=month_start, created_at__lt=tomorrow)

    first_day = today_date - datetime.timedelta(days=13)
    daily = {first_day + datetime.timedelta(days=i): Decimal("0") for i in range(14)}
    since = today_start - datetime.timedelta(days=13)
    for created, total in active.filter(created_at__gte=since).values_list("created_at", "total"):
        day = timezone.localtime(created).date()
        if day in daily:
            daily[day] += total
    chart = {"labels": [d.strftime("%d %b") for d in daily], "values": [float(v) for v in daily.values()]}

    top_products = (InvoiceItem.objects.filter(invoice__status=Invoice.STATUS_ACTIVE,
                                               invoice__created_at__gte=today_start - datetime.timedelta(days=30))
                    .values("product_name").annotate(qty=Sum("quantity"), revenue=Sum("line_total"))
                    .order_by("-revenue")[:5])
    context = {
        "total_products": Product.objects.count(),
        "total_stock": Product.objects.aggregate(n=Sum("stock"))["n"] or 0,
        "stock_value": (Product.objects.aggregate(n=Sum(F("stock") * F("purchase_price")))["n"] or 0)
        if is_admin(request.user) else None,
        "todays_sales": today.aggregate(n=Sum("total"))["n"] or 0,
        "todays_bills": today.count(),
        "month_sales": month.aggregate(n=Sum("total"))["n"] or 0,
        "month_bills": month.count(),
        "chart": chart,
        "top_products": top_products,
        "low_stock": Product.objects.filter(stock__lte=F("min_stock")).select_related("category").order_by("stock"),
        "recent_invoices": Invoice.objects.select_related("created_by")[:6],
    }
    return render(request, "web/dashboard.html", context)


# ---------- Products ----------

@login_required
def product_list(request):
    products = Product.objects.select_related("category")
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    low_stock = request.GET.get("low_stock") == "1"
    if q:
        products = products.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(barcode=q))
    if category.isdigit():
        products = products.filter(category_id=category)
    if low_stock:
        products = products.filter(stock__lte=F("min_stock"))
    page, qs = paginate(request, products)
    return render(request, "web/product_list.html", {
        "page": page, "qs": qs, "q": q, "category": category, "low_stock": low_stock,
        "categories": Category.objects.all()})


@admin_required
def product_create(request):
    return form_view(request, ProductForm, "web/form.html", "New product", "web:product_list",
                     saved="Product added. Use Add stock to record opening stock.")


@admin_required
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    return form_view(request, ProductForm, "web/form.html", f"Edit {product.name}", "web:product_list",
                     instance=product, saved="Product updated.")


@admin_required
def product_delete(request, pk):
    return delete_view(request, Product, pk, "web:product_list", "Product")


# ---------- Categories ----------

@login_required
def category_list(request):
    categories = Category.objects.annotate(product_count=Count("products"))
    return render(request, "web/category_list.html", {"categories": categories})


@admin_required
def category_create(request):
    return form_view(request, CategoryForm, "web/form.html", "New category", "web:category_list",
                     saved="Category added.")


@admin_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    return form_view(request, CategoryForm, "web/form.html", f"Edit {category.name}", "web:category_list",
                     instance=category, saved="Category updated.")


@admin_required
def category_delete(request, pk):
    return delete_view(request, Category, pk, "web:category_list", "Category")


# ---------- Suppliers ----------

@login_required
def supplier_list(request):
    return render(request, "web/supplier_list.html", {"suppliers": Supplier.objects.all()})


@admin_required
def supplier_create(request):
    return form_view(request, SupplierForm, "web/form.html", "New supplier", "web:supplier_list",
                     saved="Supplier added.")


@admin_required
def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    return form_view(request, SupplierForm, "web/form.html", f"Edit {supplier.name}", "web:supplier_list",
                     instance=supplier, saved="Supplier updated.")


@admin_required
def supplier_delete(request, pk):
    return delete_view(request, Supplier, pk, "web:supplier_list", "Supplier")


# ---------- Stock ----------

@login_required
def stock_list(request):
    movements = StockMovement.objects.select_related("product", "supplier", "user")
    filters = StockFilterForm(request.GET or None)
    if filters.is_valid():
        if filters.cleaned_data["product"]:
            movements = movements.filter(product=filters.cleaned_data["product"])
        if filters.cleaned_data["reason"]:
            movements = movements.filter(reason=filters.cleaned_data["reason"])
    page, qs = paginate(request, movements)
    return render(request, "web/stock_list.html", {"page": page, "qs": qs, "filters": filters})


@admin_required
def stock_add(request):
    form = AddStockForm(request.POST or None, initial={"product": request.GET.get("product")})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=data["product"].pk)
            new_stock = product.stock + data["quantity"]
            if new_stock < 0:
                form.add_error("quantity", f"Adjustment would make {product.name} stock negative ({new_stock}).")
            else:
                product.stock = new_stock
                product.save(update_fields=["stock"])
                StockMovement.objects.create(product=product, change=data["quantity"], reason=data["reason"],
                                             supplier=data["supplier"], note=data["note"], user=request.user)
                verb = "Added" if data["quantity"] >= 0 else "Removed"
                messages.success(request, f"{verb} {abs(data['quantity'])} for {product.name}.")
                return redirect("web:stock_list")
    return render(request, "web/form.html", {"form": form, "title": "Stock movement", "back": "web:stock_list",
                                             "submit": "Save movement"})


# ---------- Billing ----------

def parse_bill_rows(post):
    """Reads the product[] / quantity[] pairs from the bill form. Returns (rows, error)."""
    rows, error = [], ""
    for product, quantity in zip(post.getlist("product"), post.getlist("quantity")):
        if not product and not quantity:
            continue  # empty row
        if not (product.isdigit() and quantity.isdigit() and 1 <= int(quantity) <= 100_000):
            error = "Pick a product and enter a quantity between 1 and 100000 on every row."
            continue
        rows.append({"product": int(product), "quantity": int(quantity)})
    if not rows and not error:
        error = "Add at least one product to the bill."
    return rows, error


def api_error_text(exc):
    """Turns a DRF ValidationError from the billing service into one readable sentence."""
    detail = exc.detail
    if isinstance(detail, dict):
        detail = next(iter(detail.values()))
    if isinstance(detail, (list, tuple)):
        detail = detail[0]
    return str(detail)


@login_required
def bill_create(request):
    header = BillHeaderForm(request.POST or None)
    rows, error = [], ""
    if request.method == "POST":
        rows, error = parse_bill_rows(request.POST)
        if header.is_valid() and not error:
            try:
                invoice = create_invoice(request.user, rows, **header.cleaned_data)
            except ApiValidationError as exc:
                error = api_error_text(exc)
            else:
                messages.success(request, f"Invoice {invoice.number} created.")
                return redirect("web:invoice_detail", pk=invoice.pk)
    products = [{"id": p.id, "name": p.name, "sku": p.sku, "barcode": p.barcode or "", "price": str(p.selling_price),
                 "gst": str(p.gst_percent), "stock": p.stock}
                for p in Product.objects.order_by("name")]
    return render(request, "web/bill_form.html", {
        "header": header, "products": products, "rows": rows, "error": error})


@login_required
def invoice_list(request):
    invoices = Invoice.objects.select_related("created_by", "customer")
    filters = InvoiceFilterForm(request.GET or None)
    if filters.is_valid():
        data = filters.cleaned_data
        if data["q"]:
            q = data["q"].strip()
            invoices = invoices.filter(Q(number__icontains=q) | Q(customer_name__icontains=q)
                                       | Q(customer__phone__icontains=clean_phone(q) or q))
        if data["status"]:
            invoices = invoices.filter(status=data["status"])
        if data["date_from"]:
            invoices = invoices.filter(created_at__gte=timezone.make_aware(datetime.datetime.combine(data["date_from"], datetime.time.min)))
        if data["date_to"]:
            invoices = invoices.filter(created_at__lt=timezone.make_aware(datetime.datetime.combine(data["date_to"] + datetime.timedelta(days=1), datetime.time.min)))
    page, qs = paginate(request, invoices)
    return render(request, "web/invoice_list.html", {"page": page, "qs": qs, "filters": filters})


@login_required
def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related("created_by", "cancelled_by", "customer").prefetch_related("items"), pk=pk)
    return render(request, "web/invoice_detail.html", {"invoice": invoice})


@admin_required
def invoice_cancel(request, pk):
    invoice = get_object_or_404(Invoice.objects.prefetch_related("items"), pk=pk)
    if request.method == "POST":
        reason = (request.POST.get("reason") or "").strip()
        try:
            cancel_invoice(request.user, invoice, reason)
        except ApiValidationError as exc:
            messages.error(request, api_error_text(exc))
        else:
            messages.success(request, f"Invoice {invoice.number} cancelled and stock restored.")
        return redirect("web:invoice_detail", pk=pk)
    return render(request, "web/confirm_cancel.html", {"invoice": invoice})


# ---------- Customers ----------

@login_required
def customer_list(request):
    q = request.GET.get("q", "").strip()
    active = Q(invoices__status="ACTIVE")  # cancelled bills do not count
    customers = Customer.objects.annotate(invoice_count=Count("invoices", filter=active),
                                          total_spent=Sum("invoices__total", filter=active)).order_by("name")
    if q:
        customers = customers.filter(Q(name__icontains=q) | Q(phone__icontains=clean_phone(q) or q))
    return render(request, "web/customer_list.html", {"customers": customers, "q": q})


@login_required  # billing staff add customers while billing, so every logged-in user can
def customer_create(request):
    return form_view(request, CustomerForm, "web/form.html", "New customer", "web:customer_list", saved="Customer added.")


@login_required
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    return form_view(request, CustomerForm, "web/form.html", f"Edit {customer.name}", "web:customer_list",
                     instance=customer, saved="Customer updated.")


@login_required
def customer_lookup(request):
    """Used by the bill screen: finds a customer by phone number."""
    customer = Customer.objects.filter(phone=clean_phone(request.GET.get("phone", ""))).first()
    return JsonResponse({"found": bool(customer), "name": customer.name if customer else ""})


@admin_required
def customer_delete(request, pk):
    return delete_view(request, Customer, pk, "web:customer_list", "Customer")


# ---------- Reports ----------

def _report_rows(kind, date_from=None, date_to=None):
    qs = Invoice.objects.filter(status=Invoice.STATUS_ACTIVE)
    if date_from:
        qs = qs.filter(created_at__gte=timezone.make_aware(datetime.datetime.combine(date_from, datetime.time.min)))
    if date_to:
        qs = qs.filter(created_at__lt=timezone.make_aware(datetime.datetime.combine(date_to + datetime.timedelta(days=1), datetime.time.min)))
    if kind == "daily":
        buckets = {}
        for created_at, total in qs.values_list("created_at", "total"):
            day = timezone.localtime(created_at).date()
            b = buckets.setdefault(day, {"label": day.isoformat(), "bills": 0, "total": Decimal("0")})
            b["bills"] += 1
            b["total"] += total
        return sorted(buckets.values(), key=lambda x: x["label"])
    if kind == "monthly":
        buckets = {}
        for created_at, total in qs.values_list("created_at", "total"):
            local = timezone.localtime(created_at)
            key = f"{local.year}-{local.month:02d}"
            b = buckets.setdefault(key, {"label": key, "bills": 0, "total": Decimal("0")})
            b["bills"] += 1
            b["total"] += total
        return sorted(buckets.values(), key=lambda x: x["label"])
    if kind == "profit":
        return profit_by_product(qs)
    return []


@login_required
def reports(request):
    kind = request.GET.get("kind", "daily")
    allowed = ("daily", "monthly", "profit", "valuation") if is_admin(request.user) else ("daily", "monthly")
    if kind not in allowed:  # profit and valuation show cost prices: admin only
        kind = "daily"
    df = request.GET.get("date_from") or ""
    dt = request.GET.get("date_to") or ""
    date_from = date_to = None
    for val, name in [(df, "date_from"), (dt, "date_to")]:
        if val:
            try:
                parsed = datetime.date.fromisoformat(val)
                if name == "date_from":
                    date_from = parsed
                else:
                    date_to = parsed
            except ValueError:
                pass
    rows = _report_rows(kind, date_from, date_to)
    valuation_rows = []
    valuation_total = Decimal("0")
    if kind == "valuation":
        for p in Product.objects.order_by("name"):
            value = p.purchase_price * p.stock
            valuation_total += value
            valuation_rows.append({"product": p.name, "sku": p.sku, "stock": p.stock, "purchase_price": p.purchase_price, "value": value})

    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{kind}-report.csv"'
        writer = csv.writer(response)
        if kind in ("daily", "monthly"):
            writer.writerow([kind, "bills", "total"])
            for r in rows:
                writer.writerow([r["label"], r["bills"], f"{r['total']:.2f}"])
        elif kind == "profit":
            writer.writerow(["product", "quantity", "revenue", "cost", "profit"])
            for r in rows:
                writer.writerow([r["product"], r["quantity"], f"{r['revenue']:.2f}", f"{r['cost']:.2f}", f"{r['profit']:.2f}"])
        else:
            writer.writerow(["product", "sku", "stock", "purchase_price", "value"])
            for r in valuation_rows:
                writer.writerow([r["product"], r["sku"], r["stock"], f"{r['purchase_price']:.2f}", f"{r['value']:.2f}"])
            writer.writerow(["TOTAL", "", "", "", f"{valuation_total:.2f}"])
        return response

    total = sum((r["total"] for r in rows), Decimal("0")) if kind in ("daily", "monthly") else sum((r["profit"] for r in rows), Decimal("0"))
    return render(request, "web/reports.html", {"kind": kind, "rows": rows, "date_from": df, "date_to": dt,
                                                "total": total, "valuation_rows": valuation_rows, "valuation_total": valuation_total,
                                                "is_admin": is_admin(request.user)})
