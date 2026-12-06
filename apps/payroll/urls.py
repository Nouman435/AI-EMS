from django.urls import path

from . import views

app_name = "payroll"

urlpatterns = [
    path("process/", views.payroll_process, name="process"),
    path("list/<int:year>/<int:month>/", views.payroll_list, name="list_month"),
    path("my/", views.my_payslips, name="my"),
    path("payslip/<int:pk>/", views.payslip_download, name="payslip"),
    path("amend/<int:pk>/", views.payroll_amend, name="amend"),
]
