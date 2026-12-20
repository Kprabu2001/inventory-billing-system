from django.db import transaction
from rest_framework import serializers
from products.models import Product
from .models import StockMovement

class StockMovementSerializer(serializers.ModelSerializer):
    change = serializers.IntegerField(min_value=-1_000_000, max_value=1_000_000)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = StockMovement
        fields = ["id", "product", "product_name", "change", "reason", "supplier", "note", "created_at"]
        read_only_fields = []

    def validate(self, data):
        reason = data.get("reason")
        change = data.get("change")
        note = (data.get("note") or "").strip()
        if reason not in ("PURCHASE", "ADJUSTMENT"):
            raise serializers.ValidationError({"reason": "Only PURCHASE or ADJUSTMENT movements can be created manually."})
        if reason == "PURCHASE" and change < 1:
            raise serializers.ValidationError({"change": "Purchase quantity must be at least 1."})
        if reason == "ADJUSTMENT":
            if change == 0:
                raise serializers.ValidationError({"change": "Adjustment cannot be zero."})
            if not note:
                raise serializers.ValidationError({"note": "Note is required for adjustments (damage, expiry, count correction, etc.)."})
        data["note"] = note
        return data

    @transaction.atomic
    def create(self, data):
        product = Product.objects.select_for_update().get(pk=data["product"].pk)
        new_stock = product.stock + data["change"]
        if new_stock < 0:
            raise serializers.ValidationError({"change": f"Adjustment would make {product.name} stock negative ({new_stock})."})
        product.stock = new_stock
        product.save(update_fields=["stock"])
        data["product"] = product
        return StockMovement.objects.create(**data)
