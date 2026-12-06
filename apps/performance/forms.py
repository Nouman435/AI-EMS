from django import forms

from apps.accounts.forms import BootstrapMixin
from apps.employees.models import Department

from .models import DEFAULT_KPIS, ReviewCycle


class ReviewCycleForm(BootstrapMixin, forms.ModelForm):
    departments = forms.ModelMultipleChoiceField(queryset=Department.objects.all(),
                                                 widget=forms.CheckboxSelectMultiple)
    kpi_list = forms.CharField(initial=", ".join(DEFAULT_KPIS), label="KPIs",
                               help_text="Comma-separated KPI names rated 1–5 by managers.")

    class Meta:
        model = ReviewCycle
        fields = ["name", "start_date", "end_date", "departments"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}),
                   "end_date": forms.DateInput(attrs={"type": "date"}),
                   "name": forms.TextInput(attrs={"placeholder": "e.g. Q2 2026"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["departments"].widget.attrs = {"class": "form-check-input"}
        if self.instance.pk:
            self.fields["kpi_list"].initial = ", ".join(self.instance.kpis)

    def clean(self):
        c = super().clean()
        if c.get("start_date") and c.get("end_date") and c["end_date"] < c["start_date"]:
            self.add_error("end_date", "End date must be after the start date.")
        kpis = [k.strip() for k in (c.get("kpi_list") or "").split(",") if k.strip()]
        if not kpis:
            self.add_error("kpi_list", "Add at least one KPI.")
        c["kpis"] = kpis
        return c

    def save(self, commit=True):
        self.instance.kpis = self.cleaned_data["kpis"]
        return super().save(commit)
