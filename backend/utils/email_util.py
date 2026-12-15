"""Backward-compatible entry point; new code should use utils.email."""
from utils.email import (
    clear_email_outbox,
    get_email_outbox_dir,
    list_outbox_messages,
    send_email,
)

__all__ = [
    "clear_email_outbox",
    "get_email_outbox_dir",
    "list_outbox_messages",
    "send_email",
]
