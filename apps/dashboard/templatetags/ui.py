"""Small presentation helpers used across templates."""
from django import template
from django.conf import settings

register = template.Library()


@register.filter
def avatar_color(value):
    try:
        return f"c{int(value) % 5}" if int(value) % 5 else ""
    except (TypeError, ValueError):
        return ""


@register.filter
def money(value):
    try:
        return f"{settings.CURRENCY} {float(value):,.0f}"
    except (TypeError, ValueError):
        return "-"


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def pct(part, whole):
    try:
        return round(float(part) / float(whole) * 100) if float(whole) else 0
    except (TypeError, ValueError):
        return 0


@register.simple_tag(takes_context=True)
def active(context, *names):
    """{% active 'leaves' 'leaves:my' %} → 'active' when the current view matches a namespace or ns:name."""
    match = getattr(context.get("request"), "resolver_match", None)
    if not match:
        return ""
    full = f"{match.namespace}:{match.url_name}"
    for n in names:
        if n == full or (":" not in n and n == match.namespace):
            return "active"
    return ""
