from decimal import Decimal
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

class Product(models.Model):
    name = models.CharField(max_length=150)
    sku = models.CharField(max_length=50, unique=True)
    barcode = models.CharField(max_length=50, unique=True, null=True, blank=True)
    category = models.ForeignKey("categories.Category", on_delete=models.PROTECT, related_name="products")
    purchase_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    selling_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0,
                                      validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    stock = models.PositiveIntegerField(default=0)
    min_stock = models.PositiveIntegerField(default=5)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
