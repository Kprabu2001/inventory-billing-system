from rest_framework import mixins, viewsets
from accounts.permissions import AdminWriteOrReadOnly
from .models import StockMovement
from .serializers import StockMovementSerializer

class StockMovementViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = StockMovement.objects.select_related("product")
    serializer_class = StockMovementSerializer
    permission_classes = [AdminWriteOrReadOnly]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
