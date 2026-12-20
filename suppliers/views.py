from accounts.permissions import CatalogViewSet
from .models import Supplier
from .serializers import SupplierSerializer

class SupplierViewSet(CatalogViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
