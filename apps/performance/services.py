"""Performance Appraisal component (SDD 5.6)."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.notifications.models import Notification
from apps.notifications.services import send_inapp_notification

from .models import PerformanceReview, ReviewCycle


def submit_review(user, employee, cycle, kpi_scores, feedback):
    """Validate department match and 1–5 scores, then store the review with the mean score."""
    reviewer = user.employee_profile
    if reviewer is None:
        raise ValidationError("Only users with an employee profile can submit reviews.")
    if reviewer.pk == employee.pk:
        raise ValidationError("You cannot review yourself.")
    if user.role == Role.MANAGER and reviewer.department_id != employee.department_id:
        raise ValidationError("You cannot review employees outside your department.")
    if not cycle.departments.filter(pk=employee.department_id).exists():
        raise ValidationError("This employee's department is not part of the selected review cycle.")
    if cycle.status != "Active":
        raise ValidationError("Reviews can only be submitted while the cycle is active.")
    if PerformanceReview.objects.filter(employee=employee, cycle=cycle).exists():
        raise ValidationError("A review for this employee already exists in this cycle.")
    if not kpi_scores:
        raise ValidationError("At least one KPI score is required.")
    clean = {}
    for name, score in kpi_scores.items():
        score = int(score)
        if not 1 <= score <= 5:
            raise ValidationError(f"KPI '{name}' must be scored between 1 and 5.")
        clean[name] = score
    if not (feedback or "").strip():
        raise ValidationError("Written feedback is required.")

    review = PerformanceReview(employee=employee, reviewer=reviewer, cycle=cycle, kpi_scores=clean, feedback=feedback)
    review.calculate_overall_score()
    review.save()
    if employee.user:
        send_inapp_notification(
            employee.user, "Performance review submitted",
            f"Your review for {cycle.name} has been submitted. Results are visible after the cycle closes on {cycle.end_date:%d %b %Y}.",
            Notification.Kind.PERFORMANCE, reverse("performance:my"),
        )
    return review


def notify_cycle_started(cycle):
    managers = User.objects.filter(role=Role.MANAGER, is_active=True, employee__department__in=cycle.departments.all())
    for m in managers:
        send_inapp_notification(
            m, "Review cycle active",
            f"Review cycle '{cycle.name}' is open until {cycle.end_date:%d %b %Y}. Please submit reviews for your team.",
            Notification.Kind.PERFORMANCE, reverse("performance:team"), email=True,
        )


def send_review_reminders(days_before=3):
    """Notify managers whose team still has outstanding reviews when a cycle ends within `days_before` days."""
    today = timezone.localdate()
    sent = 0
    for cycle in ReviewCycle.objects.filter(start_date__lte=today, end_date__gte=today,
                                            end_date__lte=today + timedelta(days=days_before)):
        reviewed = set(cycle.reviews.values_list("employee_id", flat=True))
        for dept in cycle.departments.all():
            outstanding = dept.get_active_employees().exclude(pk__in=reviewed).count()
            if not outstanding:
                continue
            for m in User.objects.filter(role=Role.MANAGER, is_active=True, employee__department=dept):
                send_inapp_notification(
                    m, "Review deadline approaching",
                    f"{outstanding} review(s) outstanding in {dept.name} for '{cycle.name}' (ends {cycle.end_date:%d %b}).",
                    Notification.Kind.PERFORMANCE, reverse("performance:team"), email=True,
                )
                sent += 1
    return sent
