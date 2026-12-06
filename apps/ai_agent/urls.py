from django.urls import path

from . import views

app_name = "ai_agent"

urlpatterns = [
    path("chat/", views.chat_endpoint, name="chat"),
    path("chat/clear/", views.chat_clear, name="clear"),
    path("chat/history/", views.chat_history, name="history"),
    path("logs/", views.chat_logs, name="logs"),
]
