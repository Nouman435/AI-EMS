"""Notification triggers used by every module (FR-07)."""
import logging

from django.conf import settings
from django.core.mail import send_mail

from .models import Notification

logger = logging.getLogger("apps.notifications")


def send_email_notification(user, subject, message):
    """Send an email via Django's email backend (SMTP in production). Never raises."""
    email = user.email or (user.employee_profile.email if user.employee_profile else "")
    if not email:
        return False
    try:
        send_mail(f"[AI-EMS] {subject}", message, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
        return True
    except Exception as exc:  # email failure must not break the workflow
        logger.warning("Email to %s failed: %s", email, exc)
        return False


def send_inapp_notification(user, title, message, kind=Notification.Kind.SYSTEM, link="", email=False):
    """Create an in-app notification and optionally email the user."""
    if user is None:
        return None
    note = Notification.objects.create(user=user, title=title, message=message, kind=kind, link=link)
    if email:
        send_email_notification(user, title, message)
    return note


def notify_many(users, title, message, kind=Notification.Kind.SYSTEM, link="", email=False):
    return [send_inapp_notification(u, title, message, kind, link, email) for u in users]
