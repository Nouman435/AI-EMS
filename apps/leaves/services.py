"""Leave Management component (SDD 5.3)."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from apps.accounts.models import AuditLog, Role
from apps.notifications.models import Notification
from apps.notifications.services import notify_many, send_inapp_notification

from .models import LeaveApplication


def validate_leave_request(employee, leave_type, start_date, end_date):
    if leave_type not in LeaveApplication.LeaveType.values:
        raise ValidationError("Invalid leave type. Choose Annual, Medical or Emergency.")
    if not start_date or not end_date:
        raise ValidationError("Start and end dates are required.")
    if end_date < start_date:
        raise ValidationError("Invalid date range: end date is before start date.")
    duration = (end_date - start_date).days + 1
    balance = employee.get_leave_balance()
    if balance.total == 0:
        raise ValidationError("You have no remaining leave balance. Please contact HR.")
    pending_days = sum(
        a.get_duration()
        for a in employee.leave_applications.filter(status=LeaveApplication.Status.PENDING, leave_type=leave_type)
    )
    if balance.remaining(leave_type) < duration + pending_days:
        raise ValidationError("Insufficient leave balance.")
    overlap = employee.leave_applications.exclude(status=LeaveApplication.Status.REJECTED).filter(
        start_date__lte=end_date, end_date__gte=start_date
    )
    if overlap.exists():
        raise ValidationError("You already have a leave application covering these dates.")
    return duration


@transaction.atomic
def apply_leave(employee, leave_type, start_date, end_date, reason, via_chatbot=False):
    """Validate, create a Pending application and notify the department manager(s)."""
    validate_leave_request(employee, leave_type, start_date, end_date)
    app = LeaveApplication.objects.create(
        employee=employee,
        leave_type=leave_type,
        start_date=start_date,
        end_date=end_date,
        reason=reason or "Submitted via AI assistant",
        via_chatbot=via_chatbot,
    )
    notify_many(
        employee.get_managers(),
        "New leave request",
        f"{employee.get_full_name()} requested {app.get_duration()} day(s) of {leave_type} leave "
        f"({start_date:%d %b} – {end_date:%d %b %Y}).",
        kind=Notification.Kind.LEAVE,
        link=reverse("leaves:manage"),
        email=True,
    )
    return app


def can_review(user, application):
    """Managers may action requests from their own department; HR/Admin may action any. Never your own."""
    reviewer = user.employee_profile
    if reviewer and reviewer.pk == application.employee_id:
        return False
    if user.is_superuser or user.role in (Role.HR, Role.ADMIN):
        return True
    if user.role == Role.MANAGER and reviewer:
        return reviewer.department_id == application.employee.department_id
    return False


def _decide(application, user, comment, approve):
    if application.status != LeaveApplication.Status.PENDING:
        raise ValidationError("This application has already been processed.")
    if not can_review(user, application):
        raise ValidationError("You cannot action leave requests outside your department.")
    reviewer = user.employee_profile
    if approve:
        balance = application.employee.get_leave_balance()
        if balance.remaining(application.leave_type) < application.get_duration():
            raise ValidationError("Insufficient leave balance.")
        application.approve(comment, reviewer)
    else:
        application.reject(comment, reviewer)
    verb = "approved" if approve else "rejected"
    msg = f"Your {application.leave_type} leave ({application.start_date:%d %b} – {application.end_date:%d %b %Y}) was {verb}."
    if comment:
        msg += f' Comment: "{comment}"'
    if application.employee.user:
        send_inapp_notification(
            application.employee.user, f"Leave {verb}", msg, Notification.Kind.LEAVE, reverse("leaves:my"), email=True
        )
    AuditLog.log(user, f"LEAVE_{verb.upper()}", str(application))
    return application


def approve_leave(application, user, comment=""):
    return _decide(application, user, comment, approve=True)


def reject_leave(application, user, comment=""):
    return _decide(application, user, comment, approve=False)
