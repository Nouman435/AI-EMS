from django.urls import path

from . import views

app_name = "performance"

urlpatterns = [
    path("cycles/", views.cycle_list, name="cycles"),
    path("cycles/<int:pk>/", views.cycle_detail, name="cycle_detail"),
    path("team/", views.team_reviews, name="team"),
    path("review/<int:cycle_id>/<int:employee_id>/", views.review_submit, name="review"),
    path("my/", views.my_appraisals, name="my"),
    path("appraisal/<int:pk>/", views.appraisal_view, name="appraisal"),
]
