from rest_framework import serializers
from .models import Product

class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ["stock"]  # changes only through purchases and bills

    def validate_barcode(self, value):
        return value or None

    def validate(self, data):
        buy = data.get("purchase_price", getattr(self.instance, "purchase_price", None))
        sell = data.get("selling_price", getattr(self.instance, "selling_price", None))
        if buy is not None and sell is not None and sell < buy:
            raise serializers.ValidationError(
                {"selling_price": "Selling price cannot be lower than the purchase price."})
        return data
