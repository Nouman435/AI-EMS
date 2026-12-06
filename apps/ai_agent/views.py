import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import HR_ROLES, role_required

from .models import ChatLog
from .services import handle_chat

MAX_HISTORY = 10


@login_required
@require_POST
def chat_endpoint(request):
    """AJAX POST JSON {"message": "..."} → {"reply": "...", "intent": "..."} (FR-06)."""
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    message = (payload.get("message") or "").strip()[:1000]
    if not message:
        return JsonResponse({"error": "Message is empty"}, status=400)

    history = request.session.get("chat_history", [])
    result = handle_chat(request.user, message, history)
    history = (history + [{"role": "user", "content": message},
                          {"role": "assistant", "content": result["reply"]}])[-MAX_HISTORY * 2:]
    request.session["chat_history"] = history
    return JsonResponse(result)


@login_required
@require_POST
def chat_clear(request):
    request.session["chat_history"] = []
    return JsonResponse({"ok": True})


@login_required
def chat_history(request):
    return JsonResponse({"history": request.session.get("chat_history", []), "provider": settings.AI_PROVIDER})


@role_required(*HR_ROLES)
def chat_logs(request):
    logs = ChatLog.objects.select_related("user")
    intent = request.GET.get("intent", "")
    if intent:
        logs = logs.filter(intent_detected=intent)
    stats = ChatLog.objects.values("intent_detected").annotate(n=Count("id")).order_by("-n")
    return render(request, "ai_agent/chat_logs.html", {
        "page": Paginator(logs, 20).get_page(request.GET.get("page")), "stats": stats, "intent": intent,
        "provider": settings.AI_PROVIDER,
    })
