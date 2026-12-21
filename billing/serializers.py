from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from .models import Customer, Invoice, InvoiceItem, clean_phone, phone_validator
from .services import cancel_invoice, create_invoice

class PhoneField(serializers.CharField):
    """Cleans the number first (98765 43210 -> 9876543210), then the validators run on the clean value."""
    def to_internal_value(self, data):
        return clean_phone(super().to_internal_value(data))


class CustomerSerializer(serializers.ModelSerializer):
    phone = PhoneField(max_length=20, required=False, allow_blank=True, allow_null=True,
                       validators=[phone_validator, UniqueValidator(queryset=Customer.objects.all())])

    class Meta:
        model = Customer
        fields = ["id", "name", "phone", "created_at"]
        read_only_fields = ["created_at"]

    def validate_phone(self, value):
        return value or None  # no phone is stored as NULL, so several customers can have none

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
    customer_phone = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=20,
                                           help_text="Finds (or creates) the customer with this phone number.")
    status = serializers.CharField(read_only=True)
    payment_mode = serializers.ChoiceField(choices=Invoice.PAYMENT_CHOICES, default=Invoice.PAYMENT_CASH)

    class Meta:
        model = Invoice
        fields = ["id", "number", "customer", "customer_name", "customer_phone", "payment_mode", "status", "discount_percent", "gst_percent",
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
