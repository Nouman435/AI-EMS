# AI-EMS: AI-Powered Employee Management System

Final Year Project, BS Computer Science, Department of Computer Science, The Islamia University of Bahawalpur.
Built from the project's SRS and SDD (both included in `docs/`).

AI-EMS is a Django web application for small and medium organizations. It manages employees, attendance,
leave, payroll and performance appraisals, and it includes a floating AI chatbot that lets users do HR tasks
in plain language ("How many leaves do I have left?", "Apply leave for April 28", "What is the current status
of employees?"). Workforce status summaries are scoped to HR/Admin or a manager's own department.

## Tech stack (as required by SRS 6.3)

| Layer | Technology |
|---|---|
| Backend | Python 3.10–3.12, Django 4.2 LTS |
| Frontend | Django templates, Bootstrap 5.3, Bootstrap Icons, Chart.js 4 (no JS framework) |
| Database | SQLite in development, PostgreSQL 14+ in production |
| AI | OpenAI GPT-4o or Google Gemini over HTTPS, plus an offline engine for demos |
| PDF | ReportLab (payslips) |
| Email | Django email backend (console in dev, SMTP in production) |

## Quick start (Windows, macOS or Linux)

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
copy .env.example .env         # Windows   (cp .env.example .env on macOS/Linux)

# 4. Create the database and load demo data
python manage.py migrate
python manage.py seed_demo

# 5. Run
python manage.py runserver
```

Open http://127.0.0.1:8000 and sign in using one of the demo accounts below.

| Username | Password | Role | What to try |
|---|---|---|---|
| `admin` | `Demo@1234` | Admin | System health, users and roles, audit log, Django admin |
| `hr` | `Demo@1234` | HR Manager | Add employees, mark attendance, process payroll, create review cycles |
| `manager` | `Demo@1234` | Department Manager (Engineering) | Approve leave, team attendance, submit KPI reviews |
| `employee` | `Demo@1234` | Employee | Apply for leave, download payslips, chat with the AI assistant |

To start again with fresh data: `python manage.py seed_demo --reset`.

No internet in the lab? Set `OFFLINE_ASSETS=True` in `.env` and the CSS, icons, fonts and charts are served
from `static/vendor` instead of the CDN.

## Turning on the real LLM (GPT-4o or Gemini)

Out of the box the chatbot runs on the built-in offline engine so it works without an API key. To use a real
LLM, add a key to `.env` and restart the server:

```
AI_PROVIDER=openai
OPENAI_API_KEY=sk-...
```
or
```
AI_PROVIDER=gemini
GEMINI_API_KEY=...
```

How the agent works (SRS 16, SDD 5.5), see `apps/ai_agent/`:

1. `context.py` collects live data for the logged-in user: identity, role, leave balance, recent applications,
   this month's attendance, recent payroll and published appraisals. HR and Admin also get an organization
   summary, managers get a team summary. Employees never receive other people's data.
2. `llm.py` builds the system prompt (instructions + JSON data) and calls the LLM API. The model must answer
   with JSON: `{"intent", "response", "action"}`.
3. `services.py` executes actions in Django. For `LEAVE_APPLY` the backend validates and creates the
   `LeaveApplication` itself and writes the confirmation, so the AI cannot claim a leave was submitted when it
   was not. Every exchange is stored in `ChatLog`.
4. If the API fails or times out the user sees "AI service is temporarily unavailable. Please try again later."
   and the rest of the system keeps working (NFR-R02).

Supported intents: `LEAVE_APPLY`, `QUERY_BALANCE`, `QUERY_PAYSLIP`, `QUERY_ATTENDANCE`, `QUERY_PERFORMANCE`,
`HR_SUMMARY`, `GENERAL_HR`, `GREETING`, `UNKNOWN`.

## Project structure (NFR-M01: nine Django apps)

```
AI-EMS/
├── config/              settings, root URLs (SDD Appendix C)
├── apps/
│   ├── accounts/        custom User with role, login/logout/password reset, employee activation, RBAC, audit log
│   ├── employees/       Employee, Department, CRUD, search/filter, soft delete
│   ├── attendance/      daily marking, monthly report, CSV export, personal calendar
│   ├── leaves/          LeaveApplication, LeaveBalance, apply/approve/reject workflow
│   ├── payroll/         PayrollRecord, one-click processing, locking, amendments, PDF payslips
│   ├── performance/     ReviewCycle, PerformanceReview, KPI scoring, reminders command
│   ├── ai_agent/        ChatLog, context builder, LLM client, offline engine, AJAX endpoint
│   ├── notifications/   in-app + email notifications
│   └── dashboard/       role-specific dashboards (no models)
├── templates/           Bootstrap 5 templates
├── static/              css/app.css, js/app.js, js/chatbot.js, vendor/ (offline assets)
├── tests/               automated tests mapped to FR-01 … FR-08
├── docs/                original SRS and SDD
├── Dockerfile, docker-compose.yml
└── requirements.txt, .env.example
```

## Requirements traceability

| FR | Requirement | Where it is implemented |
|---|---|---|
| FR-01 | Employee management | `employees/views.py` (`employee_list`, `employee_create`, `employee_edit`, `employee_deactivate`), `employees/services.py` |
| FR-02 | Attendance | `attendance/views.py` (`attendance_mark`, `attendance_report`, `attendance_export_csv`, `my_attendance`) |
| FR-03 | Leave | `leaves/services.py` (`apply_leave`, `approve_leave`, `reject_leave`), `leaves/views.py` |
| FR-04 | Payroll | `payroll/services.py` (`process_payroll`, `amend_record`), `payroll/payslip.py`, `payroll/views.py` |
| FR-05 | Performance appraisal | `performance/services.py` (`submit_review`, `send_review_reminders`), `performance/views.py` |
| FR-06 | AI chatbot agent | `ai_agent/` (`chat_endpoint`, `build_context`, `build_system_prompt`, `call_llm_api`), `static/js/chatbot.js` |
| FR-07 | Notifications | `notifications/services.py` (`send_inapp_notification`, `send_email_notification`) |
| FR-08 | RBAC | `accounts/decorators.py` (`role_required`) on every view; data scoping per role in each view |

| NFR | How it is met |
|---|---|
| S01 | PBKDF2-SHA256 is the first entry in `PASSWORD_HASHERS` |
| S02 | CSRF middleware on, `{% csrf_token %}` in every form, CSRF header on chatbot AJAX |
| S03 | Keys only in `.env` (git-ignored), loaded with python-dotenv |
| S04 | `role_required` on every view, employees can only download their own payslip, managers only see their department |
| S05 | Secure cookies, HSTS and SSL redirect when `DJANGO_DEBUG=False`; run behind Nginx with a certificate |
| P01/P03 | Indexed FK and status columns, pagination, payroll uses one aggregated query + `bulk_create` |
| R02 | LLM errors caught; chatbot shows a friendly message and nothing else is affected |
| M01–M03 | Nine apps, docstrings on models and services, Dockerfile + docker-compose |

## Business rules

* New employees receive an active login with their employee code (`EMP-####`) as username. HR/Admin sets a
  temporary password during onboarding and shares it securely with the employee. They receive 14 Annual,
  10 Medical and 5 Emergency days.
* There is no public self-registration. Admin-managed account creation and HR employee onboarding are
  protected by role-based access.
* CNIC must be 13 digits and unique; it is stored as `xxxxx-xxxxxxx-x`.
* Leave is checked for date range, remaining balance (pending requests count against it) and overlaps.
  Balance is deducted only on approval.
* Net salary = Basic + Allowances − (Basic ÷ 30 × absent days). Basic and allowances come from the salary
  grade table in `employees/models.py` (G1 to G6). Processed records are locked; corrections create a linked
  amendment record.
* Performance overall score = mean of KPI scores (1 to 5). Managers can only review their own department.
  Employees see results after the cycle closes.

## Running the tests

```bash
python manage.py test tests
```

42 tests cover employee CRUD and CNIC rules, attendance replacement and CSV export, the full leave workflow,
the payroll formula, locking and PDF access control, KPI scoring, the chatbot (balance, chat-based leave
application, payslip queries, HR summary permissions, LLM failure and LLM-driven actions) and RBAC.

## Scheduled task

Review deadline reminders (FR-05) can run daily via cron or Windows Task Scheduler:

```bash
python manage.py send_review_reminders --days 3
```

## Production with Docker

```bash
cp .env.example .env      # set DJANGO_SECRET_KEY and an LLM key
docker compose up --build
docker compose exec web python manage.py seed_demo   # optional demo data
```

This starts PostgreSQL 14 and the app on port 8000 with gunicorn. For HTTPS put Nginx with an SSL certificate
in front and set `SECURE_SSL_REDIRECT=True`.
