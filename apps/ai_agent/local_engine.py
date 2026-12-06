"""Offline rule-based assistant.

Used when no LLM API key is configured (AI_PROVIDER=local) so AI-EMS can be
demonstrated without internet. It produces the same JSON shape as the LLM:
{"intent", "response", "action"}.
"""
import calendar
import re
from datetime import date, timedelta

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9
WEEKDAYS = {d.lower(): i for i, d in enumerate(calendar.day_name)}
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
WEEKDAY_RE = "|".join(WEEKDAYS)

UNKNOWN_TEXT = "I am not sure how to help with that. Please contact HR directly."


def _mk(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _upcoming(today, month, day, year=None):
    if year:
        return _mk(int(year), month, day)
    d = _mk(today.year, month, day)
    if d and d < today - timedelta(days=30):
        d = _mk(today.year + 1, month, day)
    return d


def extract_dates(text, today):
    """Return a list of dates mentioned in `text`, in order of appearance."""
    found = []
    t = text.lower()
    patterns = [
        (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({MONTH_RE})\.?(?:,?\s+(\d{{4}}))?",
         lambda m: _upcoming(today, MONTHS[m.group(2)], int(m.group(1)), m.group(3))),
        (rf"\b({MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?",
         lambda m: _upcoming(today, MONTHS[m.group(1)], int(m.group(2)), m.group(3))),
        (r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))),
        (r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b",
         lambda m: _mk(int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0) if m.group(3) else today.year,
                       int(m.group(2)), int(m.group(1)))),
        (r"\bday after tomorrow\b", lambda m: today + timedelta(days=2)),
        (r"\btomorrow\b", lambda m: today + timedelta(days=1)),
        (r"\btoday\b", lambda m: today),
        (rf"\b(?:next|this|on|coming)?\s*({WEEKDAY_RE})\b",
         lambda m: today + timedelta(days=((WEEKDAYS[m.group(1)] - today.weekday()) % 7) or 7)),
    ]
    spans = []
    for pattern, fn in patterns:
        for m in re.finditer(pattern, t):
            if any(s <= m.start() < e for s, e in spans):
                continue
            d = fn(m)
            if d:
                spans.append((m.start(), m.end()))
                found.append((m.start(), d))
    return [d for _, d in sorted(found)]


def detect_leave_type(t):
    if re.search(r"\b(sick|medical|doctor|hospital|ill|fever|health)\b", t):
        return "Medical"
    if re.search(r"\b(emergency|urgent|funeral|accident)\b", t):
        return "Emergency"
    return "Annual"


def extract_reason(text):
    m = re.search(r"\b(?:because|reason[:\s]|due to|as i)\s*(.+)$", text, re.I)
    return m.group(1).strip(" .")[:200] if m else ""


def _money(v, cur):
    return f"{cur} {v:,.0f}"


