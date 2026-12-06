import binascii

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.signals import user_logged_in
from django.contrib.auth.tokens import default_token_generator
from django.core.paginator import Paginator
from django.db.models import Q
from django.dispatch import receiver
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.http import require_http_methods, require_POST

from .decorators import role_required
from .forms import AccountActivationForm, LoginForm, StyledPasswordChangeForm, UserCreateForm, UserEditForm
from .models import AuditLog, Role, User


@receiver(user_logged_in)
def _log_login(sender, request, user, **kwargs):
    AuditLog.log(user, "LOGIN", request.META.get("REMOTE_ADDR", ""))


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def _activation_user(uidb64):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.select_related("employee").get(pk=user_id)
    except (binascii.Error, UnicodeDecodeError, User.DoesNotExist, TypeError, ValueError, OverflowError):
        return None

    employee = user.employee_profile
    if (
        user.is_active
        or user.has_usable_password()
        or user.role != Role.EMPLOYEE
        or employee is None
        or employee.status != "Active"
    ):
        return None
    return user


@require_http_methods(["GET", "POST"])
def activate_account(request, uidb64, token):
    user = _activation_user(uidb64)
    if not user or not default_token_generator.check_token(user, token):
        return render(request, "accounts/activate_account.html", {"activation_valid": False}, status=400)

    form = AccountActivationForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.is_active = True
        user.save(update_fields=["password", "is_active"])
        AuditLog.log(user, "ACCOUNT_ACTIVATION")
        messages.success(request, "Your account is active. Sign in with your new password.")
        return redirect("accounts:login")

    return render(request, "accounts/activate_account.html", {"activation_valid": True, "form": form})


@require_POST
def logout_view(request):
    from django.contrib.auth import logout

    request.session.pop("chat_history", None)
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("accounts:login")


@login_required
def profile(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        AuditLog.log(user, "PASSWORD_CHANGE")
        messages.success(request, "Your password has been updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form, "employee": request.user.employee_profile})


@role_required(Role.ADMIN)
def user_list(request):
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    users = User.objects.select_related("employee").order_by("username")
    if q:
        users = users.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q))
    if role:
        users = users.filter(role=role)
    page = Paginator(users, 15).get_page(request.GET.get("page"))
    return render(request, "accounts/user_list.html", {"page": page, "q": q, "role": role, "roles": Role.choices,
                                                       "form": UserCreateForm()})


@role_required(Role.ADMIN)
def register(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        AuditLog.log(request.user, "USER_CREATE", f"{user.username} ({user.get_role_display()})")
        messages.success(request, f"User '{user.username}' created.")
        return redirect("accounts:users")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Create user account"})


@role_required(Role.ADMIN)
def user_edit(request, pk):
    obj = get_object_or_404(User, pk=pk)
    form = UserEditForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        if obj == request.user and (not form.cleaned_data["is_active"] or form.cleaned_data["role"] != Role.ADMIN):
            messages.error(request, "You cannot deactivate or demote your own admin account.")
        else:
            form.save()
            AuditLog.log(request.user, "USER_UPDATE", f"{obj.username} → {obj.get_role_display()}, active={obj.is_active}")
            messages.success(request, f"User '{obj.username}' updated.")
            return redirect("accounts:users")
    return render(request, "accounts/user_form.html", {"form": form, "title": f"Edit {obj.username}", "obj": obj})


@role_required(Role.ADMIN)
def audit_log(request):
    logs = AuditLog.objects.select_related("user")
    action = request.GET.get("action", "")
    if action:
        logs = logs.filter(action=action)
    actions = AuditLog.objects.values_list("action", flat=True).distinct().order_by("action")
    page = Paginator(logs, 25).get_page(request.GET.get("page"))
    return render(request, "accounts/audit_log.html", {"page": page, "actions": actions, "action": action})
