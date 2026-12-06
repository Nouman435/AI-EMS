"""Role-specific dashboards (SDD 6.2.2). No models — aggregation only."""
import calendar
import json
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.models import AuditLog, Role, User
from apps.ai_agent.models import ChatLog
from apps.attendance.models import Attendance
from apps.employees.models import Department, Employee
from apps.leaves.models import LeaveApplication
from apps.payroll.models import PayrollRecord
from apps.payroll.services import latest_records_qs
from apps.performance.models import PerformanceReview, ReviewCycle


def _last_months(n, today):
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return list(reversed(out))


def _attendance_trend(days, employees=None):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    qs = Attendance.objects.filter(date__gte=start, date__lte=today)
    if employees is not None:
        qs = qs.filter(employee__in=employees)
    agg = {}
    for row in qs.values("date", "status").annotate(n=Count("id")):
        agg.setdefault(row["date"], {})[row["status"]] = row["n"]
    labels, present, absent, late = [], [], [], []
    for i in range(days):
        d = start + timedelta(days=i)
        if d.weekday() == 6:  # skip Sundays
            continue
        labels.append(d.strftime("%d %b"))
        a = agg.get(d, {})
        present.append(a.get("Present", 0) + a.get("Half-Day", 0))
        late.append(a.get("Late", 0))
        absent.append(a.get("Absent", 0))
    return {"labels": labels, "present": present, "late": late, "absent": absent}


def _today_counts(employees):
    today = timezone.localdate()
    counts = {s.value: 0 for s in Attendance.Status}
    for row in Attendance.objects.filter(date=today, employee__in=employees).values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    counts["Unmarked"] = employees.count() - sum(counts.values())
    return counts


def _employee_block(emp):
    today = timezone.localdate()
    months = _last_months(6, today)
    hist = []
    for y, m in months:
        s = Attendance.get_monthly_summary(emp, m, y)
        hist.append(s)
    upcoming = ReviewCycle.objects.filter(departments=emp.department, end_date__gte=today).order_by("start_date")[:3]
    return {
        "emp": emp,
        "balance": emp.get_leave_balance(),
        "summary": Attendance.get_monthly_summary(emp, today.month, today.year),
        "latest_payslip": latest_records_qs().filter(employee=emp).first(),
        "my_leaves": emp.leave_applications.all()[:4],
        "upcoming_cycles": upcoming,
        "latest_review": next((r for r in PerformanceReview.objects.filter(employee=emp).select_related("cycle")
                               if r.cycle.is_closed), None),
        "emp_chart": json.dumps({
            "labels": [calendar.month_abbr[m] for _, m in months],
            "present": [h["Present"] for h in hist], "late": [h["Late"] for h in hist],
            "half": [h["Half-Day"] for h in hist], "absent": [h["Absent"] for h in hist],
        }),
    }


def _org_block():
    today = timezone.localdate()
    active = Employee.objects.filter(status=Employee.Status.ACTIVE)
    months = _last_months(6, today)
    payroll = {(r["year"], r["month"]): float(r["net"] or 0) for r in
               latest_records_qs().values("year", "month").annotate(net=Sum("net_salary"))}
    prev_y, prev_m = months[-2]
    cur_processed = PayrollRecord.objects.filter(year=today.year, month=today.month, is_processed=True).exists()
    prev_processed = PayrollRecord.objects.filter(year=prev_y, month=prev_m, is_processed=True).exists()
    depts = Department.objects.annotate(n=Count("employees", filter=Q(employees__status="Active"))).filter(n__gt=0)
    counts = _today_counts(active)
    alerts = []
    if counts["Unmarked"] and today.weekday() != 6:
        alerts.append(("warning", "bi-calendar-x", f"{counts['Unmarked']} employee(s) have no attendance marked today.",
                       "attendance:mark"))
    pend = LeaveApplication.objects.filter(status="Pending").count()
    if pend:
        alerts.append(("info", "bi-hourglass-split", f"{pend} leave request(s) awaiting a decision.", "leaves:manage"))
    if not prev_processed:
        alerts.append(("danger", "bi-cash-stack", f"Payroll for {calendar.month_name[prev_m]} {prev_y} has not been processed.",
                       "payroll:process"))
    for c in ReviewCycle.objects.filter(end_date__gte=today, end_date__lte=today + timedelta(days=7)):
        comp = c.completion()
        if comp["done"] < comp["total"]:
            alerts.append(("warning", "bi-graph-up", f"Review cycle '{c.name}' ends {c.end_date:%d %b}: "
                                                     f"{comp['done']}/{comp['total']} reviews submitted.", "performance:cycles"))
    return {
        "employees_sub": f"{Employee.objects.count()} total · {Department.objects.count()} departments",
        "total_employees": Employee.objects.count(),
        "active_employees": active.count(),
        "dept_count": Department.objects.count(),
        "today_counts": counts,
        "pending_leaves": pend,
        "on_leave_today": LeaveApplication.objects.filter(status="Approved", start_date__lte=today,
                                                          end_date__gte=today).count(),
        "cur_processed": cur_processed, "prev_processed": prev_processed,
        "prev_label": f"{calendar.month_name[prev_m]} {prev_y}", "cur_label": f"{calendar.month_name[today.month]} {today.year}",
        "prev_total": payroll.get((prev_y, prev_m), 0),
        "alerts": alerts,
        "active_cycles": [c for c in ReviewCycle.objects.all()[:6] if c.status == "Active"],
        "recent_leaves": LeaveApplication.objects.select_related("employee")[:5],
        "org_chart": json.dumps({
            "trend": _attendance_trend(14),
            "dept_labels": [d.name for d in depts], "dept_values": [d.n for d in depts],
            "payroll_labels": [f"{calendar.month_abbr[m]} {str(y)[2:]}" for y, m in months],
            "payroll_values": [payroll.get(k, 0) for k in months],
            "today": [counts["Present"], counts["Late"], counts["Half-Day"], counts["Absent"], counts["Unmarked"]],
        }),
    }


