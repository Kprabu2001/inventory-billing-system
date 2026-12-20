from django.db.models import ProtectedError
from rest_framework import permissions, viewsets
from rest_framework.exceptions import ValidationError

class AdminWriteOrReadOnly(permissions.BasePermission):
    """Admin = user.is_staff. Everyone else who is logged in is Staff (read only here)."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.method in permissions.SAFE_METHODS or request.user.is_staff)

class CatalogViewSet(viewsets.ModelViewSet):
    permission_classes = [AdminWriteOrReadOnly]

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({"detail": "Cannot delete: other records use this item."})
