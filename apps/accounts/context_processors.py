from django.conf import settings

from .models import Role



def role_flags(request):
    """Expose role booleans to every template for the role-aware sidebar."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    role = Role.ADMIN if user.is_superuser else user.role
    return {
        "ROLE": role,
        "ROLE_LABEL": Role(role).label,
        "IS_ADMIN": role == Role.ADMIN,
        "IS_HR": role == Role.HR,
        "IS_MANAGER": role == Role.MANAGER,
        "IS_EMPLOYEE": role == Role.EMPLOYEE,
        "IS_HR_OR_ADMIN": role in (Role.HR, Role.ADMIN),
        "CAN_APPROVE": role in (Role.MANAGER, Role.HR, Role.ADMIN),
        "MY_EMPLOYEE": user.employee_profile,
        "AI_PROVIDER_LABEL": _provider_label(),
    }


def _provider_label():
    p = settings.AI_PROVIDER
    if p == "openai":
        return f"OpenAI {settings.OPENAI_MODEL}"
    if p == "gemini":
        return f"Google {settings.GEMINI_MODEL}"
    return "Offline engine"
