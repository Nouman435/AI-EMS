"""Populate AI-EMS with realistic demo data.

    python manage.py seed_demo          # only if the database is empty
    python manage.py seed_demo --reset  # wipe domain data and reseed
"""
import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog, Role, User
from apps.ai_agent.models import ChatLog
from apps.attendance.models import Attendance
from apps.employees.models import Department, Employee
from apps.employees.services import create_employee
from apps.leaves.models import LeaveApplication
from apps.leaves.services import apply_leave, approve_leave, reject_leave
from apps.notifications.models import Notification
from apps.payroll.models import PayrollRecord
from apps.payroll.services import process_payroll
from apps.performance.models import DEFAULT_KPIS, PerformanceReview, ReviewCycle

DEMO_PASSWORD = "Demo@1234"

DEPARTMENTS = ["Engineering", "Human Resources", "Finance", "Sales & Marketing", "Operations"]

# (first, last, department, designation, grade, role, username)
PEOPLE = [
    ("Ayesha", "Khan", "Human Resources", "HR Manager", "G5", Role.HR, "hr"),
    ("Bilal", "Ahmed", "Engineering", "Engineering Manager", "G6", Role.MANAGER, "manager"),
    ("Ali", "Raza", "Engineering", "Software Engineer", "G3", Role.EMPLOYEE, "employee"),
    ("Sana", "Malik", "Engineering", "Senior Software Engineer", "G4", Role.EMPLOYEE, None),
    ("Hamza", "Siddiqui", "Engineering", "Frontend Developer", "G3", Role.EMPLOYEE, None),
    ("Fatima", "Noor", "Engineering", "QA Engineer", "G2", Role.EMPLOYEE, None),
    ("Usman", "Tariq", "Engineering", "DevOps Engineer", "G4", Role.EMPLOYEE, None),
    ("Zainab", "Hussain", "Engineering", "Junior Developer", "G2", Role.EMPLOYEE, None),
    ("Ahmed", "Javed", "Engineering", "Data Analyst", "G3", Role.EMPLOYEE, None),
    ("Hira", "Shah", "Human Resources", "HR Executive", "G2", Role.EMPLOYEE, None),
    ("Kamran", "Akhtar", "Human Resources", "Recruitment Officer", "G2", Role.EMPLOYEE, None),
    ("Imran", "Qureshi", "Finance", "Finance Manager", "G5", Role.MANAGER, None),
    ("Mehwish", "Iqbal", "Finance", "Accountant", "G3", Role.EMPLOYEE, None),
    ("Saad", "Butt", "Finance", "Payroll Officer", "G2", Role.EMPLOYEE, None),
    ("Rabia", "Anwar", "Finance", "Financial Analyst", "G3", Role.EMPLOYEE, None),
    ("Faisal", "Mehmood", "Sales & Marketing", "Sales Manager", "G5", Role.MANAGER, None),
    ("Nida", "Farooq", "Sales & Marketing", "Marketing Executive", "G2", Role.EMPLOYEE, None),
    ("Omar", "Sheikh", "Sales & Marketing", "Sales Executive", "G2", Role.EMPLOYEE, None),
    ("Amna", "Rashid", "Sales & Marketing", "Content Strategist", "G3", Role.EMPLOYEE, None),
    ("Danish", "Aslam", "Sales & Marketing", "Business Developer", "G3", Role.EMPLOYEE, None),
    ("Tariq", "Mahmood", "Operations", "Operations Manager", "G5", Role.MANAGER, None),
    ("Maryam", "Zafar", "Operations", "Office Administrator", "G1", Role.EMPLOYEE, None),
    ("Waqas", "Ali", "Operations", "Logistics Coordinator", "G2", Role.EMPLOYEE, None),
    ("Saima", "Yousaf", "Operations", "Procurement Officer", "G2", Role.EMPLOYEE, None),
    ("Junaid", "Khalid", "Operations", "Support Technician", "G1", Role.EMPLOYEE, None),
]

FEEDBACK = [
    "Consistently delivers high quality work and supports teammates. Keep taking ownership of larger tasks.",
    "Good progress this period. Focus on punctuality and communicating blockers earlier.",
    "Strong team player with a positive attitude. Next goal: lead a small initiative end to end.",
    "Reliable and detail oriented. Would benefit from more initiative in suggesting improvements.",
    "Excellent results and great client feedback. Ready for additional responsibility.",
]


