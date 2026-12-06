"""AI Chatbot Agent component (SDD 5.5)."""
from datetime import date

from django.conf import settings
from django.core.exceptions import ValidationError

from apps.leaves.services import apply_leave

from . import local_engine
from .context import build_context
from .llm import LLMUnavailable, build_system_prompt, call_llm_api
from .models import ChatLog

def _friendly_dates(start, end):
    fmt = lambda d: d.strftime("%B %d").replace(" 0", " ")
    return fmt(start) if start == end else f"{fmt(start)} to {fmt(end)}"


def execute_leave_action(user, action):
    """Run the LEAVE_APPLY action against the Leave service and return the confirmation text."""
    emp = user.employee_profile
    if not emp:
        return "Only employees with a profile can apply for leave."
    try:
        start = date.fromisoformat(action["start_date"])
        end = date.fromisoformat(action.get("end_date") or action["start_date"])
        leave_type = (action.get("leave_type") or "Annual").title()
        app = apply_leave(emp, leave_type, start, end, action.get("reason", ""), via_chatbot=True)
    except (KeyError, ValueError, TypeError):
        return "I could not understand the leave dates. Please tell me the exact date(s), e.g. “28 April”."
    except ValidationError as exc:
        msg = exc.messages[0]
        if msg == "Insufficient leave balance.":
            remaining = emp.get_leave_balance().remaining(leave_type)
            return f"Insufficient leave balance. You have {remaining} {leave_type} day(s) left (pending requests included)."
        return msg
    return (f"Your {app.leave_type.lower()} leave for {_friendly_dates(app.start_date, app.end_date)} "
            f"({app.get_duration()} day{'s' if app.get_duration() != 1 else ''}) has been submitted. Your manager has been notified.")


def handle_chat(user, message, history=None):
    """Build context → call LLM (or offline engine) → execute intent → log. Returns a dict."""
    history = history or []
    context = build_context(user)
    provider = settings.AI_PROVIDER
    degraded = False

    try:
        if provider == "local":
            result = local_engine.respond(message, context, settings.CURRENCY)
        else:
            result = call_llm_api(build_system_prompt(context), history, message, provider)
    except LLMUnavailable:
        result = local_engine.respond(message, context, settings.CURRENCY)
        degraded = True

    intent = result.get("intent", "UNKNOWN")
    reply = (result.get("response") or "").strip()
    action_done = False

    if intent == "LEAVE_APPLY" and result.get("action"):
        reply = execute_leave_action(user, result["action"])
        action_done = "has been submitted" in reply
    elif intent == "UNKNOWN" or not reply:
        reply = local_engine.UNKNOWN_TEXT

    if degraded:
        reply = f"Configured AI provider is unavailable. Offline answer: {reply}"

    ChatLog.objects.create(user=user, user_message=message, ai_response=reply,
                           intent_detected=intent, provider=f"{provider}-fallback" if degraded else provider)
    return {
        "reply": reply, "intent": intent, "provider": provider, "ok": True,
        "action_done": action_done, "degraded": degraded,
    }
