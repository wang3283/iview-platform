"""Read email settings from config; decide whether SMTP is configured and the current delivery channel."""
from __future__ import annotations

from typing import Any, Dict

import config

_PLACEHOLDER_HOSTS = frozenset({"", "smtp.example.com"})
_PLACEHOLDER_PASSWORDS = frozenset({"", "your_email_password"})


def is_notify_enabled() -> bool:
    """Master switch for business notifications (EMVIEW_NOTIFY=1)"""
    return bool(getattr(config, "EMAIL_NOTIFY_ENABLED", False))


def is_file_sink_enabled() -> bool:
    """Whether to write to the local outbox (EMVIEW_EMAIL_SINK=1)"""
    return bool(getattr(config, "EMAIL_FILE_SINK", False))


def is_smtp_configured() -> bool:
    """Whether SMTP credentials have been changed from placeholders to a deliverable configuration"""
    host = getattr(config, "EMAIL_HOST", "") or ""
    password = getattr(config, "EMAIL_PASSWORD", "") or ""
    user = getattr(config, "EMAIL_USER", "") or ""
    if host in _PLACEHOLDER_HOSTS:
        return False
    if password in _PLACEHOLDER_PASSWORDS:
        return False
    return bool(user)


def get_delivery_mode() -> str:
    """Current delivery mode: off | sink | smtp

    Priority: notifications off -> off; sink switch -> sink; otherwise smtp.
    """
    if not is_notify_enabled():
        return "off"
    if is_file_sink_enabled():
        return "sink"
    return "smtp"


def get_smtp_settings() -> Dict[str, Any]:
    """SMTP connection parameters (read-only snapshot)"""
    return {
        "host": getattr(config, "EMAIL_HOST", ""),
        "port": int(getattr(config, "EMAIL_PORT", 465)),
        "user": getattr(config, "EMAIL_USER", ""),
        "use_ssl": bool(getattr(config, "EMAIL_USE_SSL", True)),
        "configured": is_smtp_configured(),
    }


def get_email_status() -> Dict[str, Any]:
    """Email channel status shown by notify / deps / the admin side"""
    from utils.email.file_sink import get_email_outbox_dir, list_outbox_messages

    mode = get_delivery_mode()
    smtp = get_smtp_settings()
    outbox = get_email_outbox_dir()
    msgs = list_outbox_messages()
    return {
        "enabled": is_notify_enabled(),
        "delivery_mode": mode,
        "file_sink": mode == "sink",
        "smtp": smtp,
        "smtp_ready": smtp["configured"],
        "admin": getattr(config, "EMAIL_NOTIFY_ADMIN", ""),
        "outbox_dir": outbox,
        "outbox_count": len(msgs),
    }
