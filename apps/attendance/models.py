"""Attendance model (FR-02)."""
from django.db import models

from apps.employees.models import Employee


class Attendance(models.Model):
    """One record per employee per date (unique constraint)."""

    class Status(models.TextChoices):
        PRESENT = "Present", "Present"
        ABSENT = "Absent", "Absent"
        LATE = "Late", "Late"
        HALF_DAY = "Half-Day", "Half-Day"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance_records")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["employee", "date"], name="unique_attendance_per_day")]

    def __str__(self):
        return f"{self.employee} {self.date} {self.status}"

    @classmethod
    def mark(cls, employee, date, status, remarks=""):
        """Create or replace the record for (employee, date)."""
        obj, _ = cls.objects.update_or_create(
            employee=employee, date=date, defaults={"status": status, "remarks": remarks or ""}
        )
        return obj

    @classmethod
    def get_monthly_summary(cls, employee, month, year):
        """Return {Present: N, Absent: N, Late: N, Half-Day: N, total: N}."""
        summary = {s.value: 0 for s in cls.Status}
        qs = cls.objects.filter(employee=employee, date__month=month, date__year=year)
        for row in qs.values("status").annotate(n=models.Count("id")):
            summary[row["status"]] = row["n"]
        summary["total"] = sum(summary.values())
        return summary
