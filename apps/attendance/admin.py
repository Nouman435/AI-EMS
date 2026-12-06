from django.contrib import admin

from .models import Attendance


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "date", "status", "remarks")
    list_filter = ("status", "date")
    date_hierarchy = "date"
