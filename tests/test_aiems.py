"""Automated tests mapped to SRS functional requirements (FR-01..FR-08) and use cases (UC-01..UC-04).

Run with:  python manage.py test tests
"""
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock
from urllib.parse import urlparse

from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.forms import LoginForm
from apps.accounts.models import Role, User
from apps.accounts.views import LoginView, activate_account
from apps.ai_agent import local_engine
from apps.ai_agent.models import ChatLog
from apps.attendance.models import Attendance
from apps.employees.forms import EmployeeForm
from apps.employees.models import Department, Employee
from apps.employees.services import create_employee, deactivate_employee
from apps.employees.views import employee_create
from apps.leaves.models import LeaveApplication
from apps.leaves.services import apply_leave, approve_leave, reject_leave
from apps.notifications.models import Notification
from apps.payroll.models import PayrollRecord
from apps.payroll.services import amend_record, process_payroll
from apps.performance.models import ReviewCycle
from apps.performance.services import submit_review

PW = "Test@12345"
TEMP_PASSWORD = "N7!qR2#vM8$kP4"


class LoginFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", "admin@example.com", PW, role=Role.ADMIN)
        cls.hr = User.objects.create_user("hr", "hr@example.com", PW, role=Role.HR)
        cls.manager = User.objects.create_user("manager", "manager@example.com", PW, role=Role.MANAGER)
        cls.employee = User.objects.create_user("employee", "employee@example.com", PW, role=Role.EMPLOYEE)

    def test_anonymous_root_redirects_to_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("accounts:login"))

    def test_authenticated_root_logs_out_and_redirects_to_login(self):
        self.client.force_login(self.admin)

        response = self.client.get("/")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_screen_has_no_role_selector_or_quick_login(self):
        request = RequestFactory().get(reverse("accounts:login"))
        request.user = AnonymousUser()
        request.session = {}
        response = LoginView.as_view()(request)
        response.render()
        page = response.content.decode()
        self.assertIn('name="username"', page)
        self.assertIn('name="password"', page)
        self.assertIn('images/welcome-back-hrms.png', page)
        self.assertNotIn("accounts:demo_login", page)
        self.assertNotIn("Demo accounts", page)

    def test_registration_is_not_public(self):
        response = self.client.get(reverse("accounts:register"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("accounts:login") + "?next=/accounts/register/")

    def test_regular_login_uses_database_role_and_redirects_to_dashboard(self):
        response = self.client.post(reverse("accounts:login"), {"username": "hr", "password": PW})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("dashboard:home"))
        self.assertEqual(str(self.client.session["_auth_user_id"]), str(self.hr.pk))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.eng = Department.objects.create(name="Engineering")
        cls.fin = Department.objects.create(name="Finance")
        today = timezone.localdate()

        def mk(first, cnic, dept, role, grade="G3"):
            emp, _, _ = create_employee({
                "first_name": first, "last_name": "Test", "cnic": cnic, "designation": "Staff",
                "department": dept, "salary_grade": grade, "joining_date": today - timedelta(days=400),
                "email": f"{first.lower()}@x.com", "username": first.lower()}, role=role, password=PW)
            return emp

        cls.hr = mk("Hana", "1111111111111", cls.fin, Role.HR, "G5")
        cls.mgr = mk("Mona", "2222222222222", cls.eng, Role.MANAGER, "G6")
        cls.emp = mk("Eli", "3333333333333", cls.eng, Role.EMPLOYEE, "G3")
        cls.other = mk("Omar", "4444444444444", cls.fin, Role.EMPLOYEE, "G2")
        cls.eng.head_of_department = cls.mgr
        cls.eng.save()

    def login(self, emp):
        self.client.login(username=emp.user.username, password=PW)


