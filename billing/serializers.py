from rest_framework import serializers
from .models import Customer, Invoice, InvoiceItem
from .services import cancel_invoice, create_invoice

class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "name", "phone", "created_at"]
        read_only_fields = ["created_at"]

    def validate_phone(self, value):
        value = (value or "").strip()
        return value or None

class ItemSerializer(serializers.ModelSerializer):
    product = serializers.IntegerField(source="product_id")
    quantity = serializers.IntegerField(min_value=1, max_value=100_000)

    class Meta:
        model = InvoiceItem
        fields = ["product", "product_name", "quantity", "price", "purchase_price", "gst_percent", "gst_amount", "line_total"]
        read_only_fields = ["product_name", "price", "purchase_price", "gst_percent", "gst_amount", "line_total"]

class InvoiceSerializer(serializers.ModelSerializer):
    items = ItemSerializer(many=True, allow_empty=False)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0)
    customer_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    status = serializers.CharField(read_only=True)
    payment_mode = serializers.ChoiceField(choices=Invoice.PAYMENT_CHOICES, default=Invoice.PAYMENT_CASH)

    class Meta:
        model = Invoice
        fields = ["id", "number", "customer", "customer_name", "payment_mode", "status", "discount_percent", "gst_percent",
                  "subtotal", "discount_amount", "gst_amount", "total", "created_by", "cancelled_by", "cancelled_at",
                  "cancel_reason", "created_at", "items"]
        read_only_fields = ["number", "gst_percent", "subtotal", "discount_amount", "gst_amount", "total", "created_by",
                            "cancelled_by", "cancelled_at", "cancel_reason", "created_at"]

    def create(self, data):
        items = [{"product": i["product_id"], "quantity": i["quantity"]} for i in data.pop("items")]
        return create_invoice(data.pop("created_by"), items, **data)

class CancelInvoiceSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=200)

    def save(self, **kwargs):
        return cancel_invoice(self.context["request"].user, self.context["invoice"], self.validated_data.get("reason", ""))
