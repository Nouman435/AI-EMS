from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.decorators import HR_ROLES, MANAGER_ROLES, role_required
from apps.accounts.models import AuditLog, Role
from apps.employees.models import Employee

from .forms import ReviewCycleForm
from .models import PerformanceReview, ReviewCycle
from .services import notify_cycle_started, submit_review


@role_required(*HR_ROLES)
def cycle_list(request):
    form = ReviewCycleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cycle = form.save()
        notify_cycle_started(cycle)
        AuditLog.log(request.user, "CYCLE_CREATE", cycle.name)
        messages.success(request, f"Review cycle '{cycle.name}' created and managers notified.")
        return redirect("performance:cycles")
    cycles = ReviewCycle.objects.prefetch_related("departments")
    return render(request, "performance/cycles.html", {"cycles": cycles, "form": form,
                                                       "open_modal": request.method == "POST"})


@role_required(*HR_ROLES)
def cycle_detail(request, pk):
    cycle = get_object_or_404(ReviewCycle, pk=pk)
    reviews = {r.employee_id: r for r in cycle.reviews.select_related("reviewer")}
    rows = [{"emp": e, "review": reviews.get(e.pk)} for e in cycle.eligible_employees().select_related("department")]
    return render(request, "performance/cycle_detail.html", {"cycle": cycle, "rows": rows, "c": cycle.completion()})


def _team(user):
    emp = user.employee_profile
    qs = Employee.objects.filter(status=Employee.Status.ACTIVE).select_related("department")
    if user.role == Role.MANAGER and not user.is_superuser:
        qs = qs.filter(department=emp.department) if emp else qs.none()
    return qs.exclude(pk=emp.pk) if emp else qs


@role_required(*MANAGER_ROLES)
def team_reviews(request):
    """Manager: pick an active cycle and see which team members still need a review."""
    today = timezone.localdate()
    team = _team(request.user)
    dept_ids = team.values_list("department_id", flat=True)
    cycles = ReviewCycle.objects.filter(departments__in=dept_ids).distinct()
    active = [c for c in cycles if c.status == "Active"]
    cycle_id = request.GET.get("cycle")
    cycle = next((c for c in cycles if str(c.pk) == cycle_id), active[0] if active else None)
    rows = []
    if cycle:
        reviews = {r.employee_id: r for r in cycle.reviews.all()}
        members = team.filter(department__in=cycle.departments.all())
        rows = [{"emp": e, "review": reviews.get(e.pk)} for e in members]
    return render(request, "performance/team.html", {"cycles": cycles, "cycle": cycle, "rows": rows, "today": today})


@role_required(*MANAGER_ROLES)
def review_submit(request, cycle_id, employee_id):
    cycle = get_object_or_404(ReviewCycle, pk=cycle_id)
    employee = get_object_or_404(Employee, pk=employee_id)
    kpis = cycle.kpis or ["Overall"]
    if request.method == "POST":
        scores = {k: request.POST.get(f"kpi_{i}") for i, k in enumerate(kpis)}
        try:
            review = submit_review(request.user, employee, cycle, scores, request.POST.get("feedback", ""))
        except (ValidationError, TypeError, ValueError) as e:
            msg = e.messages[0] if isinstance(e, ValidationError) else "Every KPI needs a score from 1 to 5."
            messages.error(request, msg)
        else:
            messages.success(request, f"Review saved for {employee.get_full_name()} — overall score {review.overall_score:.2f}.")
            return redirect(f"/performance/team/?cycle={cycle.pk}")
    elif request.user.role == Role.MANAGER and request.user.employee_profile and \
            request.user.employee_profile.department_id != employee.department_id:
        messages.error(request, "You cannot review employees outside your department.")
        return redirect("performance:team")
    return render(request, "performance/review_form.html", {"cycle": cycle, "employee": employee,
                                                            "kpis": list(enumerate(kpis))})


@login_required
def my_appraisals(request):
    emp = request.user.employee_profile
    if not emp:
        messages.info(request, "Your account has no employee profile.")
        return redirect("dashboard:home")
    reviews = PerformanceReview.objects.filter(employee=emp).select_related("cycle", "reviewer")
    published = [r for r in reviews if r.cycle.is_closed]
    pending = [r for r in reviews if not r.cycle.is_closed]
    return render(request, "performance/my_appraisals.html", {"published": published, "pending": pending})


@login_required
def appraisal_view(request, pk):
    review = get_object_or_404(PerformanceReview.objects.select_related("cycle", "employee", "reviewer"), pk=pk)
    u = request.user
    own = u.employee_profile and review.employee_id == u.employee_profile.pk
    is_hr = u.is_superuser or u.role in (Role.HR, Role.ADMIN)
    is_mgr = u.role == Role.MANAGER and u.employee_profile and \
        u.employee_profile.department_id == review.employee.department_id
    if not (is_hr or is_mgr or (own and review.cycle.is_closed)):
        messages.error(request, "This appraisal is not available yet.")
        return redirect("dashboard:home")
    return render(request, "performance/appraisal.html", {"r": review})