class Command(BaseCommand):
    help = "Seed AI-EMS with demo departments, users, attendance, leave, payroll and appraisals."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing data first")

    @transaction.atomic
    def handle(self, *args, **opts):
        from django.conf import settings

        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"  # keep seeding quiet
        rng = random.Random(42)
        if opts["reset"]:
            for m in (ChatLog, Notification, PerformanceReview, ReviewCycle, PayrollRecord, LeaveApplication,
                      Attendance, AuditLog):
                m.objects.all().delete()
            Department.objects.update(head_of_department=None)
            Employee.objects.all().delete()
            Department.objects.all().delete()
            User.objects.all().delete()
        elif Employee.objects.exists():
            self.stdout.write(self.style.WARNING("Data already exists. Use --reset to reseed."))
            return

        today = timezone.localdate()

        # Admin
        admin = User.objects.create_superuser("admin", "admin@ai-ems.local", DEMO_PASSWORD,
                                              first_name="System", last_name="Admin", role=Role.ADMIN)

        depts = {name: Department.objects.create(name=name) for name in DEPARTMENTS}

        employees = []
        for i, (first, last, dept, desig, grade, role, username) in enumerate(PEOPLE):
            cnic = f"31202{1000000 + i * 7919:07d}{i % 10}"
            joined = today - timedelta(days=rng.randint(200, 1500))
            data = {
                "first_name": first, "last_name": last, "cnic": cnic, "designation": desig,
                "department": depts[dept], "salary_grade": grade, "joining_date": joined,
                "email": f"{first.lower()}.{last.lower()}@ai-ems.local",
                "contact_number": f"03{rng.randint(0, 4)}{rng.randint(0, 9)}-{rng.randint(1000000, 9999999)}",
            }
            if username:
                data["username"] = username
            emp, _, _ = create_employee(data, role=role, password=DEMO_PASSWORD, created_by=admin)
            employees.append(emp)
            if role == Role.MANAGER:
                depts[dept].head_of_department = emp
                depts[dept].save()
        hr_emp = employees[0]
        depts["Human Resources"].head_of_department = hr_emp
        depts["Human Resources"].save()

        # One inactive employee (soft deleted) to show history is preserved
        alumni, _, _ = create_employee({
            "first_name": "Kashif", "last_name": "Nawaz", "cnic": "3120299999991", "designation": "Sales Executive",
            "department": depts["Sales & Marketing"], "salary_grade": "G2",
            "joining_date": today - timedelta(days=900), "email": "kashif.nawaz@ai-ems.local"},
            password=DEMO_PASSWORD, created_by=admin)
        alumni.deactivate()

        # Attendance: Mon–Sat for the last ~95 days
        start = today - timedelta(days=95)
        profile = {e.pk: rng.choice([0.02, 0.04, 0.06, 0.09]) for e in employees}
        records = []
        d = start
        while d <= today:
            if d.weekday() != 6:
                for e in employees:
                    if d == today and rng.random() < 0.3:
                        continue  # some attendance left to mark today
                    r = rng.random()
                    absent_p = profile[e.pk]
                    if r < absent_p:
                        status = "Absent"
                    elif r < absent_p + 0.08:
                        status = "Late"
                    elif r < absent_p + 0.11:
                        status = "Half-Day"
                    else:
                        status = "Present"
                    remarks = {"Late": rng.choice(["Traffic", "Arrived 9:40", "", "Arrived 10:05"]),
                               "Absent": rng.choice(["", "Uninformed", "Sick"]),
                               "Half-Day": "Left after lunch"}.get(status, "")
                    records.append(Attendance(employee=e, date=d, status=status, remarks=remarks))
            d += timedelta(days=1)
        # employee demo user: a clean, recognisable record
        Attendance.objects.bulk_create(records)

        # Payroll for the two previous months
        y, m = today.year, today.month
        periods = []
        for _ in range(3):
            m -= 1
            if m == 0:
                m, y = 12, y - 1
            periods.append((m, y))
        for m, y in reversed(periods):
            process_payroll(m, y, by=hr_emp.user)

        # Leave: past approved/rejected + upcoming pending
        mgr_users = {e.department_id: e.user for e in employees if e.user.role == Role.MANAGER}
        mgr_users[depts["Human Resources"].pk] = hr_emp.user

        def reviewer_for(emp):
            u = mgr_users.get(emp.department_id)
            return hr_emp.user if (u is None or u.employee_profile.pk == emp.pk) else u

        reasons = ["Family wedding", "Medical check-up", "Personal work", "Travelling to hometown", "Flu and fever",
                   "Child's school event", "Home shifting"]
        for e in employees[2:]:
            for _ in range(rng.randint(0, 2)):
                s = today - timedelta(days=rng.randint(10, 80))
                lt = rng.choice(["Annual", "Annual", "Medical", "Emergency"])
                try:
                    app = apply_leave(e, lt, s, s + timedelta(days=rng.randint(0, 2)), rng.choice(reasons))
                except Exception:
                    continue
                if rng.random() < 0.85:
                    approve_leave(app, reviewer_for(e), rng.choice(["Approved. Enjoy!", "OK", ""]))
                else:
                    reject_leave(app, reviewer_for(e), "Critical deadline that week, please reschedule.")

        upcoming = [(2, 5, 1, "Annual", "Cousin's wedding in Multan"), (3, 9, 0, "Medical", "Dental procedure"),
                    (5, 3, 2, "Annual", "Family trip"), (8, 12, 0, "Emergency", "Urgent family matter"),
                    (12, 6, 1, "Annual", "Personal work"), (16, 4, 0, "Annual", "Bank and documentation work")]
        for idx, offset, length, lt, reason in upcoming:
            e = employees[idx]
            s = today + timedelta(days=offset)
            try:
                apply_leave(e, lt, s, s + timedelta(days=length), reason)
            except Exception:
                pass
        # Demo employee: one approved upcoming leave
        demo = employees[2]
        try:
            s = today + timedelta(days=20)
            app = apply_leave(demo, "Annual", s, s + timedelta(days=1), "Visiting family in Lahore")
            approve_leave(app, employees[1].user, "Approved, please hand over your tasks to Sana.")
        except Exception:
            pass

        # Review cycles
        q_prev = ReviewCycle.objects.create(name=f"Mid-Year Review {today.year}", start_date=today - timedelta(days=75),
                                            end_date=today - timedelta(days=30), kpis=DEFAULT_KPIS)
        q_prev.departments.set(depts.values())
        q_cur = ReviewCycle.objects.create(name=f"Annual Review {today.year}", start_date=today - timedelta(days=10),
                                           end_date=today + timedelta(days=3), kpis=DEFAULT_KPIS)
        q_cur.departments.set(depts.values())

        def make_review(cycle, emp):
            rev_user = reviewer_for(emp)
            scores = {k: max(1, min(5, round(rng.gauss(3.8, 0.8)))) for k in cycle.kpis}
            r = PerformanceReview(employee=emp, reviewer=rev_user.employee_profile, cycle=cycle, kpi_scores=scores,
                                  feedback=rng.choice(FEEDBACK))
            r.calculate_overall_score()
            r.save()

        for e in employees[1:]:
            make_review(q_prev, e)
        for e in employees[3:]:
            if rng.random() < 0.45:
                make_review(q_cur, e)

        # Welcome notifications
        for e in employees:
            Notification.objects.create(user=e.user, title="Welcome to AI-EMS",
                                        message="Try the AI assistant in the bottom-right corner to check your leave balance or salary.",
                                        kind=Notification.Kind.SYSTEM, is_read=True)
        from apps.performance.services import send_review_reminders

        send_review_reminders(days_before=5)

        # Sample chatbot traffic for the logs page
        from apps.ai_agent.services import handle_chat

        for user, msg in [(demo.user, "How many leaves do I have left?"), (demo.user, "Show my latest salary"),
                          (employees[1].user, "How many employees are absent today?"),
                          (hr_emp.user, "Give me a summary of today")]:
            handle_chat(user, msg)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(employees) + 1} employees, {len(records)} attendance records, "
            f"{PayrollRecord.objects.count()} payroll records, {LeaveApplication.objects.count()} leave applications."))
        self.stdout.write("Demo logins (password Demo@1234): admin, hr, manager, employee")
