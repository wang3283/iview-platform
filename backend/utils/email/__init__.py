"""Email sending: SMTP / local outbox sink dual channel."""

from utils.email.config import get_delivery_mode, get_email_status, is_smtp_configured
from utils.email.dispatcher import send_email
from utils.email.file_sink import (
    clear_email_outbox,
    get_email_outbox_dir,
    list_outbox_messages,
)

__all__ = [
    "clear_email_outbox",
    "get_delivery_mode",
    "get_email_outbox_dir",
    "get_email_status",
    "is_smtp_configured",
    "list_outbox_messages",
    "send_email",
]
