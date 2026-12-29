"""
Outbound SMTP email helper for Super Admin staff invitations.
Uses Python stdlib smtplib so zero extra dependencies are required.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any, Dict

from admin.backend.config import admin_settings

logger = logging.getLogger(__name__)


def is_smtp_configured() -> bool:
    return bool(admin_settings.SMTP_HOST and (admin_settings.SMTP_FROM_EMAIL or admin_settings.SMTP_USERNAME))


def _send_smtp_email(*, to_email: str, subject: str, plain_body: str, html_body: str, kind: str) -> Dict[str, Any]:
    if not is_smtp_configured():
        logger.warning(
            "%s skipped for %s because SMTP is not configured (set SMTP_HOST and SMTP_FROM_EMAIL).",
            kind,
            to_email,
        )
        return {
            "sent": False,
            "provider": "none",
            "error": "SMTP is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL in admin/.env (or .env).",
        }

    from_addr = admin_settings.SMTP_FROM_EMAIL or admin_settings.SMTP_USERNAME
    from_header = f"{admin_settings.SMTP_FROM_NAME} <{from_addr}>" if admin_settings.SMTP_FROM_NAME else from_addr

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_header
    msg["To"] = to_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        use_ssl = admin_settings.SMTP_USE_SSL or admin_settings.SMTP_PORT == 465
        if use_ssl:
            with smtplib.SMTP_SSL(admin_settings.SMTP_HOST, admin_settings.SMTP_PORT, timeout=15, context=context) as server:
                if admin_settings.SMTP_USERNAME:
                    server.login(admin_settings.SMTP_USERNAME, admin_settings.SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(admin_settings.SMTP_HOST, admin_settings.SMTP_PORT, timeout=15) as server:
                server.ehlo()
                if admin_settings.SMTP_USE_TLS:
                    server.starttls(context=context)
                    server.ehlo()
                if admin_settings.SMTP_USERNAME:
                    server.login(admin_settings.SMTP_USERNAME, admin_settings.SMTP_PASSWORD)
                server.send_message(msg)
        logger.info("Sent %s to %s via SMTP (%s).", kind.lower(), to_email, admin_settings.SMTP_HOST)
        return {"sent": True, "provider": "smtp", "error": None}
    except Exception as exc:
        logger.error("Failed to send %s to %s: %s", kind.lower(), to_email, exc)
        return {"sent": False, "provider": "smtp", "error": str(exc)}


def send_staff_invite_email(
    *,
    to_email: str,
    recipient_name: str,
    role_id: str,
    invited_by_name: str,
    invite_url: str,
    expires_hours: int,
    is_resend: bool = False,
) -> Dict[str, Any]:
    """Send a staff invitation / password-setup email via configured SMTP server."""
    role_label = role_id.replace("_", " ").title()
    action_text = "reset your password and finish setting up" if is_resend else "set your password and activate"
    subject = (
        f"Your GlobalChatbot Super Admin invite link ({role_label})"
        if is_resend
        else f"You're invited to GlobalChatbot Super Admin ({role_label})"
    )

    plain_body = (
        f"Hi {recipient_name},\n\n"
        f"{invited_by_name} has invited you to join the GlobalChatbot Super Admin panel "
        f"with the role: {role_label}.\n\n"
        f"Open the link below to {action_text} your account (including mandatory TOTP 2FA):\n"
        f"{invite_url}\n\n"
        f"This link expires in {expires_hours} hours and can only be used once.\n\n"
        "If you did not expect this invitation, you can safely ignore this email.\n"
    )

    safe_name = html.escape(recipient_name)
    safe_inviter = html.escape(invited_by_name)
    safe_role = html.escape(role_label)
    safe_url = html.escape(invite_url, quote=True)
    safe_action = html.escape(action_text)

    html_body = f"""<!DOCTYPE html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#eeece7; margin:0; padding:24px; color:#17171c;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #d9d9dd; border-radius:16px; padding:32px;">
      <div style="font-size:12px; font-family:monospace; text-transform:uppercase; letter-spacing:0.06em; color:#003c33; margin-bottom:12px;">
        GlobalChatbot Super Admin
      </div>
      <h1 style="font-size:22px; font-weight:500; margin:0 0 12px 0;">Welcome, {safe_name}</h1>
      <p style="font-size:14px; line-height:1.6; color:#3f3f46; margin:0 0 16px 0;">
        <strong>{safe_inviter}</strong> has invited you to the GlobalChatbot Super Admin console as <strong>{safe_role}</strong>.
      </p>
      <p style="font-size:14px; line-height:1.6; color:#3f3f46; margin:0 0 24px 0;">
        Click the button below to {safe_action} your account and enroll mandatory authenticator-app MFA.
      </p>
      <p style="margin:0 0 24px 0;">
        <a href="{safe_url}" style="display:inline-block; background:#003c33; color:#ffffff; text-decoration:none; padding:12px 24px; border-radius:32px; font-size:14px; font-weight:500;">
          Set Password &amp; Activate Account
        </a>
      </p>
      <p style="font-size:12px; line-height:1.5; color:#616161; margin:0 0 12px 0;">
        Or paste this link into your browser:<br />
        <a href="{safe_url}" style="color:#1863dc; word-break:break-all;">{safe_url}</a>
      </p>
      <p style="font-size:12px; color:#75758a; border-top:1px solid #e5e7eb; padding-top:12px; margin:16px 0 0 0;">
        This one-time invite expires in {expires_hours} hours. If you did not expect this email, you can ignore it.
      </p>
    </div>
  </body>
