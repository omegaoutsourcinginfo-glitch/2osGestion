"""Update UserPresence on authenticated staff requests + current user for audit."""

from __future__ import annotations

from accounts.activity import clear_current_user, set_current_user
from accounts.services import client_ip, touch_presence


class UserPresenceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        set_current_user(user)
        try:
            response = self.get_response(request)
        finally:
            clear_current_user()
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            if getattr(user, "is_staff", False):
                touch_presence(user, ip=client_ip(request))
        return response
