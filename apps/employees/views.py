from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import HR_ROLES, MANAGER_ROLES, role_required
from apps.accounts.models import AuditLog, Role, User
from apps.attendance.models import Attendance
from apps.payroll.services import latest_records_qs

from .forms import DepartmentForm, EmployeeForm
from .models import Department, Employee
from .services import create_employee, deactivate_employee


def _visible_employees(user):
    qs = Employee.objects.select_related("department", "user")
    if user.role == Role.MANAGER and not user.is_superuser:
        emp = user.employee_profile
        return qs.filter(department=emp.department) if emp else qs.none()
    return qs


def _employee_form(request, data=None, files=None):
    kwargs = {}
    if request.user.role == Role.MANAGER and not request.user.is_superuser:
        employee = request.user.employee_profile
        kwargs["department_queryset"] = (
            Department.objects.filter(pk=employee.department_id) if employee else Department.objects.none()
        )
    return EmployeeForm(data, files, **kwargs)


@role_required(*MANAGER_ROLES)
def employee_list(request):
    return render(request, "employees/employee_list.html", _employee_list_context(request))


def _employee_list_context(request, form=None):
    qs = _visible_employees(request.user)
    q = request.GET.get("q", "").strip()
    dept = request.GET.get("department", "")
    designation = request.GET.get("designation", "")
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(cnic__icontains=q) |
                       Q(email__icontains=q) | Q(designation__icontains=q))
    if dept:
        qs = qs.filter(department_id=dept)
    if designation:
        qs = qs.filter(designation=designation)
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    base = _visible_employees(request.user)
    ctx = {
        "page": page, "q": q, "dept": dept, "designation": designation, "status": status,
        "departments": Department.objects.all(),
        "designations": base.values_list("designation", flat=True).distinct().order_by("designation"),
        "form": form or _employee_form(request), "total": base.count(),
        "active": base.filter(status="Active").count(),
    }
    return ctx


@role_required(*MANAGER_ROLES)
def employee_create(request):
    form = _employee_form(request, request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            data = {
                key: value for key, value in form.cleaned_data.items()
                if key not in ("role", "initial_password", "confirm_initial_password")
            }
            try:
                emp, _, _ = create_employee(
                    data,
                    role=form.cleaned_data["role"],
                    password=form.cleaned_data["initial_password"],
                    created_by=request.user,
                    request=request,
                )
            except ValidationError as e:
                form.add_error("cnic", e.messages[0])
            else:
                messages.success(
                    request,
                    f"Employee {emp.get_full_name()} created. Login username: {emp.employee_code}. "
                    "Share the temporary password securely.",
                )
                return redirect("employees:detail", pk=emp.pk)
        if request.POST.get("from_modal"):
            messages.error(request, "Please fix the errors below.")
            return render(
                request,
                "employees/employee_list.html",
                {
                    **_employee_list_context(request, form=form),
                    "open_add_employee_modal": True,
                },
            )
    return render(request, "employees/employee_form.html", {"form": form, "title": "Add employee"})


@role_required(*HR_ROLES)
def employee_edit(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    form = EmployeeForm(request.POST or None, request.FILES or None, instance=emp)
    if request.method == "POST" and form.is_valid():
        emp = form.save()
        initial_password = form.cleaned_data.get("initial_password")
        if emp.user:
            u = emp.user
            u.first_name, u.last_name, u.email = emp.first_name, emp.last_name, emp.email
            if not u.is_superuser and u.role != Role.ADMIN:
                u.role = form.cleaned_data["role"]
            if initial_password:
                u.set_password(initial_password)
                u.is_active = True
            u.save()
        elif initial_password:
            emp.user = User.objects.create_user(
                username=emp.employee_code,
                password=initial_password,
                email=emp.email,
                first_name=emp.first_name,
                last_name=emp.last_name,
                role=form.cleaned_data["role"],
                is_active=True,
            )
            emp.save(update_fields=["user"])
        AuditLog.log(request.user, "EMPLOYEE_UPDATE", f"{emp.employee_code} {emp.get_full_name()}")
        if initial_password:
            AuditLog.log(request.user, "EMPLOYEE_LOGIN_ENABLED", emp.employee_code)
            messages.success(
                request,
                f"Employee profile updated. Login is enabled for {emp.employee_code}; share the password securely.",
            )
        else:
            messages.success(request, "Employee profile updated.")
        return redirect("employees:detail", pk=emp.pk)
    return render(request, "employees/employee_form.html", {"form": form, "title": f"Edit {emp.get_full_name()}", "obj": emp})


@role_required(*MANAGER_ROLES)
def employee_detail(request, pk):
    emp = get_object_or_404(_visible_employees(request.user), pk=pk)
    from django.utils import timezone

    today = timezone.localdate()
    ctx = {
        "emp": emp,
        "balance": emp.get_leave_balance(),
        "summary": Attendance.get_monthly_summary(emp, today.month, today.year),
        "recent_attendance": emp.attendance_records.all()[:10],
        "leaves": emp.leave_applications.all()[:6],
        "payroll": latest_records_qs().filter(employee=emp)[:6],
        "reviews": emp.performance_reviews.select_related("cycle")[:4],
    }
    return render(request, "employees/employee_detail.html", ctx)


@role_required(*HR_ROLES)
@require_POST
def employee_deactivate(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    if emp.user == request.user:
        messages.error(request, "You cannot deactivate your own account.")
    elif emp.status == Employee.Status.ACTIVE:
        deactivate_employee(emp, request.user)
        messages.success(request, f"{emp.get_full_name()} has been deactivated. History is preserved.")
    else:
        emp.activate()
        AuditLog.log(request.user, "EMPLOYEE_ACTIVATE", emp.employee_code)
        messages.success(request, f"{emp.get_full_name()} has been re-activated.")
    return redirect(request.POST.get("next") or "employees:list")


@role_required(*HR_ROLES)
def department_list(request):
    depts = Department.objects.select_related("head_of_department").annotate(
        active=Count("employees", filter=Q(employees__status="Active")), total=Count("employees"))
    form = DepartmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.save()
        AuditLog.log(request.user, "DEPARTMENT_CREATE", d.name)
        messages.success(request, f"Department '{d.name}' created.")
        return redirect("employees:departments")
    return render(request, "employees/department_list.html", {"departments": depts, "form": form})


@role_required(*HR_ROLES)
def department_edit(request, pk):
    dept = get_object_or_404(Department, pk=pk)
    form = DepartmentForm(request.POST or None, instance=dept)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Department updated.")
        return redirect("employees:departments")
    return render(request, "employees/department_form.html", {"form": form, "dept": dept})
