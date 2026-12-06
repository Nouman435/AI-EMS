"""In-app notifications (FR-07)."""
from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        LEAVE = "leave", "Leave"
        PAYROLL = "payroll", "Payroll"
        PERFORMANCE = "performance", "Performance"
        SYSTEM = "system", "System"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    message = models.TextField()
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SYSTEM)
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} – {self.title}"

    @property
    def icon(self):
        return {
            "leave": "bi-calendar2-check",
            "payroll": "bi-cash-coin",
            "performance": "bi-graph-up-arrow",
        }.get(self.kind, "bi-bell")
