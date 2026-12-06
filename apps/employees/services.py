"""Employee Management component (SDD 5.1)."""
import re

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import AuditLog, Role, User
from apps.accounts.services import send_activation_email
from apps.leaves.models import LeaveBalance

from .models import Employee


def normalize_cnic(cnic):
    digits = re.sub(r"\D", "", cnic or "")
    if len(digits) != 13:
        raise ValidationError("CNIC must contain exactly 13 digits.")
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


@transaction.atomic
def create_employee(data, role=Role.EMPLOYEE, password=None, created_by=None, request=None):
    """Create an employee, linked account and leave balance; email an activation link if needed."""
    cnic = normalize_cnic(data["cnic"])
    if Employee.objects.filter(cnic=cnic).exists():
        raise ValidationError("An employee with this CNIC already exists.")
    data = {**data, "cnic": cnic}
    username = data.pop("username", None)
    if not data.get("email"):
        raise ValidationError("An email address is required to create an employee account.")
    if password is None and (request is None or role != Role.EMPLOYEE):
        raise ValueError("Passwordless employee accounts require an activation request.")

    employee = Employee.objects.create(**data)
    username = username or employee.employee_code
    user = User.objects.create_user(
        username=username,
        password=password,
        email=employee.email,
        first_name=data["first_name"],
        last_name=data["last_name"],
        role=role,
        is_active=password is not None,
    )
    employee.user = user
    employee.save(update_fields=["user"])
    LeaveBalance.objects.create(employee=employee, annual_remaining=14, medical_remaining=10, emergency_remaining=5)
    AuditLog.log(created_by, "EMPLOYEE_CREATE", f"{employee.employee_code} {employee.get_full_name()}")
    if password is None:
        send_activation_email(user, request)
    return employee, username, password


def deactivate_employee(employee, by=None):
    """Soft delete — history preserved."""
    employee.deactivate()
    AuditLog.log(by, "EMPLOYEE_DEACTIVATE", f"{employee.employee_code} {employee.get_full_name()}")
    return employee
