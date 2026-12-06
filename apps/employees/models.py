"""Employee and Department models (FR-01)."""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

cnic_validator = RegexValidator(
    r"^\d{5}-?\d{7}-?\d$", "CNIC must be 13 digits (e.g. 31202-1234567-1)."
)

# Salary grade table: grade -> (basic salary, monthly allowances), in PKR.
SALARY_GRADES = {
    "G1": (40000, 5000),
    "G2": (55000, 8000),
    "G3": (70000, 10000),
    "G4": (90000, 15000),
    "G5": (120000, 20000),
    "G6": (160000, 30000),
}
SALARY_GRADE_CHOICES = [(g, f"{g} (Basic {b:,} + Allow. {a:,})") for g, (b, a) in SALARY_GRADES.items()]


class Department(models.Model):
    """An organizational unit that contains many employees."""

    name = models.CharField(max_length=100, unique=True)
    head_of_department = models.ForeignKey(
        "Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="headed_departments"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_active_employees(self):
        return self.employees.filter(status=Employee.Status.ACTIVE)


class Employee(models.Model):
    """Central entity of AI-EMS. Deactivation is a soft delete (status=Inactive)."""

    class Status(models.TextChoices):
        ACTIVE = "Active", "Active"
        INACTIVE = "Inactive", "Inactive"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="employee"
    )
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    cnic = models.CharField(max_length=15, unique=True, validators=[cnic_validator])
    email = models.EmailField(blank=True)
    designation = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees")
    salary_grade = models.CharField(max_length=10, choices=SALARY_GRADE_CHOICES)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    joining_date = models.DateField()
    contact_number = models.CharField(max_length=15, blank=True, null=True)
    document = models.FileField(upload_to="employee_docs/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["first_name", "last_name"]
        indexes = [models.Index(fields=["status"]), models.Index(fields=["designation"])]

    def __str__(self):
        return self.get_full_name()

    @property
    def employee_code(self):
        return f"EMP-{self.pk:04d}" if self.pk else "EMP-NEW"

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper()

    def deactivate(self):
        """Soft delete: keep history, block login."""
        self.status = self.Status.INACTIVE
        self.save(update_fields=["status"])
        if self.user:
            self.user.is_active = False
            self.user.save(update_fields=["is_active"])

    def activate(self):
        self.status = self.Status.ACTIVE
        self.save(update_fields=["status"])
        if self.user:
            self.user.is_active = True
            self.user.save(update_fields=["is_active"])

    def get_leave_balance(self):
        from apps.leaves.models import LeaveBalance

        balance, _ = LeaveBalance.objects.get_or_create(employee=self)
        return balance

    @property
    def basic_salary(self):
        return SALARY_GRADES.get(self.salary_grade, (0, 0))[0]

    @property
    def allowances(self):
        return SALARY_GRADES.get(self.salary_grade, (0, 0))[1]

    def get_managers(self):
        """Users who should action this employee's requests: the department head and
        department managers (excluding the employee themself). Falls back to HR."""
        from apps.accounts.models import Role, User

        users = set()
        head = self.department.head_of_department
        if head and head.user and head.pk != self.pk:
            users.add(head.user)
        for u in User.objects.filter(role=Role.MANAGER, is_active=True, employee__department=self.department):
            if u.employee.pk != self.pk:
                users.add(u)
        if not users:
            users.update(User.objects.filter(role=Role.HR, is_active=True))
        return list(users)
