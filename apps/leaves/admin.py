from django.contrib import admin

from .models import LeaveApplication, LeaveBalance


@admin.register(LeaveApplication)
class LeaveApplicationAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "start_date", "end_date", "status", "via_chatbot")
    list_filter = ("status", "leave_type", "via_chatbot")


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "annual_remaining", "medical_remaining", "emergency_remaining")
