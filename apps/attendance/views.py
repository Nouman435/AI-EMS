import calendar
import csv
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.decorators import HR_ROLES, MANAGER_ROLES, role_required
from apps.accounts.models import AuditLog, Role
from apps.employees.models import Department, Employee

from .models import Attendance

STATUSES = [s.value for s in Attendance.Status]


def _parse_date(value, default):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def _month_year(request):
    today = timezone.localdate()
    try:
        month = int(request.GET.get("month", today.month))
        year = int(request.GET.get("year", today.year))
        if not 1 <= month <= 12:
            raise ValueError
    except ValueError:
        month, year = today.month, today.year
    return month, year


@role_required(*HR_ROLES)
def attendance_mark(request):
    """Date picker + one row per active employee + Save All (SDD 6.2.4)."""
    today = timezone.localdate()
    selected = _parse_date(request.GET.get("date") or request.POST.get("date"), today)
    dept = request.GET.get("department") or request.POST.get("department") or ""
    employees = Employee.objects.filter(status=Employee.Status.ACTIVE).select_related("department")
    if dept:
        employees = employees.filter(department_id=dept)

    if request.method == "POST":
        if selected > today:
            messages.error(request, "Attendance cannot be marked for a future date.")
        else:
            saved = 0
            for emp in employees:
                status = request.POST.get(f"status_{emp.pk}")
                if status in STATUSES:
                    Attendance.mark(emp, selected, status, request.POST.get(f"remarks_{emp.pk}", "").strip())
                    saved += 1
            AuditLog.log(request.user, "ATTENDANCE_MARK", f"{selected}: {saved} records")
            messages.success(request, f"Attendance saved for {saved} employee(s) on {selected:%d %b %Y}.")
        url = f"?date={selected.isoformat()}" + (f"&department={dept}" if dept else "")
        return redirect(request.path + url)

    existing = {a.employee_id: a for a in Attendance.objects.filter(date=selected, employee__in=employees)}
    rows = [{"emp": e, "record": existing.get(e.pk)} for e in employees]
    counts = {s: sum(1 for r in rows if r["record"] and r["record"].status == s) for s in STATUSES}
    return render(request, "attendance/mark.html", {
        "rows": rows, "selected": selected, "statuses": STATUSES, "departments": Department.objects.all(),
        "dept": dept, "counts": counts, "unmarked": sum(1 for r in rows if not r["record"]), "today": today,
    })


def _report_rows(month, year, dept=None, employee=None):
    emps = Employee.objects.select_related("department")
    if dept:
        emps = emps.filter(department_id=dept)
    if employee:
        emps = emps.filter(pk=employee.pk)
    f = Q(attendance_records__date__month=month, attendance_records__date__year=year)
    return emps.annotate(
        present=Count("attendance_records", filter=f & Q(attendance_records__status="Present")),
        absent=Count("attendance_records", filter=f & Q(attendance_records__status="Absent")),
        late=Count("attendance_records", filter=f & Q(attendance_records__status="Late")),
        half=Count("attendance_records", filter=f & Q(attendance_records__status="Half-Day")),
        total=Count("attendance_records", filter=f),
    ).order_by("department__name", "first_name")


@role_required(*MANAGER_ROLES)
def attendance_report(request):
    month, year = _month_year(request)
    dept = request.GET.get("department", "")
    if request.user.role == Role.MANAGER and not request.user.is_superuser:
        dept = str(request.user.employee_profile.department_id) if request.user.employee_profile else "0"
    rows = _report_rows(month, year, dept or None)
    dept_summary = (
        Department.objects.annotate(
            present=Count("employees__attendance_records", filter=Q(
                employees__attendance_records__date__month=month, employees__attendance_records__date__year=year,
                employees__attendance_records__status__in=["Present", "Late"])),
            absent=Count("employees__attendance_records", filter=Q(
                employees__attendance_records__date__month=month, employees__attendance_records__date__year=year,
                employees__attendance_records__status="Absent")),
        )
    )
    if dept:
        dept_summary = dept_summary.filter(pk=dept)
    return render(request, "attendance/report.html", {
        "rows": rows, "month": month, "year": year, "dept": dept, "departments": Department.objects.all(),
        "months": [(i, calendar.month_name[i]) for i in range(1, 13)],
        "years": range(timezone.localdate().year - 3, timezone.localdate().year + 1),
        "dept_summary": dept_summary, "month_label": f"{calendar.month_name[month]} {year}",
    })


@role_required(*MANAGER_ROLES)
def attendance_export_csv(request):
    month, year = _month_year(request)
    dept = request.GET.get("department", "")
    if request.user.role == Role.MANAGER and not request.user.is_superuser:
        dept = str(request.user.employee_profile.department_id) if request.user.employee_profile else "0"
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="attendance_{year}_{month:02d}.csv"'
    w = csv.writer(resp)
    w.writerow(["Employee ID", "Name", "Department", "Designation", "Present", "Late", "Half-Day", "Absent",
                "Days Recorded"])
    for r in _report_rows(month, year, dept or None):
        w.writerow([r.employee_code, r.get_full_name(), r.department.name, r.designation, r.present, r.late, r.half,
                    r.absent, r.total])
    AuditLog.log(request.user, "ATTENDANCE_EXPORT", f"{month}/{year} dept={dept or 'all'}")
    return resp


@login_required
def my_attendance(request):
    emp = request.user.employee_profile
    if not emp:
        messages.info(request, "Your account has no employee profile.")
        return redirect("dashboard:home")
    month, year = _month_year(request)
    records = {a.date: a for a in emp.attendance_records.filter(date__month=month, date__year=year)}
    cal = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    weeks = [[{"date": d, "in_month": d.month == month, "record": records.get(d)} for d in week] for week in cal]
    return render(request, "attendance/my_attendance.html", {
        "summary": Attendance.get_monthly_summary(emp, month, year), "weeks": weeks,
        "month": month, "year": year, "month_label": f"{calendar.month_name[month]} {year}",
        "months": [(i, calendar.month_name[i]) for i in range(1, 13)],
        "years": range(timezone.localdate().year - 3, timezone.localdate().year + 1),
        "records": sorted(records.values(), key=lambda a: a.date, reverse=True),
    })
