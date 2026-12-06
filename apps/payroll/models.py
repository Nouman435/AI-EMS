"""Payroll model (FR-04)."""
from decimal import Decimal

from django.db import models
from django.utils import timezone

from apps.employees.models import Employee


class PayrollRecord(models.Model):
    """Monthly salary record. Once processed it is locked and cannot be edited."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="payroll_records")
    month = models.IntegerField()
    year = models.IntegerField()
    basic_salary = models.DecimalField(max_digits=10, decimal_places=2)
    allowances = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_salary = models.DecimalField(max_digits=10, decimal_places=2)
    absent_days = models.IntegerField(default=0)
    is_processed = models.BooleanField(default=False)
    processed_at = models.DateTimeField(null=True, blank=True)
    supersedes = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="amendments",
        help_text="Amendments create a new record pointing at the locked original.",
    )

    class Meta:
        ordering = ["-year", "-month", "employee__first_name"]
        indexes = [models.Index(fields=["year", "month"])]

    def __str__(self):
        return f"{self.employee} {self.month:02d}/{self.year}"

    @property
    def period_label(self):
        import calendar

        return f"{calendar.month_name[self.month]} {self.year}"

    def calculate_net(self):
        self.net_salary = (Decimal(self.basic_salary) + Decimal(self.allowances) - Decimal(self.deductions)).quantize(
            Decimal("0.01")
        )
        return self.net_salary

    def lock(self):
        self.is_processed = True
        self.processed_at = timezone.now()

    def save(self, *args, **kwargs):
        if self.pk:
            original = PayrollRecord.objects.filter(pk=self.pk, is_processed=True).first()
            if original and not kwargs.pop("force_locked", False):
                raise ValueError("Processed payroll records are locked. Create an amendment instead.")
        kwargs.pop("force_locked", None)
        super().save(*args, **kwargs)

    def generate_payslip_pdf(self):
        from .payslip import render_payslip_pdf

        return render_payslip_pdf(self)
