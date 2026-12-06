from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import MANAGER_ROLES, role_required
from apps.accounts.models import Role

from .forms import LeaveApplyForm
from .models import LeaveApplication
from .services import apply_leave, approve_leave, can_review, reject_leave


@login_required
def leave_my(request):
    """Employee view: apply form + own history (SDD 6.2.5)."""
    emp = request.user.employee_profile
    if not emp:
        messages.info(request, "Your account has no employee profile, so you cannot apply for leave.")
        return redirect("dashboard:home")
    form = LeaveApplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            apply_leave(emp, d["leave_type"], d["start_date"], d["end_date"], d["reason"])
        except ValidationError as e:
            form.add_error(None, e.messages[0])
        else:
            messages.success(request, "Your leave application has been submitted. Your manager has been notified.")
            return redirect("leaves:my")
    apps = emp.leave_applications.select_related("reviewed_by")
    status = request.GET.get("status", "")
    if status:
        apps = apps.filter(status=status)
    return render(request, "leaves/my_leaves.html", {
        "form": form, "page": Paginator(apps, 10).get_page(request.GET.get("page")),
        "balance": emp.get_leave_balance(), "status": status,
    })


def _reviewable_qs(user):
    qs = LeaveApplication.objects.select_related("employee", "employee__department", "reviewed_by")
    emp = user.employee_profile
    if user.role == Role.MANAGER and not user.is_superuser:
        qs = qs.filter(employee__department=emp.department) if emp else qs.none()
    if emp:
        qs = qs.exclude(employee=emp)
    return qs


@role_required(*MANAGER_ROLES)
def leave_manage(request):
    """Manager view: pending requests for the team + history."""
    qs = _reviewable_qs(request.user)
    pending = qs.filter(status=LeaveApplication.Status.PENDING).order_by("start_date")
    history = qs.exclude(status=LeaveApplication.Status.PENDING)
    status = request.GET.get("status", "")
    if status:
        history = history.filter(status=status)
    return render(request, "leaves/manage.html", {
        "pending": pending, "page": Paginator(history, 10).get_page(request.GET.get("page")), "status": status,
    })


@role_required(*MANAGER_ROLES)
@require_POST
def leave_decide(request, pk, decision):
    app = get_object_or_404(LeaveApplication, pk=pk)
    comment = request.POST.get("comment", "").strip()
    if not can_review(request.user, app):
        messages.error(request, "You cannot action leave requests outside your department.")
        return redirect("leaves:manage")
    try:
        if decision == "approve":
            approve_leave(app, request.user, comment)
            messages.success(request, f"Leave for {app.employee.get_full_name()} approved. Balance updated.")
        else:
            reject_leave(app, request.user, comment)
            messages.warning(request, f"Leave for {app.employee.get_full_name()} rejected.")
    except ValidationError as e:
        messages.error(request, e.messages[0])
    return redirect("leaves:manage")


@login_required
@require_POST
def leave_cancel(request, pk):
    emp = request.user.employee_profile
    app = get_object_or_404(LeaveApplication, pk=pk, employee=emp, status=LeaveApplication.Status.PENDING)
    app.delete()
    messages.info(request, "Pending leave request withdrawn.")
    return redirect("leaves:my")