</html>
"""

    return _send_smtp_email(
        to_email=to_email,
        subject=subject,
        plain_body=plain_body,
        html_body=html_body,
        kind="Staff invite email",
    )


def send_staff_password_reset_email(
    *,
    to_email: str,
    recipient_name: str,
    reset_url: str,
    expires_minutes: int,
) -> Dict[str, Any]:
    """Send a Super Admin password-reset email via configured SMTP server."""
    subject = "Reset your GlobalChatbot Super Admin password"

    plain_body = (
        f"Hi {recipient_name},\n\n"
        f"We received a request to reset the password for your GlobalChatbot Super Admin account ({to_email}).\n\n"
        f"Open the link below to choose a new password:\n"
        f"{reset_url}\n\n"
        f"This link expires in {expires_minutes} minutes and can only be used once. "
        "Your existing TOTP MFA requirement remains enabled after resetting your password.\n\n"
        "If you did not request a password reset, please notify security immediately and ignore this email.\n"
    )

    safe_name = html.escape(recipient_name)
    safe_email = html.escape(to_email)
    safe_url = html.escape(reset_url, quote=True)

    html_body = f"""<!DOCTYPE html>
<html>
  <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#eeece7; margin:0; padding:24px; color:#17171c;">
    <div style="max-width:560px; margin:0 auto; background:#ffffff; border:1px solid #d9d9dd; border-radius:16px; padding:32px;">
      <div style="font-size:12px; font-family:monospace; text-transform:uppercase; letter-spacing:0.06em; color:#003c33; margin-bottom:12px;">
        GlobalChatbot Super Admin
      </div>
      <h1 style="font-size:22px; font-weight:500; margin:0 0 12px 0;">Reset your staff password</h1>
      <p style="font-size:14px; line-height:1.6; color:#3f3f46; margin:0 0 16px 0;">
        Hi {safe_name}, we received a request to reset the password for <strong>{safe_email}</strong>.
      </p>
      <p style="margin:0 0 24px 0;">
        <a href="{safe_url}" style="display:inline-block; background:#003c33; color:#ffffff; text-decoration:none; padding:12px 24px; border-radius:32px; font-size:14px; font-weight:500;">
          Reset Staff Password
        </a>
      </p>
      <p style="font-size:12px; line-height:1.5; color:#616161; margin:0 0 12px 0;">
        Or paste this link into your browser:<br />
        <a href="{safe_url}" style="color:#1863dc; word-break:break-all;">{safe_url}</a>
      </p>
      <p style="font-size:12px; color:#75758a; border-top:1px solid #e5e7eb; padding-top:12px; margin:16px 0 0 0;">
        This one-time link expires in {expires_minutes} minutes. Mandatory TOTP MFA remains enabled after reset.
      </p>
    </div>
  </body>
</html>
"""

    return _send_smtp_email(
        to_email=to_email,
        subject=subject,
        plain_body=plain_body,
        html_body=html_body,
        kind="Staff password reset email",
    )
