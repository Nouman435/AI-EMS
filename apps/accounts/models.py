"""Authentication and RBAC models (FR-08)."""
from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    """The four roles defined in the SRS."""

    ADMIN = "ADMIN", "Admin"
    HR = "HR", "HR Manager"
    MANAGER = "MANAGER", "Department Manager"
    EMPLOYEE = "EMPLOYEE", "Employee"


class User(AbstractUser):
    """Custom user with a role. Passwords use PBKDF2-SHA256 via AbstractUser (NFR-S01)."""

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.EMPLOYEE)

    @property
    def is_admin_role(self):
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def is_hr(self):
        return self.role == Role.HR

    @property
    def is_manager(self):
        return self.role == Role.MANAGER

    @property
    def is_employee_role(self):
        return self.role == Role.EMPLOYEE

    @property
    def employee_profile(self):
        """Return the linked Employee record or None (admins may have none)."""
        return getattr(self, "employee", None)

    def get_display_name(self):
        emp = self.employee_profile
        if emp:
            return emp.get_full_name()
        return self.get_full_name() or self.username

    def initials(self):
        name = self.get_display_name().split()
        return "".join(p[0] for p in name[:2]).upper() or "U"


class AuditLog(models.Model):
    """Records key system actions for the Admin dashboard audit summary."""

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_logs")
    action = models.CharField(max_length=60)
    details = models.TextField(blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.action}"

    @classmethod
    def log(cls, user, action, details=""):
        return cls.objects.create(user=user if user and user.is_authenticated else None, action=action, details=details)
