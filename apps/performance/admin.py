from django.contrib import admin

from .models import PerformanceReview, ReviewCycle


@admin.register(ReviewCycle)
class ReviewCycleAdmin(admin.ModelAdmin):
    list_display = ("name", "start_date", "end_date")


@admin.register(PerformanceReview)
class PerformanceReviewAdmin(admin.ModelAdmin):
    list_display = ("employee", "cycle", "reviewer", "overall_score", "submitted_at")
    list_filter = ("cycle",)
