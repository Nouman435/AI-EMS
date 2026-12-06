import calendar

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.decorators import HR_ROLES, role_required
from apps.accounts.models import Role

from .models import PayrollRecord
from .services import amend_record, latest_records_qs, process_payroll


def _months():
    return [(i, calendar.month_name[i]) for i in range(1, 13)]


@role_required(*HR_ROLES)
def payroll_process(request):
    """Month/year picker + Process Payroll button + status of each month (SDD 6.2.6)."""
    today = timezone.localdate()
    if request.method == "POST":
        try:
            month, year = int(request.POST["month"]), int(request.POST["year"])
            result = process_payroll(month, year, by=request.user)
        except (KeyError, ValueError):
            messages.error(request, "Please choose a valid month and year.")
        except ValidationError as e:
            messages.error(request, e.messages[0])
        else:
            messages.success(request, f"Payroll for {result['label']} processed for {result['count']} employees. "
                                      f"Payslips are now available.")
            return redirect("payroll:list_month", year=year, month=month)
        return redirect("payroll:process")

    periods = (PayrollRecord.objects.values("year", "month")
               .annotate(n=Count("id"), net=Sum("net_salary"), gross=Sum("basic_salary"),
                         allow=Sum("allowances"), ded=Sum("deductions"))
               .order_by("-year", "-month"))
    for p in periods:
        p["label"] = f"{calendar.month_name[p['month']]} {p['year']}"
    prev_month = today.month - 1 or 12
    prev_year = today.year if today.month != 1 else today.year - 1
    return render(request, "payroll/process.html", {
        "periods": periods, "months": _months(), "years": range(today.year - 2, today.year + 1),
        "default_month": prev_month, "default_year": prev_year,
    })


@role_required(*HR_ROLES)
def payroll_list(request, year, month):
    records = latest_records_qs().filter(year=year, month=month).select_related("employee", "employee__department")
    totals = records.aggregate(basic=Sum("basic_salary"), allow=Sum("allowances"), ded=Sum("deductions"),
                               net=Sum("net_salary"))
    by_dept = records.values("employee__department__name").annotate(net=Sum("net_salary"), n=Count("id")).order_by(
        "employee__department__name")
    return render(request, "payroll/list.html", {
        "records": records, "totals": totals, "by_dept": by_dept,
        "label": f"{calendar.month_name[month]} {year}", "year": year, "month": month,
    })


@login_required
def my_payslips(request):
    emp = request.user.employee_profile
    if not emp:
        messages.info(request, "Your account has no employee profile.")
        return redirect("dashboard:home")
    records = latest_records_qs().filter(employee=emp)
    return render(request, "payroll/my_payslips.html", {"records": records, "latest": records.first()})


@login_required
def payslip_download(request, pk):
    """Employees may only download their own payslip; HR/Admin may download any (NFR-S04)."""
    record = get_object_or_404(PayrollRecord.objects.select_related("employee", "employee__department"), pk=pk)
    user = request.user
    is_hr = user.is_superuser or user.role in (Role.HR, Role.ADMIN)
    if not is_hr and (not user.employee_profile or record.employee_id != user.employee_profile.pk):
        raise PermissionDenied
    pdf = record.generate_payslip_pdf()
    resp = HttpResponse(pdf, content_type="application/pdf")
    disposition = "inline" if request.GET.get("view") else "attachment"
    resp["Content-Disposition"] = (f'{disposition}; filename="payslip_{record.employee.employee_code}_'
                                   f'{record.year}_{record.month:02d}.pdf"')
    return resp


@role_required(*HR_ROLES)
def payroll_amend(request, pk):
    record = get_object_or_404(latest_records_qs(), pk=pk)
    if request.method == "POST":
        try:
            new = amend_record(record, request.POST.get("allowances"), request.POST.get("deductions"), by=request.user)
        except Exception:
            messages.error(request, "Please enter valid amounts.")
            return redirect("payroll:amend", pk=pk)
        messages.success(request, f"Amendment created (record #{new.pk}). The original record stays locked.")
        return redirect("payroll:list_month", year=record.year, month=record.month)
    return render(request, "payroll/amend.html", {"record": record})
