"""LLM API integration over HTTPS (OpenAI GPT-4o or Google Gemini)."""
import json
import logging

import requests
from django.conf import settings

logger = logging.getLogger("apps.ai_agent")

INTENTS = [
    "LEAVE_APPLY", "QUERY_BALANCE", "QUERY_PAYSLIP", "QUERY_ATTENDANCE",
    "QUERY_PERFORMANCE", "HR_SUMMARY", "GENERAL_HR", "GREETING", "UNKNOWN",
]


class LLMUnavailable(Exception):
    """Raised when the external LLM cannot be reached or returns an invalid answer."""


def build_system_prompt(context):
    """System instructions + live data. The model must answer in strict JSON."""
    return f"""You are the AI HR Assistant inside AI-EMS, an employee management system.
You help the logged-in user with HR tasks in clear, friendly, concise English (max ~80 words).

RULES
- Only use the DATA below for personal or company facts. Never invent numbers, names or dates.
- Respect the user's role. Employees may only see their own data. Organization or team summaries
  are only available if they appear in DATA (HR/Admin see organization_today, managers see team_today).
- For employment-status questions, use active_employees, inactive_employees and total_employees in
  the available organization/team summary. Do not confuse employment status with today's attendance.
- Currency is {settings.CURRENCY}. Today is {context['today']} ({context['weekday']}).
- If the user asks to apply for leave, set intent LEAVE_APPLY and fill "action" with
  leave_type (Annual | Medical | Emergency, default Annual; sick → Medical), start_date and end_date
  in YYYY-MM-DD (resolve relative dates like "tomorrow" or "next Monday" from today; a single day means
  start=end; if no year is given, use the next upcoming occurrence) and a short reason.
  Do NOT say the leave is submitted; the system will confirm after it runs the action.
- If dates for a leave request are missing, use intent GENERAL_HR and ask which date(s).
- General HR questions (policies, how-to, definitions) → GENERAL_HR, answer from general HR knowledge.
- If you cannot help, use intent UNKNOWN with response
  "I am not sure how to help with that. Please contact HR directly."

OUTPUT: a single JSON object only, no markdown:
{{"intent": one of {INTENTS}, "response": "<text for the user>",
  "action": null or {{"leave_type": "...", "start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "reason": "..."}}}}

DATA (live from the AI-EMS database):
{json.dumps(context, default=str, indent=1)}
"""


def _parse_json(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMUnavailable("LLM returned non-JSON output")
    data = json.loads(text[start:end + 1])
    if data.get("intent") not in INTENTS:
        data["intent"] = "UNKNOWN"
    data.setdefault("response", "")
    data.setdefault("action", None)
    return data


def call_openai(system_prompt, history, message):
    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": message}]
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}", "Content-Type": "application/json"},
        json={"model": settings.OPENAI_MODEL, "messages": messages, "temperature": 0.2,
              "response_format": {"type": "json_object"}},
        timeout=settings.AI_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def call_gemini(system_prompt, history, message):
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in history
    ]
    contents.append({"role": "user", "parts": [{"text": message}]})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
    resp = requests.post(
        url,
        headers={"x-goog-api-key": settings.GEMINI_API_KEY},
        json={
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        },
        timeout=settings.AI_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def call_llm_api(system_prompt, history, message, provider=None):
    """Send the prompt payload to the configured provider and return the parsed JSON dict."""
    provider = provider or settings.AI_PROVIDER
    try:
        if provider == "openai":
            if not settings.OPENAI_API_KEY:
                raise LLMUnavailable("OPENAI_API_KEY is not configured")
            raw = call_openai(system_prompt, history, message)
        elif provider == "gemini":
            if not settings.GEMINI_API_KEY:
                raise LLMUnavailable("GEMINI_API_KEY is not configured")
            raw = call_gemini(system_prompt, history, message)
        else:
            raise LLMUnavailable(f"Unknown provider {provider}")
        return _parse_json(raw)
    except LLMUnavailable:
        raise
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        logger.warning("LLM call failed (%s): %s", provider, exc)
        raise LLMUnavailable(str(exc)) from exc
