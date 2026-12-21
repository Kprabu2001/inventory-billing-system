from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm

from billing.models import Customer, Invoice, clean_phone, phone_validator
from categories.models import Category
from inventory.models import StockMovement
from products.models import Product
from suppliers.models import Supplier


class BootstrapMixin:
    """Gives every field the matching Bootstrap 5 class."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class LoginForm(BootstrapMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"autofocus": True, "autocomplete": "username"})
        self.fields["password"].widget.attrs["autocomplete"] = "current-password"


class CategoryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name"]


class SupplierForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["name", "phone", "email", "address"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}


class ProductForm(BootstrapMixin, forms.ModelForm):
    # Stock is not editable here: it only changes through purchases (Add stock) and bills.
    class Meta:
        model = Product
        fields = ["name", "sku", "barcode", "category", "purchase_price", "selling_price", "gst_percent", "min_stock"]
        labels = {"min_stock": "Low-stock alert at", "gst_percent": "GST %"}
        help_texts = {
            "barcode": "Optional. Leave blank if the product has none.",
            "gst_percent": "Per-product GST rate used on bills.",
            "min_stock": "Product shows as low stock when quantity is at or below this.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gst_percent"].required = False
        self.fields["gst_percent"].initial = self.fields["gst_percent"].initial or 0

    def clean_barcode(self):
        return self.cleaned_data["barcode"] or None

    def clean(self):
        data = super().clean()
        if data.get("gst_percent") in (None, ""):
            data["gst_percent"] = Decimal("0")
        buy, sell = data.get("purchase_price"), data.get("selling_price")
        if buy is not None and sell is not None and sell < buy:
            self.add_error("selling_price", "Selling price cannot be lower than the purchase price.")
        return data


class AddStockForm(BootstrapMixin, forms.Form):
    REASON_CHOICES = [("PURCHASE", "Purchase (stock in)"), ("ADJUSTMENT", "Adjustment (damage/expiry/count)")]
    product = forms.ModelChoiceField(Product.objects.none())
    reason = forms.ChoiceField(choices=REASON_CHOICES, initial="PURCHASE", required=False)
    quantity = forms.IntegerField(min_value=-1_000_000, max_value=1_000_000, label="Quantity (+in / -out)")
    supplier = forms.ModelChoiceField(Supplier.objects.none(), required=False, empty_label="No supplier")
    note = forms.CharField(max_length=200, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.order_by("name")
        self.fields["supplier"].queryset = Supplier.objects.order_by("name")

    def clean(self):
        data = super().clean()
        reason = data.get("reason") or "PURCHASE"
        data["reason"] = reason
        qty = data.get("quantity")
        note = (data.get("note") or "").strip()
        if reason == "PURCHASE":
            if qty is None or qty < 1:
                self.add_error("quantity", "Purchase quantity must be at least 1.")
        elif reason == "ADJUSTMENT":
            if qty == 0:
                self.add_error("quantity", "Adjustment cannot be zero.")
            if not note:
                self.add_error("note", "Note is required for adjustments (damage, expiry, count correction, etc.).")
        data["note"] = note
        return data


class StockFilterForm(BootstrapMixin, forms.Form):
    product = forms.ModelChoiceField(Product.objects.none(), required=False, empty_label="All products")
    reason = forms.ChoiceField(required=False, choices=[("", "All movements")] + StockMovement._meta.get_field("reason").choices)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.order_by("name")


class BillHeaderForm(BootstrapMixin, forms.Form):
    customer = forms.ModelChoiceField(Customer.objects.none(), required=False, empty_label="Walk-in / new customer")
    customer_phone = forms.CharField(max_length=20, required=False, label="Customer phone")
    customer_name = forms.CharField(max_length=150, required=False, label="Customer name")
    payment_mode = forms.ChoiceField(choices=Invoice.PAYMENT_CHOICES, initial=Invoice.PAYMENT_CASH, required=False)
    discount_percent = forms.DecimalField(min_value=0, max_value=100, max_digits=5, decimal_places=2, initial=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.objects.order_by("name")

    def clean_customer_phone(self):
        phone = clean_phone(self.cleaned_data["customer_phone"])
        if phone:
            phone_validator(phone)
        return phone

    def clean(self):
        data = super().clean()
        if not data.get("payment_mode"):
            data["payment_mode"] = Invoice.PAYMENT_CASH
        customer = data.get("customer")
        if customer and not data.get("customer_name"):
            data["customer_name"] = customer.name
        return data


class InvoiceFilterForm(BootstrapMixin, forms.Form):
    q = forms.CharField(required=False, label="Invoice no., customer or phone")
    status = forms.ChoiceField(required=False, choices=[("", "All statuses"), ("ACTIVE", "Active"), ("CANCELLED", "Cancelled")])
    date_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))


class CustomerForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "phone"]
        help_texts = {"phone": "10 to 15 digits. Typing it on a bill finds this customer."}

    def clean_phone(self):
        return clean_phone(self.cleaned_data.get("phone")) or None
