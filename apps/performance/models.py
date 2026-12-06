"""Performance appraisal models (FR-05)."""
from django.db import models
from django.utils import timezone

from apps.employees.models import Department, Employee

DEFAULT_KPIS = ["Quality of Work", "Punctuality", "Teamwork", "Communication", "Initiative"]


class ReviewCycle(models.Model):
    """A review period created by HR and assigned to departments."""

    name = models.CharField(max_length=100, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    departments = models.ManyToManyField(Department, related_name="review_cycles")
    kpis = models.JSONField(default=list, help_text="List of KPI names rated in this cycle")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.name

    @property
    def status(self):
        today = timezone.localdate()
        if today < self.start_date:
            return "Upcoming"
        if today > self.end_date:
            return "Closed"
        return "Active"

    @property
    def is_closed(self):
        return self.status == "Closed"

    def eligible_employees(self):
        return Employee.objects.filter(department__in=self.departments.all(), status=Employee.Status.ACTIVE)

    def completion(self):
        total = self.eligible_employees().count()
        done = self.reviews.values("employee").distinct().count()
        pct = round(done / total * 100) if total else 0
        return {"total": total, "done": done, "pct": pct}


class PerformanceReview(models.Model):
    """KPI ratings (1-5) plus written feedback for an employee in a cycle."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="performance_reviews")
    reviewer = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="reviews_given")
    cycle = models.ForeignKey(ReviewCycle, on_delete=models.CASCADE, related_name="reviews")
    kpi_scores = models.JSONField()
    overall_score = models.FloatField()
    feedback = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [models.UniqueConstraint(fields=["employee", "cycle"], name="one_review_per_cycle")]

    def __str__(self):
        return f"{self.employee} – {self.cycle} ({self.overall_score:.2f})"

    def calculate_overall_score(self):
        values = [float(v) for v in (self.kpi_scores or {}).values()]
        self.overall_score = round(sum(values) / len(values), 2) if values else 0.0
        return self.overall_score

    @property
    def rating_label(self):
        s = self.overall_score
        if s >= 4.5:
            return "Outstanding"
        if s >= 3.5:
            return "Exceeds Expectations"
        if s >= 2.5:
            return "Meets Expectations"
        if s >= 1.5:
            return "Needs Improvement"
        return "Unsatisfactory"
