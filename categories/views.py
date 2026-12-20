from accounts.permissions import CatalogViewSet
from .models import Category
from .serializers import CategorySerializer

class CategoryViewSet(CatalogViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
