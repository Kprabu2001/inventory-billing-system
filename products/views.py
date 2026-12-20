from django.db.models import F, Q
from accounts.permissions import CatalogViewSet
from .models import Product
from .serializers import ProductSerializer

class ProductViewSet(CatalogViewSet):
    queryset = Product.objects.select_related("category")
    serializer_class = ProductSerializer

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        if s := p.get("search"):
            qs = qs.filter(Q(name__icontains=s) | Q(sku__icontains=s) | Q(barcode=s))
        if (c := p.get("category")) and c.isdigit():
            qs = qs.filter(category_id=c)
        if p.get("low_stock") == "true":
            qs = qs.filter(stock__lte=F("min_stock"))
        return qs