class EmployeeTests(Base):  # FR-01
    def test_designation_options_follow_selected_department(self):
        self.other.designation = "Accountant"
        self.other.save(update_fields=["designation"])

        engineering_form = EmployeeForm(initial={"department": self.eng.pk})
        finance_form = EmployeeForm(initial={"department": self.fin.pk})
        engineering_designations = dict(engineering_form.fields["designation"].choices)
        finance_designations = dict(finance_form.fields["designation"].choices)

        self.assertIn("Staff", engineering_designations)
        self.assertNotIn("Accountant", engineering_designations)
        self.assertIn("Accountant", finance_designations)
        self.assertIn(EmployeeForm.OTHER_DESIGNATION, finance_designations)

    def test_create_sets_default_leave_balance_and_login(self):
        b = self.emp.get_leave_balance()
        self.assertEqual((b.annual_remaining, b.medical_remaining, b.emergency_remaining), (14, 10, 5))
        self.assertEqual(self.emp.cnic, "33333-3333333-3")
        self.assertTrue(self.emp.user.check_password(PW))

    def test_duplicate_cnic_rejected(self):
        with self.assertRaisesMessage(ValidationError, "An employee with this CNIC already exists."):
            create_employee({"first_name": "X", "last_name": "Y", "cnic": "33333-3333333-3", "designation": "a",
                             "department": self.eng, "salary_grade": "G1", "joining_date": date.today()})

    def test_deactivate_is_soft_delete(self):
        Attendance.mark(self.other, date.today(), "Present")
        deactivate_employee(self.other)
        self.other.refresh_from_db()
        self.assertEqual(self.other.status, "Inactive")
        self.assertFalse(self.other.user.is_active)
        self.assertEqual(self.other.attendance_records.count(), 1)

    def test_inactive_employee_profile_cannot_authenticate(self):
        self.other.status = Employee.Status.INACTIVE
        self.other.save(update_fields=["status"])
        self.other.user.is_active = True
        self.other.user.save(update_fields=["is_active"])
        request = RequestFactory().post(reverse("accounts:login"))
        form = LoginForm(request, {"username": self.other.user.username, "password": PW})
        self.assertFalse(form.is_valid())
        self.assertIn("inactive", str(form.errors).lower())

    def test_new_employee_gets_employee_code_and_activation_email(self):
        request = RequestFactory().get("/")
        data = {
            "first_name": "New", "last_name": "Hire", "cnic": "5555555555555", "department": self.eng,
            "designation": "Developer", "salary_grade": "G2", "joining_date": date.today(),
            "email": "new.hire@example.com",
        }
        employee, username, password = create_employee(data, created_by=self.hr.user, request=request)
        employee.user.refresh_from_db()
        self.assertEqual(username, employee.employee_code)
        self.assertIsNone(password)
        self.assertFalse(employee.user.is_active)
        self.assertFalse(employee.user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [employee.email])
        activation_url = re.search(r"https?://\S+", mail.outbox[0].body).group()
        activation_path = urlparse(activation_url).path
        self.assertIn(employee.employee_code, mail.outbox[0].body)

        get_request = RequestFactory().get(activation_path)
        get_request.user = AnonymousUser()
        get_request.session = {}
        activation_response = activate_account(get_request, *activation_path.strip("/").split("/")[-2:])
        self.assertEqual(activation_response.status_code, 200)
        self.assertContains(activation_response, "Activate your account")

        post_request = RequestFactory().post(activation_path, {
            "new_password1": "Strong!Password-123",
            "new_password2": "Strong!Password-123",
        })
        post_request.user = AnonymousUser()
        post_request.session = {}
        with mock.patch("apps.accounts.views.messages.success"):
            result = activate_account(post_request, *activation_path.strip("/").split("/")[-2:])
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result["Location"], reverse("accounts:login"))
        employee.user.refresh_from_db()
        self.assertTrue(employee.user.is_active)
        self.assertTrue(employee.user.check_password("Strong!Password-123"))

    def test_hr_can_create_via_view(self):
        self.login(self.hr)
        r = self.client.post(reverse("employees:create"), {
            "first_name": "New", "last_name": "Hire", "cnic": "5555555555555", "department": self.eng.pk,
            "email": "new.hire@example.com", "designation": EmployeeForm.OTHER_DESIGNATION,
            "custom_designation": "Dev", "salary_grade": "G2",
            "joining_date": "2026-01-01", "role": Role.EMPLOYEE,
            "initial_password": TEMP_PASSWORD, "confirm_initial_password": TEMP_PASSWORD})
        self.assertEqual(r.status_code, 302)
        employee = Employee.objects.get(cnic="55555-5555555-5")
        self.assertTrue(employee.user.username.startswith("EMP-"))
        self.assertTrue(employee.user.is_active)
        self.assertTrue(employee.user.check_password(TEMP_PASSWORD))
        self.client.logout()
        self.assertTrue(self.client.login(username=employee.user.username, password=TEMP_PASSWORD))

    def test_modal_creation_errors_return_to_open_modal(self):
        request = RequestFactory().post(reverse("employees:create"), {"from_modal": "1"})
        request.user = self.hr.user
        request.session = {}

        with mock.patch("apps.employees.views.messages.error"), mock.patch(
            "apps.employees.views.render"
        ) as render:
            response = employee_create(request)

        self.assertIs(response, render.return_value)
        self.assertEqual(render.call_args.args[1], "employees/employee_list.html")
        context = render.call_args.args[2]
        self.assertTrue(context["open_add_employee_modal"])
        self.assertTrue(context["form"].errors)

    def test_hr_can_enable_login_for_existing_employee(self):
        self.emp.user.is_active = False
        self.emp.user.set_unusable_password()
        self.emp.user.save(update_fields=["is_active", "password"])
        self.login(self.hr)

        response = self.client.post(reverse("employees:edit", args=[self.emp.pk]), {
            "first_name": self.emp.first_name,
            "last_name": self.emp.last_name,
            "cnic": self.emp.cnic,
            "email": self.emp.email,
            "contact_number": self.emp.contact_number or "",
            "department": self.emp.department_id,
            "designation": self.emp.designation,
            "salary_grade": self.emp.salary_grade,
            "joining_date": self.emp.joining_date.isoformat(),
            "role": Role.EMPLOYEE,
            "initial_password": TEMP_PASSWORD,
            "confirm_initial_password": TEMP_PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        self.emp.user.refresh_from_db()
        self.assertTrue(self.emp.user.is_active)
        self.assertTrue(self.emp.user.check_password(TEMP_PASSWORD))
        self.client.logout()
        self.assertTrue(self.client.login(username=self.emp.user.username, password=TEMP_PASSWORD))

    def test_manager_can_add_employee_to_own_department(self):
        self.login(self.mgr)
        list_response = self.client.get(reverse("employees:list"))
        self.assertContains(list_response, "Add Employee")
        self.assertContains(
            list_response,
            '<button type="button" class="btn btn-primary ms-auto" '
            'data-bs-toggle="modal" data-bs-target="#addEmployee"',
        )
        page_html = list_response.content.decode()
        self.assertNotIn(f'href="{reverse("employees:create")}"', page_html)
        self.assertLess(page_html.index("</main>"), page_html.index('id="addEmployee"'))
        self.assertContains(list_response, "Save employee")

        response = self.client.post(reverse("employees:create"), {
            "first_name": "Team", "last_name": "Hire", "cnic": "6666666666666",
            "department": self.eng.pk, "email": "team.hire@example.com",
            "designation": EmployeeForm.OTHER_DESIGNATION, "custom_designation": "Team Analyst",
            "salary_grade": "G2", "joining_date": "2026-01-01", "role": Role.EMPLOYEE,
            "initial_password": TEMP_PASSWORD, "confirm_initial_password": TEMP_PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        employee = Employee.objects.get(cnic="66666-6666666-6")
        self.assertEqual(employee.department, self.eng)
        self.assertEqual(employee.designation, "Team Analyst")
        self.assertEqual(employee.user.role, Role.EMPLOYEE)
        self.assertTrue(employee.user.is_active)
        self.assertTrue(employee.user.check_password(TEMP_PASSWORD))

    def test_manager_cannot_add_employee_to_another_department(self):
        self.login(self.mgr)
        response = self.client.post(reverse("employees:create"), {
            "first_name": "Outside", "last_name": "Hire", "cnic": "7777777777777",
            "department": self.fin.pk, "email": "outside.hire@example.com",
            "designation": EmployeeForm.OTHER_DESIGNATION, "custom_designation": "Analyst",
            "salary_grade": "G2", "joining_date": "2026-01-01", "role": Role.EMPLOYEE,
            "initial_password": TEMP_PASSWORD, "confirm_initial_password": TEMP_PASSWORD,
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Employee.objects.filter(cnic="77777-7777777-7").exists())

    def test_search_filter(self):
        self.login(self.hr)
        r = self.client.get(reverse("employees:list"), {"q": "Omar"})
        self.assertContains(r, "Omar Test")
        self.assertNotContains(r, "Eli Test")


class AttendanceTests(Base):  # FR-02
    def test_duplicate_is_replaced(self):
        d = date(2026, 3, 2)
        Attendance.mark(self.emp, d, "Present")
        Attendance.mark(self.emp, d, "Late", "traffic")
        self.assertEqual(Attendance.objects.filter(employee=self.emp, date=d).count(), 1)
        self.assertEqual(Attendance.objects.get(employee=self.emp, date=d).status, "Late")

    def test_monthly_summary(self):
        for i, s in enumerate(["Present", "Present", "Absent", "Late", "Half-Day"]):
            Attendance.mark(self.emp, date(2026, 3, 2 + i), s)
        s = Attendance.get_monthly_summary(self.emp, 3, 2026)
        self.assertEqual((s["Present"], s["Absent"], s["Late"], s["Half-Day"], s["total"]), (2, 1, 1, 1, 5))

    def test_batch_save_and_csv(self):
        self.login(self.hr)
        today = timezone.localdate()
        data = {"date": today.isoformat(), f"status_{self.emp.pk}": "Absent", f"remarks_{self.emp.pk}": "sick"}
        self.client.post(reverse("attendance:mark"), data)
        self.assertEqual(Attendance.objects.get(employee=self.emp, date=today).status, "Absent")
        r = self.client.get(reverse("attendance:export"), {"month": today.month, "year": today.year})
        self.assertEqual(r["Content-Type"], "text/csv")
        self.assertIn("Eli Test", r.content.decode())


class LeaveTests(Base):  # FR-03, UC-03
    def future(self, days):
        return timezone.localdate() + timedelta(days=days)

    def test_apply_notifies_manager(self):
        app = apply_leave(self.emp, "Annual", self.future(5), self.future(7), "trip")
        self.assertEqual(app.status, "Pending")
        self.assertEqual(app.get_duration(), 3)
        self.assertTrue(Notification.objects.filter(user=self.mgr.user, kind="leave").exists())

    def test_insufficient_balance(self):
        with self.assertRaisesMessage(ValidationError, "Insufficient leave balance."):
            apply_leave(self.emp, "Emergency", self.future(1), self.future(10), "x")

    def test_invalid_range(self):
        with self.assertRaises(ValidationError):
            apply_leave(self.emp, "Annual", self.future(5), self.future(2), "x")

    def test_approve_deducts_balance_and_notifies(self):
        app = apply_leave(self.emp, "Medical", self.future(3), self.future(4), "x")
        approve_leave(app, self.mgr.user, "Get well")
        self.assertEqual(self.emp.get_leave_balance().medical_remaining, 8)
        self.assertTrue(Notification.objects.filter(user=self.emp.user, title="Leave approved").exists())

    def test_reject_keeps_balance(self):
        app = apply_leave(self.emp, "Annual", self.future(3), self.future(3), "x")
        reject_leave(app, self.mgr.user, "busy")
        self.assertEqual(self.emp.get_leave_balance().annual_remaining, 14)

    def test_manager_cannot_action_other_department(self):
        app = apply_leave(self.other, "Annual", self.future(3), self.future(3), "x")
        with self.assertRaises(ValidationError):
            approve_leave(app, self.mgr.user)


class PayrollTests(Base):  # FR-04, UC-02
    def test_net_salary_formula(self):
        for d in (2, 3):
            Attendance.mark(self.emp, date(2026, 3, d), "Absent")
        process_payroll(3, 2026)
        r = PayrollRecord.objects.get(employee=self.emp, month=3, year=2026)
        # G3: basic 70,000 + 10,000 allowances − 70,000/30*2
        self.assertEqual(r.deductions, Decimal("4666.67"))
        self.assertEqual(r.net_salary, Decimal("75333.33"))
        self.assertTrue(r.is_processed)

    def test_only_active_and_no_duplicates(self):
        deactivate_employee(self.other)
        result = process_payroll(3, 2026)
        self.assertEqual(result["count"], 3)
        with self.assertRaisesMessage(ValidationError, "Payroll for this month has already been processed."):
            process_payroll(3, 2026)

    def test_records_locked_and_amendment(self):
        process_payroll(3, 2026)
        r = PayrollRecord.objects.get(employee=self.emp, month=3, year=2026)
        r.allowances = 1
        with self.assertRaises(ValueError):
            r.save()
        new = amend_record(PayrollRecord.objects.get(pk=r.pk), allowances="20000")
        self.assertEqual(new.supersedes_id, r.pk)

    def test_payslip_pdf_and_access_control(self):
        process_payroll(3, 2026)
        mine = PayrollRecord.objects.get(employee=self.emp)
        theirs = PayrollRecord.objects.get(employee=self.other)
        self.login(self.emp)
        r = self.client.get(reverse("payroll:payslip", args=[mine.pk]))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(reverse("payroll:payslip", args=[theirs.pk])).status_code, 403)

    def test_employees_notified(self):
        process_payroll(3, 2026)
        self.assertTrue(Notification.objects.filter(user=self.emp.user, kind="payroll").exists())


class PerformanceTests(Base):  # FR-05, UC-04
    def setUp(self):
        t = timezone.localdate()
        self.cycle = ReviewCycle.objects.create(name="Q", start_date=t - timedelta(days=1),
                                                end_date=t + timedelta(days=5), kpis=["A", "B", "C"])
        self.cycle.departments.set([self.eng, self.fin])

    def test_overall_is_mean(self):
        r = submit_review(self.mgr.user, self.emp, self.cycle, {"A": 4, "B": 3, "C": 5}, "good")
        self.assertEqual(r.overall_score, 4.0)

    def test_department_mismatch(self):
        with self.assertRaisesMessage(ValidationError, "You cannot review employees outside your department."):
            submit_review(self.mgr.user, self.other, self.cycle, {"A": 4}, "x")

    def test_score_range(self):
        with self.assertRaises(ValidationError):
            submit_review(self.mgr.user, self.emp, self.cycle, {"A": 6}, "x")


class ChatbotTests(Base):  # FR-06, UC-01
    def chat(self, emp, msg):
        self.login(emp)
        r = self.client.post(reverse("ai_agent:chat"), json.dumps({"message": msg}), content_type="application/json")
        return r.json()

    @override_settings(AI_PROVIDER="local")
    def test_balance_query(self):
        d = self.chat(self.emp, "How many leaves do I have left?")
        self.assertEqual(d["intent"], "QUERY_BALANCE")
        self.assertIn("14 Annual", d["reply"])
        self.assertTrue(ChatLog.objects.filter(user=self.emp.user, intent_detected="QUERY_BALANCE").exists())

    @override_settings(AI_PROVIDER="local")
    def test_apply_leave_via_chat(self):
        target = timezone.localdate() + timedelta(days=10)
        d = self.chat(self.emp, f"Apply leave for {target:%d %B %Y}")
        self.assertEqual(d["intent"], "LEAVE_APPLY")
        self.assertIn("has been submitted", d["reply"])
        app = LeaveApplication.objects.get(employee=self.emp)
        self.assertEqual((app.start_date, app.status, app.via_chatbot), (target, "Pending", True))

    @override_settings(AI_PROVIDER="local")
    def test_payslip_query(self):
        process_payroll(3, 2026)
        d = self.chat(self.emp, "Show my salary for March 2026")
        self.assertIn("PKR 80,000", d["reply"])

    @override_settings(AI_PROVIDER="local")
    def test_hr_absent_summary_rbac(self):
        Attendance.mark(self.other, timezone.localdate(), "Absent")
        self.assertIn("1 employee(s) are marked absent", self.chat(self.hr, "How many employees are absent today?")["reply"])
        self.assertIn("only available to HR", self.chat(self.emp, "How many employees are absent today?")["reply"])

    @override_settings(AI_PROVIDER="local")
    def test_manager_can_query_employee_employment_status(self):
        deactivate_employee(self.emp)
        result = self.chat(self.mgr, "what is the current status of employes")
        self.assertEqual(result["intent"], "HR_SUMMARY")
        self.assertIn("1 active", result["reply"])
        self.assertIn("1 inactive", result["reply"])

    @override_settings(AI_PROVIDER="local")
    def test_employee_cannot_query_team_employment_status(self):
        result = self.chat(self.emp, "what is the current status of employees")
        self.assertEqual(result["intent"], "HR_SUMMARY")
        self.assertIn("only available to HR and managers", result["reply"])

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test")
    def test_llm_unavailable_falls_back_to_local_engine(self):
        import requests

        with mock.patch("apps.ai_agent.llm.requests.post", side_effect=requests.ConnectionError("down")):
            d = self.chat(self.emp, "How many leaves do I have left?")
        self.assertTrue(d["degraded"])
        self.assertEqual(d["intent"], "QUERY_BALANCE")
        self.assertIn("Offline answer: You have 14 Annual", d["reply"])
        self.assertTrue(ChatLog.objects.filter(user=self.emp.user, provider="openai-fallback").exists())

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test")
    def test_llm_leave_action_executed_by_backend(self):
        target = (timezone.localdate() + timedelta(days=12)).isoformat()
        payload = {"choices": [{"message": {"content": json.dumps({
            "intent": "LEAVE_APPLY", "response": "ok",
            "action": {"leave_type": "Annual", "start_date": target, "end_date": target, "reason": "x"}})}}]}
        resp = mock.Mock(status_code=200, json=lambda: payload, raise_for_status=lambda: None)
        with mock.patch("apps.ai_agent.llm.requests.post", return_value=resp):
            d = self.chat(self.emp, "leave please")
        self.assertTrue(d["action_done"])
        self.assertEqual(LeaveApplication.objects.filter(employee=self.emp).count(), 1)

    @override_settings(GEMINI_API_KEY="test-gemini-key", GEMINI_MODEL="gemini-3.6-flash")
    def test_gemini_uses_api_key_header_and_json_mode(self):
        from apps.ai_agent.llm import call_gemini

        payload = {"candidates": [{"content": {"parts": [{"text": '{"intent":"GREETING","response":"Hi","action":null}'}]}}]}
        resp = mock.Mock(status_code=200, json=lambda: payload, raise_for_status=lambda: None)
        with mock.patch("apps.ai_agent.llm.requests.post", return_value=resp) as post:
            result = call_gemini("system prompt", [], "hello")

        self.assertEqual(result, payload["candidates"][0]["content"]["parts"][0]["text"])
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent")
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "test-gemini-key")
        self.assertNotIn("params", kwargs)
        self.assertEqual(kwargs["json"]["generationConfig"]["responseMimeType"], "application/json")

    def test_date_parser(self):
        today = date(2026, 4, 20)  # Monday
        self.assertEqual(local_engine.extract_dates("leave on April 28", today), [date(2026, 4, 28)])
        self.assertEqual(local_engine.extract_dates("tomorrow", today), [date(2026, 4, 21)])
        self.assertEqual(local_engine.extract_dates("next friday", today), [date(2026, 4, 24)])
        self.assertEqual(local_engine.extract_dates("from 5 May to 7 May", today), [date(2026, 5, 5), date(2026, 5, 7)])


class RBACTests(Base):  # FR-08, NFR-S04
    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 302)

    def test_employee_blocked_from_hr_pages(self):
        self.login(self.emp)
        for name in ("employees:list", "attendance:mark", "payroll:process", "performance:cycles", "accounts:users"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_manager_sees_only_own_department(self):
        self.login(self.mgr)
        r = self.client.get(reverse("employees:list"))
        self.assertContains(r, "Eli Test")
        self.assertNotContains(r, "Omar Test")
        self.assertEqual(self.client.get(reverse("employees:detail", args=[self.other.pk])).status_code, 404)

    def test_each_role_dashboard_renders(self):
        for e in (self.emp, self.mgr, self.hr):
            self.login(e)
            self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)
