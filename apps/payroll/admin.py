from django.contrib import admin

from .models import PayrollRecord


@admin.register(PayrollRecord)
class PayrollRecordAdmin(admin.ModelAdmin):
    list_display = ("employee", "month", "year", "basic_salary", "allowances", "deductions", "net_salary", "is_processed")
    list_filter = ("year", "month", "is_processed")

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.is_processed)
