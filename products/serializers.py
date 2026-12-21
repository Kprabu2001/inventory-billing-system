from rest_framework import serializers
from .models import Product

class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ["stock"]  # changes only through purchases and bills

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and not request.user.is_staff:
            data.pop("purchase_price", None)  # cost price is for admins only
        return data

    def validate_barcode(self, value):
        return value or None

    def validate(self, data):
        buy = data.get("purchase_price", getattr(self.instance, "purchase_price", None))
        sell = data.get("selling_price", getattr(self.instance, "selling_price", None))
        if buy is not None and sell is not None and sell < buy:
            raise serializers.ValidationError(
                {"selling_price": "Selling price cannot be lower than the purchase price."})
        return data
