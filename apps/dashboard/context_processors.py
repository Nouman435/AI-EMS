from django.conf import settings


def assets(request):
    return {"OFFLINE_ASSETS": settings.OFFLINE_ASSETS}
