from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.accounts.forms import BootstrapMixin
from apps.accounts.models import Role, User

from .models import Department, Employee
from .services import normalize_cnic

ALLOWED_DOC_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".doc", ".docx")


class EmployeeForm(BootstrapMixin, forms.ModelForm):
    OTHER_DESIGNATION = "__other__"

    role = forms.ChoiceField(choices=[(Role.EMPLOYEE, "Employee")], initial=Role.EMPLOYEE,
                             help_text="Existing employees can be promoted to Department Manager.")
    designation = forms.ChoiceField(choices=[("", "Select a department first")])
    custom_designation = forms.CharField(max_length=100, required=False, label="Enter designation")
    initial_password = forms.CharField(
        label="Temporary password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    confirm_initial_password = forms.CharField(
        label="Confirm password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = Employee
        fields = ["first_name", "last_name", "cnic", "email", "contact_number", "department", "designation",
                  "salary_grade", "joining_date", "document"]
        widgets = {
            "joining_date": forms.DateInput(attrs={"type": "date"}),
            "cnic": forms.TextInput(attrs={"placeholder": "31202-1234567-1"}),
            "contact_number": forms.TextInput(attrs={"placeholder": "03xx-xxxxxxx"}),
        }

    def __init__(self, *args, **kwargs):
        department_queryset = kwargs.pop("department_queryset", None)
        super().__init__(*args, **kwargs)
        if department_queryset is not None:
            self.fields["department"].queryset = department_queryset

        department_ids = list(self.fields["department"].queryset.values_list("pk", flat=True))
        designation_options = {str(department_id): [] for department_id in department_ids}
        designations = (
            Employee.objects.filter(department_id__in=department_ids, status=Employee.Status.ACTIVE)
            .order_by("designation")
            .values_list("department_id", "designation")
            .distinct()
        )
        for department_id, designation in designations:
            if designation not in designation_options[str(department_id)]:
                designation_options[str(department_id)].append(designation)

        current_department_id = self.data.get(self.add_prefix("department")) if self.is_bound else (
            self.initial.get("department") or getattr(self.instance, "department_id", None)
        )
        if hasattr(current_department_id, "pk"):
            current_department_id = current_department_id.pk
        current_designation = getattr(self.instance, "designation", "")
        if self.instance.pk and current_department_id:
            current_options = designation_options.get(str(current_department_id), [])
            if current_designation and current_designation not in current_options:
                current_options.append(current_designation)

        self.designation_options_by_department = designation_options
        designation_choices = [("", "Select designation")]
        designation_choices.extend((designation, designation) for designation in
                                   designation_options.get(str(current_department_id), []))
        designation_choices.append((self.OTHER_DESIGNATION, "Other (enter designation)"))
        self.fields["designation"].choices = designation_choices

        if self.instance.pk and self.instance.user:
            current_role = self.instance.user.role
            choices = [(Role.EMPLOYEE, "Employee"), (Role.MANAGER, "Department Manager")]
            if current_role == Role.HR:
                choices.append((Role.HR, "HR Manager"))
            self.fields["role"].choices = choices
            self.fields["role"].initial = current_role
        if not self.instance.pk:
            self.fields["email"].required = True
            self.fields["email"].help_text = "Used for account notifications."
            self.fields["initial_password"].required = True
            self.fields["confirm_initial_password"].required = True
        self._style()
        self.fields["document"].widget.attrs["class"] = "form-control"
        self.fields["document"].required = False

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("initial_password")
        password_confirmation = cleaned_data.get("confirm_initial_password")
        if password or password_confirmation:
            if password != password_confirmation:
                self.add_error("confirm_initial_password", "The passwords do not match.")
            if password:
                user = User(
                    username=self.instance.employee_code if self.instance.pk else "EMP-NEW",
                    first_name=cleaned_data.get("first_name", ""),
                    last_name=cleaned_data.get("last_name", ""),
                    email=cleaned_data.get("email", ""),
                )
                try:
                    validate_password(password, user)
                except ValidationError as error:
                    self.add_error("initial_password", error)
                if self.instance.pk and self.instance.status != Employee.Status.ACTIVE:
                    self.add_error("initial_password", "Activate this employee before enabling login.")
        if cleaned_data.get("designation") == self.OTHER_DESIGNATION:
            designation = (cleaned_data.get("custom_designation") or "").strip()
            if designation:
                cleaned_data["designation"] = designation
            else:
                self.add_error("custom_designation", "Enter the employee's designation.")
        cleaned_data.pop("custom_designation", None)
        return cleaned_data

    def clean_cnic(self):
        from django.core.exceptions import ValidationError

        cnic = normalize_cnic(self.cleaned_data["cnic"])
        qs = Employee.objects.filter(cnic=cnic)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("An employee with this CNIC already exists.")
        return cnic

    def clean_document(self):
        doc = self.cleaned_data.get("document")
        if doc and hasattr(doc, "name") and not doc.name.lower().endswith(ALLOWED_DOC_EXT):
            raise forms.ValidationError("Unsupported file type. Allowed: PDF, JPG, PNG, DOC, DOCX.")
        if doc and hasattr(doc, "size") and doc.size > 5 * 1024 * 1024:
            raise forms.ValidationError("File too large (max 5 MB).")
        return doc


class DepartmentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name", "head_of_department"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Employee.objects.filter(status=Employee.Status.ACTIVE)
        if self.instance.pk:
            qs = qs.filter(department=self.instance)
        self.fields["head_of_department"].queryset = qs
        self.fields["head_of_department"].required = False
        self._style()
