"""Shared SlowAPI rate limiter for the Super Admin API."""

from __future__ import annotations

from slowapi import Limiter

from admin.backend.dependencies import get_client_ip

admin_limiter = Limiter(key_func=get_client_ip)
