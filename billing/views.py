import csv
import datetime
from decimal import Decimal
from django.db.models import F, ProtectedError, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import AdminWriteOrReadOnly
from inventory.models import StockMovement
from products.models import Product
from .models import Customer, Invoice, InvoiceItem, clean_phone
from .services import profit_by_product
from .serializers import CancelInvoiceSerializer, CustomerSerializer, InvoiceSerializer

class CustomerViewSet(viewsets.ModelViewSet):
    """Anyone logged in can add or fix a customer while billing; only an admin can delete one."""
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer

    def get_permissions(self):
        if self.action == "destroy":
            return [AdminWriteOrReadOnly()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = super().get_queryset()
        if s := self.request.query_params.get("search"):
            qs = qs.filter(Q(name__icontains=s) | Q(phone__icontains=clean_phone(s) or s))
        return qs

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError({"detail": "Cannot delete: this customer has bills."})

class InvoiceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                     mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Invoice.objects.prefetch_related("items").select_related("customer", "created_by")
    serializer_class = InvoiceSerializer

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        if s := p.get("search"):
            qs = qs.filter(number__icontains=s)
        if status := p.get("status"):
            qs = qs.filter(status=status)
        for key, lookup in [("date_from", "gte"), ("date_to", "lte")]:
            if value := p.get(key):
                day = serializers.DateField().run_validation(value)
                qs = qs.filter(**{f"created_at__date__{lookup}": day})
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def get_permissions(self):
        # Same rule as the web screens: anyone logged in can bill, only an admin can cancel.
        if self.action == "cancel":
            return [AdminWriteOrReadOnly()]
        return super().get_permissions()

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        invoice = self.get_object()
        serializer = CancelInvoiceSerializer(data=request.data, context={"request": request, "invoice": invoice})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(InvoiceSerializer(invoice).data)

def _active_invoices():
    return Invoice.objects.filter(status=Invoice.STATUS_ACTIVE)

def _date_range(request):
    p = request.query_params
    qs = _active_invoices()
    if v := p.get("date_from"):
        qs = qs.filter(created_at__date__gte=serializers.DateField().run_validation(v))
    if v := p.get("date_to"):
        qs = qs.filter(created_at__date__lte=serializers.DateField().run_validation(v))
    return qs

def _csv_response(filename, headers, rows):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return response

@api_view(["GET"])
def dashboard(request):
    today = _active_invoices().filter(created_at__date=timezone.localdate())
    low = Product.objects.filter(stock__lte=F("min_stock"))
    return Response({
        "total_products": Product.objects.count(),
        "total_stock": Product.objects.aggregate(n=Sum("stock"))["n"] or 0,
        "todays_sales": today.aggregate(n=Sum("total"))["n"] or 0,
        "total_invoices": Invoice.objects.count(),
        "low_stock": list(low.values("id", "name", "stock", "min_stock")),
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def report_daily_sales(request):
    qs = _date_range(request)
    # group by local date string for sqlite/mysql simplicity
    # manual grouping for portability
    buckets = {}
    for created_at, total in qs.values_list("created_at", "total"):
        day = timezone.localtime(created_at).date().isoformat()
        b = buckets.setdefault(day, {"date": day, "bills": 0, "total": Decimal("0")})
        b["bills"] += 1
        b["total"] += total
    data = sorted(buckets.values(), key=lambda x: x["date"])
    if request.query_params.get("export") == "csv":
        return _csv_response("daily-sales.csv", ["date", "bills", "total"], [[d["date"], d["bills"], f'{d["total"]:.2f}'] for d in data])
    return Response(data)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def report_monthly_sales(request):
    qs = _date_range(request)
    year = request.query_params.get("year")
    if year and year.isdigit():
        qs = qs.filter(created_at__year=int(year))
    buckets = {}
    for created_at, total in qs.values_list("created_at", "total"):
        local = timezone.localtime(created_at)
        key = f"{local.year}-{local.month:02d}"
        b = buckets.setdefault(key, {"month": key, "bills": 0, "total": Decimal("0")})
        b["bills"] += 1
        b["total"] += total
    data = sorted(buckets.values(), key=lambda x: x["month"])
    if request.query_params.get("export") == "csv":
        return _csv_response("monthly-sales.csv", ["month", "bills", "total"], [[d["month"], d["bills"], f'{d["total"]:.2f}'] for d in data])
    return Response(data)

@api_view(["GET"])
@permission_classes([IsAdminUser])  # shows cost prices and margins
def report_profit_by_product(request):
    data = profit_by_product(_date_range(request))
    if request.query_params.get("export") == "csv":
        return _csv_response("profit-by-product.csv", ["product", "quantity", "revenue", "cost", "profit"],
                             [[d["product"], d["quantity"], f'{d["revenue"]:.2f}', f'{d["cost"]:.2f}', f'{d["profit"]:.2f}'] for d in data])
    return Response(data)

@api_view(["GET"])
@permission_classes([IsAdminUser])  # shows cost prices
def report_stock_valuation(request):
    products = Product.objects.all().order_by("name")
    data = []
    total = Decimal("0")
    for p in products:
        value = p.purchase_price * p.stock
        total += value
        data.append({"product": p.name, "sku": p.sku, "stock": p.stock, "purchase_price": p.purchase_price, "value": value})
    payload = {"items": data, "total_value": total}
    if request.query_params.get("export") == "csv":
        rows = [[d["product"], d["sku"], d["stock"], f'{d["purchase_price"]:.2f}', f'{d["value"]:.2f}'] for d in data]
        rows.append(["TOTAL", "", "", "", f"{total:.2f}"])
        return _csv_response("stock-valuation.csv", ["product", "sku", "stock", "purchase_price", "value"], rows)
    return Response(payload)
