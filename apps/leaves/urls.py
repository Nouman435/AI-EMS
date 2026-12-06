from django.urls import path

from . import views

app_name = "leaves"

urlpatterns = [
    path("apply/", views.leave_my, name="my"),
    path("list/", views.leave_manage, name="manage"),
    path("<int:pk>/approve/", views.leave_decide, {"decision": "approve"}, name="approve"),
    path("<int:pk>/reject/", views.leave_decide, {"decision": "reject"}, name="reject"),
    path("<int:pk>/cancel/", views.leave_cancel, name="cancel"),
]
