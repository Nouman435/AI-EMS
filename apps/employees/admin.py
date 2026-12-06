from django.contrib import admin

from .models import Department, Employee


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "head_of_department")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("employee_code", "first_name", "last_name", "department", "designation", "salary_grade", "status")
    list_filter = ("department", "status", "salary_grade")
    search_fields = ("first_name", "last_name", "cnic", "email")
