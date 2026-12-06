"""Runtime context injected into every LLM request (SRS section 16.2)."""
import calendar

from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts.models import Role
from apps.attendance.models import Attendance
from apps.employees.models import Employee
from apps.leaves.models import LeaveApplication
from apps.payroll.models import PayrollRecord
from apps.performance.models import PerformanceReview


def _payroll_dict(r):
    return {
        "period": r.period_label, "month": r.month, "year": r.year,
        "basic_salary": float(r.basic_salary), "allowances": float(r.allowances),
        "deductions": float(r.deductions), "net_salary": float(r.net_salary), "absent_days": r.absent_days,
    }


def org_today_summary(department=None):
    today = timezone.localdate()
    all_employees = Employee.objects.all()
    if department:
        all_employees = all_employees.filter(department=department)
    emps = all_employees.filter(status=Employee.Status.ACTIVE)
    active_count = emps.count()
    inactive_count = all_employees.filter(status=Employee.Status.INACTIVE).count()
    counts = {s.value: 0 for s in Attendance.Status}
    for row in Attendance.objects.filter(date=today, employee__in=emps).values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    absent_names = list(
        Attendance.objects.filter(date=today, employee__in=emps, status=Attendance.Status.ABSENT)
        .select_related("employee")[:15]
        .values_list("employee__first_name", "employee__last_name")
    )
    pending = LeaveApplication.objects.filter(status=LeaveApplication.Status.PENDING, employee__in=emps).count()
    on_leave = LeaveApplication.objects.filter(
        status=LeaveApplication.Status.APPROVED, start_date__lte=today, end_date__gte=today, employee__in=emps
    ).count()
    return {
        "scope": department.name if department else "Whole organization",
        "date": today.isoformat(),
        "active_employees": active_count,
        "inactive_employees": inactive_count,
        "total_employees": active_count + inactive_count,
        "attendance_today": counts,
        "not_marked_today": emps.count() - sum(counts.values()),
        "absent_today_names": [f"{a} {b}" for a, b in absent_names],
        "pending_leave_requests": pending,
        "on_approved_leave_today": on_leave,
        "departments": list(
            emps.values("department__name").annotate(n=Count("id")).values_list("department__name", "n")
        ) if not department else None,
    }


def build_context(user):
    """Collect identity, role and live DB data for the logged-in user."""
    today = timezone.localdate()
    role = Role.ADMIN if user.is_superuser else user.role
    ctx = {
        "today": today.isoformat(),
        "weekday": today.strftime("%A"),
        "user": {"username": user.username, "name": user.get_display_name(), "role": Role(role).label},
    }
    emp = user.employee_profile
    if emp:
        balance = emp.get_leave_balance()
        ctx["employee"] = {
            "employee_id": emp.employee_code, "designation": emp.designation,
            "department": emp.department.name, "salary_grade": emp.salary_grade,
            "joining_date": emp.joining_date.isoformat(),
        }
        ctx["leave_balance"] = balance.as_dict()
        ctx["recent_leave_applications"] = [
            {"type": a.leave_type, "start": a.start_date.isoformat(), "end": a.end_date.isoformat(),
             "days": a.get_duration(), "status": a.status}
            for a in emp.leave_applications.all()[:5]
        ]
        ctx["attendance_this_month"] = {
            "month": f"{calendar.month_name[today.month]} {today.year}",
            **Attendance.get_monthly_summary(emp, today.month, today.year),
        }
        ctx["recent_payroll"] = [
            _payroll_dict(r) for r in PayrollRecord.objects.filter(employee=emp, amendments__isnull=True)[:6]
        ]
        closed = [r for r in PerformanceReview.objects.filter(employee=emp).select_related("cycle")[:5]
                  if r.cycle.is_closed]
        ctx["performance_reviews"] = [
            {"cycle": r.cycle.name, "overall_score": r.overall_score, "rating": r.rating_label,
             "kpi_scores": r.kpi_scores, "feedback": r.feedback}
            for r in closed
        ]
    if role in (Role.HR, Role.ADMIN):
        ctx["organization_today"] = org_today_summary()
    elif role == Role.MANAGER and emp:
        ctx["team_today"] = org_today_summary(emp.department)
    return ctx
