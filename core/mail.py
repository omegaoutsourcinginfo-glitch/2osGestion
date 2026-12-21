"""Branded HTML e-mails for 2os Gestion (credentials + admin alerts)."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string


def company_name() -> str:
    return getattr(settings, "COMPANY_NAME", "2os Gestion")


def absolute_url(path: str) -> str:
    """Build an absolute URL for links inside e-mails."""
    path = (path or "").strip() or "/"
    if path.startswith(("http://", "https://")):
        return path
    base = (getattr(settings, "EMAIL_BASE_URL", None) or "").strip().rstrip("/")
    if not base:
        # Local / fallback — still usable in Mailpit & console backend.
        base = "http://127.0.0.1:8000"
    if not path.startswith("/"):
        path = f"/{path}"
    return f"{base}{path}"


def send_branded_mail(
    *,
    subject: str,
    to: list[str],
    template_name: str,
    context: dict | None = None,
    fail_silently: bool = False,
) -> int:
    """
    Send a multipart e-mail (text + HTML) using a branded template.

    ``template_name`` is relative to ``templates/emails/`` without extension,
    e.g. ``credentials`` → ``emails/credentials.html`` + ``emails/credentials.txt``.
    """
    recipients = [str(addr).strip() for addr in (to or []) if str(addr).strip()]
    if not recipients:
        return 0

    ctx = {
        "company": company_name(),
        "subject": subject,
        "primary": "#2563eb",
        "primary_dark": "#1d4ed8",
        **(context or {}),
    }
    html = render_to_string(f"emails/{template_name}.html", ctx)
    try:
        text = render_to_string(f"emails/{template_name}.txt", ctx)
    except Exception:  # noqa: BLE001 — plain fallback if .txt missing
        text = subject

    return send_mail(
        subject,
        text,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=fail_silently,
        html_message=html,
    )
