from django.contrib import admin

from .models import ChatLog


@admin.register(ChatLog)
class ChatLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "user", "intent_detected", "provider", "user_message")
    list_filter = ("intent_detected", "provider")
    readonly_fields = [f.name for f in ChatLog._meta.fields]