@login_required
def home(request):
    user = request.user
    role = Role.ADMIN if user.is_superuser else user.role
    emp = user.employee_profile
    ctx = {"today": timezone.localdate(), "greeting": _greeting()}

    if role == Role.EMPLOYEE:
        if not emp:
            return render(request, "dashboard/no_profile.html", ctx)
        ctx.update(_employee_block(emp))
        return render(request, "dashboard/employee.html", ctx)

    if role == Role.MANAGER:
        if not emp:
            return render(request, "dashboard/no_profile.html", ctx)
        team = Employee.objects.filter(department=emp.department, status=Employee.Status.ACTIVE)
        pending = LeaveApplication.objects.filter(employee__in=team, status="Pending").exclude(employee=emp) \
            .select_related("employee")
        cycles = [c for c in ReviewCycle.objects.filter(departments=emp.department) if c.status == "Active"]
        for c in cycles:
            done = c.reviews.filter(employee__department=emp.department).count()
            c.team_total = team.exclude(pk=emp.pk).count()
            c.team_done = done
            c.team_pct = round(done / c.team_total * 100) if c.team_total else 0
        counts = _today_counts(team)
        ctx.update(_employee_block(emp))
        ctx.update({
            "team": team, "team_count": team.count(), "pending": pending[:6], "pending_count": pending.count(),
            "cycles": cycles, "team_counts": counts,
            "on_leave": LeaveApplication.objects.filter(employee__in=team, status="Approved",
                                                        start_date__lte=ctx["today"], end_date__gte=ctx["today"])
            .select_related("employee"),
            "team_chart": json.dumps({"trend": _attendance_trend(14, team),
                                      "today": [counts["Present"], counts["Late"], counts["Half-Day"],
                                                counts["Absent"], counts["Unmarked"]]}),
        })
        return render(request, "dashboard/manager.html", ctx)

    ctx.update(_org_block())
    if role == Role.HR:
        return render(request, "dashboard/hr.html", ctx)

    # Admin
    try:
        connection.ensure_connection()
        db_ok = True
    except Exception:
        db_ok = False
    roles = dict(User.objects.filter(is_active=True).values_list("role").annotate(n=Count("id")))
    since = timezone.now() - timedelta(days=7)
    chats = ChatLog.objects.filter(timestamp__gte=since).count()
    fails = ChatLog.objects.filter(timestamp__gte=since, intent_detected="LLM_UNAVAILABLE").count()
    audits = AuditLog.objects.filter(timestamp__gte=since).count()
    inactive = User.objects.filter(is_active=False).count()
    ctx.update({
        "ai_sub": f"{chats} chats this week · {fails} failures",
        "users_sub": f"{inactive} inactive",
        "logins_sub": f"{audits} audit events",
        "db_ok": db_ok, "db_vendor": connection.vendor, "ai_provider": settings.AI_PROVIDER,
        "email_backend": settings.EMAIL_BACKEND.rsplit(".", 1)[-1], "debug": settings.DEBUG,
        "role_counts": [(Role(r).label, roles.get(r, 0)) for r in Role.values],
        "total_users": User.objects.count(), "inactive_users": User.objects.filter(is_active=False).count(),
        "audit": AuditLog.objects.select_related("user")[:8],
        "audit_week": AuditLog.objects.filter(timestamp__gte=since).count(),
        "chats_week": ChatLog.objects.filter(timestamp__gte=since).count(),
        "ai_failures": ChatLog.objects.filter(timestamp__gte=since, intent_detected="LLM_UNAVAILABLE").count(),
        "logins_week": AuditLog.objects.filter(timestamp__gte=since, action="LOGIN").count(),
        "db_sub": connection.vendor.title(),
        "role_chart": json.dumps({"labels": [Role(r).label for r in Role.values],
                                  "values": [roles.get(r, 0) for r in Role.values]}),
    })
    return render(request, "dashboard/admin.html", ctx)


def _greeting():
    h = timezone.localtime().hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"


def root(request):
    if request.user.is_authenticated:
        logout(request)
    return redirect("accounts:login")
