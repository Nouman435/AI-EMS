from django import forms
from django.utils import timezone

from apps.accounts.forms import BootstrapMixin

from .models import LeaveApplication


class LeaveApplyForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = LeaveApplication
        fields = ["leave_type", "start_date", "end_date", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 3, "placeholder": "Briefly describe the reason for your leave"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["leave_type"].choices = LeaveApplication.LeaveType.choices
        self.fields["leave_type"].initial = LeaveApplication.LeaveType.ANNUAL
        today = timezone.localdate().isoformat()
        self.fields["start_date"].widget.attrs["min"] = today
        self.fields["end_date"].widget.attrs["min"] = today
        self._style()

    def clean(self):
        cleaned = super().clean()
        s, e = cleaned.get("start_date"), cleaned.get("end_date")
        if s and e and e < s:
            self.add_error("end_date", "Invalid date range: end date is before start date.")
        if s and s < timezone.localdate():
            self.add_error("start_date", "Leave cannot start in the past.")
        return cleaned
