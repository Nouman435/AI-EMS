"""Payroll Processing component (SDD 5.4)."""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.attendance.models import Attendance
from apps.employees.models import Employee
from apps.notifications.models import Notification
from apps.notifications.models import Notification as N

from .models import PayrollRecord

TWO = Decimal("0.01")


def get_basic_salary(employee):
    return Decimal(employee.basic_salary)


def get_allowances(employee):
    return Decimal(employee.allowances)


def calculate_for(employee, absent_days):
    """Net = Basic + Allowances − (Basic / 30 × absent days)."""
    basic = get_basic_salary(employee)
    allowances = get_allowances(employee)
    deductions = (basic / Decimal(30) * Decimal(absent_days)).quantize(TWO, ROUND_HALF_UP)
    net = (basic + allowances - deductions).quantize(TWO, ROUND_HALF_UP)
    return basic, allowances, deductions, net


def is_processed(month, year):
    return PayrollRecord.objects.filter(month=month, year=year, is_processed=True).exists()


@transaction.atomic
def process_payroll(month, year, by=None):
    """Process payroll for all active employees in one action (UC-02). Uses bulk_create (NFR-P03)."""
    if not 1 <= int(month) <= 12:
        raise ValidationError("Invalid month.")
    if is_processed(month, year):
        raise ValidationError("Payroll for this month has already been processed.")

    employees = list(
        Employee.objects.filter(status=Employee.Status.ACTIVE)
        .select_related("user")
        .annotate(
            absent=Count(
                "attendance_records",
                filter=Q(
                    attendance_records__date__month=month,
                    attendance_records__date__year=year,
                    attendance_records__status=Attendance.Status.ABSENT,
                ),
            )
        )
    )
    if not employees:
        raise ValidationError("There are no active employees to process.")

    now = timezone.now()
    records = []
    for emp in employees:
        basic, allowances, deductions, net = calculate_for(emp, emp.absent)
        records.append(
            PayrollRecord(
                employee=emp, month=month, year=year, basic_salary=basic, allowances=allowances,
                deductions=deductions, net_salary=net, absent_days=emp.absent,
                is_processed=True, processed_at=now,
            )
        )
    PayrollRecord.objects.bulk_create(records)

    import calendar

    label = f"{calendar.month_name[int(month)]} {year}"
    notes = [
        N(user=e.user, title="Payslip available", kind=Notification.Kind.PAYROLL,
          message=f"Your payslip for {label} is ready to download.", link=reverse("payroll:my"))
        for e in employees if e.user
    ]
    N.objects.bulk_create(notes)
    totals = PayrollRecord.objects.filter(month=month, year=year).aggregate(
        gross=Sum("basic_salary"), allowances=Sum("allowances"), deductions=Sum("deductions"), net=Sum("net_salary")
    )
    AuditLog.log(by, "PAYROLL_PROCESS", f"{label}: {len(records)} employees, net {totals['net']}")
    return {"count": len(records), "label": label, **totals}


@transaction.atomic
def amend_record(record, allowances=None, deductions=None, by=None):
    """Locked records are never edited; an amendment creates a new linked record."""
    new = PayrollRecord(
        employee=record.employee, month=record.month, year=record.year,
        basic_salary=record.basic_salary,
        allowances=Decimal(allowances) if allowances is not None else record.allowances,
        deductions=Decimal(deductions) if deductions is not None else record.deductions,
        absent_days=record.absent_days, supersedes=record,
    )
    new.calculate_net()
    new.lock()
    new.save()
    AuditLog.log(by, "PAYROLL_AMEND", f"{record} -> new record #{new.pk}")
    return new


def latest_records_qs():
    """Records that are not superseded by an amendment."""
    return PayrollRecord.objects.filter(amendments__isnull=True)
