"""AI-EMS URL configuration (SDD Appendix C)."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.dashboard.views import root

admin.site.site_header = "AI-EMS Administration"
admin.site.site_title = "AI-EMS Admin"

urlpatterns = [
    path("", root, name="root"),
    path("django-admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("employees/", include("apps.employees.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("leaves/", include("apps.leaves.urls")),
    path("payroll/", include("apps.payroll.urls")),
    path("performance/", include("apps.performance.urls")),
    path("ai/", include("apps.ai_agent.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "apps.dashboard.errors.permission_denied"
handler404 = "apps.dashboard.errors.not_found"
