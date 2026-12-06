"""Leave models (FR-03)."""
from django.db import models, transaction
from django.utils import timezone

from apps.employees.models import Employee


class LeaveBalance(models.Model):
    """Remaining leave days per employee (one row per employee)."""

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name="leave_balance")
    annual_remaining = models.IntegerField(default=14)
    medical_remaining = models.IntegerField(default=10)
    emergency_remaining = models.IntegerField(default=5)

    FIELD_MAP = {"Annual": "annual_remaining", "Medical": "medical_remaining", "Emergency": "emergency_remaining"}

    def __str__(self):
        return f"Balance of {self.employee}"

    def remaining(self, leave_type):
        return getattr(self, self.FIELD_MAP[leave_type])

    def deduct(self, leave_type, days):
        field = self.FIELD_MAP[leave_type]
        setattr(self, field, max(0, getattr(self, field) - days))
        self.save(update_fields=[field])

    def as_dict(self):
        return {"Annual": self.annual_remaining, "Medical": self.medical_remaining, "Emergency": self.emergency_remaining}

    @property
    def total(self):
        return self.annual_remaining + self.medical_remaining + self.emergency_remaining


class LeaveApplication(models.Model):
    """A leave request. Created as Pending; manager approves or rejects."""

    class LeaveType(models.TextChoices):
        ANNUAL = "Annual", "Annual"
        MEDICAL = "Medical", "Medical"
        EMERGENCY = "Emergency", "Emergency"

    class Status(models.TextChoices):
        PENDING = "Pending", "Pending"
        APPROVED = "Approved", "Approved"
        REJECTED = "Rejected", "Rejected"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_applications")
    leave_type = models.CharField(max_length=20, choices=LeaveType.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    manager_comment = models.TextField(blank=True, null=True)
    reviewed_by = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_leaves"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    via_chatbot = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee} {self.leave_type} {self.start_date}→{self.end_date}"

    def get_duration(self):
        return (self.end_date - self.start_date).days + 1

    @transaction.atomic
    def approve(self, comment="", reviewer=None):
        balance = self.employee.get_leave_balance()
        balance.deduct(self.leave_type, self.get_duration())
        self.status = self.Status.APPROVED
        self.manager_comment = comment
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.save()

    def reject(self, comment="", reviewer=None):
        self.status = self.Status.REJECTED
        self.manager_comment = comment
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.save()
