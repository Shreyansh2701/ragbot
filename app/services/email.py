"""
Outbound SMTP email helper for customer-facing transactional emails (password resets).
Uses Python stdlib smtplib so zero extra dependencies are required.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any, Dict

from app.core.config import settings

logger = logging.getLogger(__name__)


def is_smtp_configured() -> bool:
    return bool(settings.SMTP_HOST and (settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME))


def send_password_reset_email(
    *,
    to_email: str,
    reset_url: str,
    expires_minutes: int,
) -> Dict[str, Any]:
    """Send a customer password-reset link via configured SMTP server."""
    if not is_smtp_configured():
        logger.warning(
            "Password reset email skipped for %s because SMTP is not configured (set SMTP_HOST and SMTP_FROM_EMAIL).",
            to_email,
        )
        return {
            "sent": False,
            "provider": "none",
            "error": "SMTP is not configured.",
        }

    from_addr = settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME
    from_header = f"{settings.SMTP_FROM_NAME} <{from_addr}>" if settings.SMTP_FROM_NAME else from_addr
    subject = f"Reset your {settings.APP_TITLE} password"

    plain_body = (
        f"Hi,\n\n"
        f"We received a request to reset the password for your {settings.APP_TITLE} account ({to_email}).\n\n"
        f"Open the link below to choose a new password:\n"
        f"{reset_url}\n\n"
        f"This link expires in {expires_minutes} minutes and can only be used once.\n\n"
        f"If you did not request a password reset, you can safely ignore this email — your password will stay unchanged.\n"
    )

    safe_title = html.escape(settings.APP_TITLE)
    safe_email = html.escape(to_email)
    safe_url = html.escape(reset_url, quote=True)

    html_body = f"""<!DOCTYPE html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#eeece7; margin:0; padding:24px; color:#17171c;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #d9d9dd; border-radius:16px; padding:32px;">
      <div style="font-size:12px; font-family:monospace; text-transform:uppercase; letter-spacing:0.06em; color:#003c33; margin-bottom:12px;">
        {safe_title}
      </div>
      <h1 style="font-size:22px; font-weight:500; margin:0 0 12px 0;">Reset your password</h1>
      <p style="font-size:14px; line-height:1.6; color:#3f3f46; margin:0 0 16px 0;">
        We received a request to reset the password for <strong>{safe_email}</strong>.
      </p>
      <p style="margin:0 0 24px 0;">
        <a href="{safe_url}" style="display:inline-block; background:#003c33; color:#ffffff; text-decoration:none; padding:12px 24px; border-radius:32px; font-size:14px; font-weight:500;">
          Reset Password
        </a>
      </p>
      <p style="font-size:12px; line-height:1.5; color:#616161; margin:0 0 12px 0;">
        Or paste this link into your browser:<br />
        <a href="{safe_url}" style="color:#1863dc; word-break:break-all;">{safe_url}</a>
      </p>
      <p style="font-size:12px; color:#75758a; border-top:1px solid #e5e7eb; padding-top:12px; margin:16px 0 0 0;">
        This one-time link expires in {expires_minutes} minutes. If you did not request this email, you can safely ignore it.
      </p>
    </div>
  </body>
</html>
"""

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_header
    msg["To"] = to_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        use_ssl = settings.SMTP_USE_SSL or settings.SMTP_PORT == 465
        if use_ssl:
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15, context=context) as server:
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    server.starttls(context=context)
                    server.ehlo()
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                server.send_message(msg)
        logger.info("Sent password reset email to %s via SMTP (%s).", to_email, settings.SMTP_HOST)
        return {"sent": True, "provider": "smtp", "error": None}
    except Exception as exc:
        logger.error("Failed to send password reset email to %s: %s", to_email, exc)
        return {"sent": False, "provider": "smtp", "error": str(exc)}
