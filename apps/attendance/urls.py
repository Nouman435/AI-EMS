from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("mark/", views.attendance_mark, name="mark"),
    path("report/", views.attendance_report, name="report"),
    path("export/", views.attendance_export_csv, name="export"),
    path("my/", views.my_attendance, name="my"),
]
