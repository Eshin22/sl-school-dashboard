"""Audit trail: every request, sign-in events and mark changes."""
import logging

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

# never copied into the log: secrets, and free text about children
HIDDEN = {"csrfmiddlewaretoken", "password", "old_password", "new_password1", "new_password2",
          "password1", "password2", "note", "support", "guardian_phone"}


def record(user, action, request=None, status=None, details=""):
    from .models import AuditLog
    try:
        AuditLog.objects.create(
            username=(user or "anonymous")[:150], action=action[:60], status=status,
            method=(request.method or "")[:8] if request else "", path=request.path[:200] if request else "",
            ip=request.META.get("REMOTE_ADDR") if request else None, details=details[:1000])
    except Exception:  # a logging fault must not break the page
        logging.getLogger(__name__).exception("audit log write failed")


class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user.get_username()  # read first: logout clears it
        response = self.get_response(request)
        if not user or request.path.startswith(("/static/", "/favicon", "/login", "/logout")):
            return response
        match = request.resolver_match
        name = (match.url_name or match.view_name) if match else "unknown"
        data = request.POST if request.method == "POST" else request.GET
        details = "; ".join(f"{k}={','.join(data.getlist(k))}" for k in data
                            if k not in HIDDEN and not (k[:1] == "s" and k[1:].isdigit()))
        action = ("Change: " if request.method == "POST" else "View: ") + name
        record(user, action, request, response.status_code, details)
        return response


@receiver(user_logged_in)
def signed_in(sender, request, user, **kwargs):
    record(user.get_username(), "Sign in", request)


@receiver(user_logged_out)
def signed_out(sender, request, user, **kwargs):
    record(user.get_username() if user else "", "Sign out", request)


@receiver(user_login_failed)
def failed(sender, credentials, request=None, **kwargs):
    record(credentials.get("username", ""), "Failed sign in", request)
