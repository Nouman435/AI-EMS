"""RBAC decorators applied to every view (FR-08, NFR-S04)."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse

from .models import Role


def role_required(*roles):
    """Allow only users whose role is in `roles`. Superusers are treated as Admin.

    Usage: @role_required(Role.HR, Role.ADMIN)
    """

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            effective = Role.ADMIN if user.is_superuser else user.role
            if effective not in roles:
                if request.headers.get("x-requested-with") == "XMLHttpRequest":
                    return JsonResponse({"error": "Permission denied."}, status=403)
                messages.error(request, "You do not have permission to access that page.")
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


HR_ROLES = (Role.HR, Role.ADMIN)
MANAGER_ROLES = (Role.MANAGER, Role.HR, Role.ADMIN)
ALL_ROLES = (Role.EMPLOYEE, Role.MANAGER, Role.HR, Role.ADMIN)
