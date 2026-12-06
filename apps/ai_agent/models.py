"""Chat audit log (FR-06)."""
from django.conf import settings
from django.db import models


class ChatLog(models.Model):
    """Every chatbot exchange is logged here for auditing. No public methods."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_logs")
    user_message = models.TextField()
    ai_response = models.TextField()
    intent_detected = models.CharField(max_length=50, blank=True, null=True)
    provider = models.CharField(max_length=20, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.user} [{self.intent_detected}] {self.timestamp:%Y-%m-%d %H:%M}"
