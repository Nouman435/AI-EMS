"""Account activation email delivery."""
import smtplib

from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def send_activation_email(user, request):
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    activation_path = reverse("accounts:activate", kwargs={"uidb64": uidb64, "token": token})
    activation_url = request.build_absolute_uri(activation_path)
    name = user.get_full_name() or user.username
    message = (
        f"Hello {name},\n\n"
        "Your AI-EMS account is ready. Use the link below to set your password and activate your account:\n"
        f"{activation_url}\n\n"
        f"Your username is {user.username}. If you were not expecting this account, contact your HR team."
    )
    sent = send_mail("Activate your AI-EMS account", message, None, [user.email], fail_silently=False)
    if sent != 1:
        raise smtplib.SMTPException("The account activation email was not sent.")
