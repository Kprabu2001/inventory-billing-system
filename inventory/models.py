from django.conf import settings
from django.db import models

class StockMovement(models.Model):
    REASON_CHOICES = [
        ("PURCHASE", "Purchase"),
        ("SALE", "Sale"),
        ("RETURN", "Return"),
        ("ADJUSTMENT", "Adjustment"),
    ]
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT)
    change = models.IntegerField()  # + in, - out
    reason = models.CharField(max_length=12, choices=REASON_CHOICES)
    supplier = models.ForeignKey("suppliers.Supplier", null=True, blank=True, on_delete=models.PROTECT)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
