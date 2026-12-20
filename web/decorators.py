from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def is_admin(user):
    """Same rule as the API: admin = is_staff, everyone else logged in is staff (read only)."""
    return user.is_staff or user.is_superuser


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            messages.error(request, "Only an admin can do that.")
            return redirect("web:dashboard")
        return view(request, *args, **kwargs)

    return wrapper