def respond(message, ctx, currency="PKR"):
    """Produce {"intent","response","action"} using only data in `ctx`."""
    t = message.lower().strip()
    today = date.fromisoformat(ctx["today"])
    emp = ctx.get("employee")
    org = ctx.get("organization_today") or ctx.get("team_today")

    if re.fullmatch(r"(hi|hello|hey|salam|assalam.*|aoa|good (morning|afternoon|evening))[!. ]*", t):
        name = ctx["user"]["name"].split()[0]
        return {"intent": "GREETING", "action": None, "response":
                f"Hello {name}! I can check your leave balance, apply for leave, show your salary, "
                f"attendance or appraisal results. What would you like to do?"}

    if re.search(r"\b(help|what can you do|commands)\b", t):
        tips = ["“How many leaves do I have left?”", "“Apply leave for 28 April”",
                "“Show my salary for March 2026”", "“What is my attendance this month?”"]
        if org:
            tips.append("“How many employees are absent today?”")
            tips.append("“What is the current status of employees?”")
        return {"intent": "GENERAL_HR", "action": None, "response": "You can ask me things like: " + ", ".join(tips)}

    employee_terms = r"\b(employ(?:ee|e)s?|staff|team|workforce|personnel)\b"
    employment_status = re.search(r"\b(status|active|inactive|employment|employed)\b", t)
    attendance_status = re.search(r"\b(attendance|absent|present|late|on leave)\b", t)
    if employment_status and re.search(employee_terms, t) and not attendance_status:
        if not org:
            return {"intent": "HR_SUMMARY", "action": None,
                    "response": "Employment-status summaries are only available to HR and managers."}
        return {"intent": "HR_SUMMARY", "action": None, "response":
                f"{org['scope']}: {org['active_employees']} active and {org['inactive_employees']} "
                f"inactive employees ({org['total_employees']} total)."}

    # HR / team summary
    if re.search(r"\b(absent|present|late|on leave|attendance|pending)\b", t) and re.search(
            r"\b(employees|staff|people|team|everyone|who|how many|organization|company|today)\b", t) and not re.search(
            r"\b(my|i|me)\b", t):
        if not org:
            return {"intent": "HR_SUMMARY", "action": None,
                    "response": "Organization-wide attendance is only available to HR and managers."}
        a = org["attendance_today"]
        if "pending" in t:
            return {"intent": "HR_SUMMARY", "action": None,
                    "response": f"There are {org['pending_leave_requests']} pending leave request(s) in {org['scope'].lower()}."}
        if "absent" in t:
            names = ", ".join(org["absent_today_names"][:8])
            extra = f" ({names})" if names else ""
            return {"intent": "HR_SUMMARY", "action": None,
                    "response": f"{a['Absent']} employee(s) are marked absent today{extra}."}
        return {"intent": "HR_SUMMARY", "action": None, "response":
                f"Today ({org['scope']}): {a['Present']} present, {a['Late']} late, {a['Half-Day']} half-day, "
                f"{a['Absent']} absent, {org['not_marked_today']} not yet marked, out of {org['active_employees']} active employees. "
                f"{org['on_approved_leave_today']} on approved leave."}

    if re.search(r"\b(summary|overview|headcount|how many employees)\b", t) and org:
        a = org["attendance_today"]
        return {"intent": "HR_SUMMARY", "action": None, "response":
                f"{org['scope']}: {org['active_employees']} active employees. Today {a['Present'] + a['Late']} in, "
                f"{a['Absent']} absent. {org['pending_leave_requests']} leave request(s) awaiting action."}

    if not emp:
        return {"intent": "UNKNOWN", "action": None,
                "response": "Your account has no employee profile, so personal HR data is not available. " + (
                    "Try asking for an organization summary." if org else "")}

    # Leave application
    if re.search(r"\b(apply|request|need|want|take|book|submit)\b.*\b(leave|off|holiday|vacation)\b", t) or re.search(
            r"\bleave (on|for|from)\b", t):
        dates = extract_dates(message, today)
        days_m = re.search(r"\bfor (\d{1,2}) days?\b", t)
        if not dates:
            return {"intent": "GENERAL_HR", "action": None,
                    "response": "Sure. Which date(s) would you like leave for? For example: “Apply leave from 5 May to 7 May”."}
        start = dates[0]
        end = dates[1] if len(dates) > 1 else (start + timedelta(days=int(days_m.group(1)) - 1) if days_m else start)
        if end < start:
            start, end = end, start
        lt = detect_leave_type(t)
        return {"intent": "LEAVE_APPLY", "response": "",
                "action": {"leave_type": lt, "start_date": start.isoformat(), "end_date": end.isoformat(),
                           "reason": extract_reason(message) or f"{lt} leave requested via AI assistant"}}

    if re.search(r"\b(leave|leaves|balance|holidays?)\b", t) and re.search(r"\b(left|remaining|balance|how many|have)\b", t):
        b = ctx["leave_balance"]
        pend = [a for a in ctx["recent_leave_applications"] if a["status"] == "Pending"]
        extra = f" You also have {len(pend)} pending request(s)." if pend else ""
        return {"intent": "QUERY_BALANCE", "action": None, "response":
                f"You have {b['Annual']} Annual, {b['Medical']} Medical and {b['Emergency']} Emergency leaves remaining.{extra}"}

    if re.search(r"\b(leave|application)s?\b.*\b(status|approved|rejected)\b|\bstatus of my leave", t):
        apps = ctx["recent_leave_applications"]
        if not apps:
            return {"intent": "QUERY_BALANCE", "action": None, "response": "You have not applied for any leave yet."}
        a = apps[0]
        return {"intent": "QUERY_BALANCE", "action": None, "response":
                f"Your latest request ({a['type']}, {a['start']} to {a['end']}, {a['days']} day(s)) is {a['status']}."}

    if re.search(r"\b(salary|payslip|pay slip|pay|net|income|wage)\b", t):
        recs = ctx["recent_payroll"]
        if not recs:
            return {"intent": "QUERY_PAYSLIP", "action": None,
                    "response": "No processed payroll records were found for you yet."}
        mm = re.search(rf"\b({MONTH_RE})\b(?:\s+(\d{{4}}))?", t)
        rec = recs[0]
        if mm:
            month = MONTHS[mm.group(1)]
            year = int(mm.group(2)) if mm.group(2) else None
            match = [r for r in recs if r["month"] == month and (year is None or r["year"] == year)]
            if not match:
                label = f"{calendar.month_name[month]}{' ' + str(year) if year else ''}"
                return {"intent": "QUERY_PAYSLIP", "action": None,
                        "response": f"I could not find a processed payslip for {label}."}
            rec = match[0]
        return {"intent": "QUERY_PAYSLIP", "action": None, "response":
                f"Your net salary for {rec['period']} was {_money(rec['net_salary'], currency)} "
                f"(basic {_money(rec['basic_salary'], currency)} + allowances {_money(rec['allowances'], currency)} "
                f"− deductions {_money(rec['deductions'], currency)}). You can download the PDF from My Payslips."}

    if re.search(r"\b(attendance|absent|present|late|half.day)\b", t):
        a = ctx["attendance_this_month"]
        return {"intent": "QUERY_ATTENDANCE", "action": None, "response":
                f"Your attendance for {a['month']}: {a['Present']} present, {a['Late']} late, "
                f"{a['Half-Day']} half-day and {a['Absent']} absent ({a['total']} days recorded)."}

    if re.search(r"\b(performance|appraisal|review|rating|score|kpi)\b", t):
        revs = ctx["performance_reviews"]
        if not revs:
            return {"intent": "QUERY_PERFORMANCE", "action": None,
                    "response": "You have no published appraisal results yet. Results appear after a review cycle closes."}
        r = revs[0]
        return {"intent": "QUERY_PERFORMANCE", "action": None, "response":
                f"In {r['cycle']} your overall score was {r['overall_score']:.2f}/5 ({r['rating']}). "
                f"Manager feedback: “{r['feedback'][:160]}”"}

    if re.search(r"\b(policy|policies|how do i|how to|what is|when is|can i)\b", t):
        if "leave" in t:
            return {"intent": "GENERAL_HR", "action": None, "response":
                    "Each employee gets 14 Annual, 10 Medical and 5 Emergency leave days. Apply from the Leave page "
                    "or just tell me the dates. Your department manager approves requests and balances update automatically."}
        if re.search(r"salary|payroll|deduct", t):
            return {"intent": "GENERAL_HR", "action": None, "response":
                    "Net salary = basic salary + allowances − absence deductions (basic ÷ 30 for each absent day). "
                    "Payroll is processed monthly by HR and payslips are shared as PDFs."}

    return {"intent": "UNKNOWN", "action": None, "response": UNKNOWN_TEXT}
