"""Route to the file sink or SMTP by delivery_mode."""
from __future__ import annotations

from typing import Iterable

from utils.email.config import get_delivery_mode, is_smtp_configured
from utils.email.file_sink import send_via_file_sink
from utils.email.smtp_backend import send_via_smtp
from utils.log_util import get_logger


logger = get_logger("email.dispatcher")


def send_email(
    to_addrs: Iterable[str],
    subject: str,
    content: str,
    content_type: str = "plain",
) -> bool:
    """Send an email (unified entry point)

    Args:
        to_addrs: list of recipients
        subject: email subject
        content: email body
        content_type: plain / html

    Returns:
        whether it was sent successfully
    """
    addrs = [a for a in to_addrs if a]
    if not addrs:
        logger.warning("Email sending skipped: no recipients")
        return False

    mode = get_delivery_mode()
    if mode == "off":
        logger.info("Email notifications are disabled, skipping send")
        return False
    if mode == "sink":
        return send_via_file_sink(addrs, subject, content, content_type)

    if not is_smtp_configured():
        logger.error(
            "Delivery mode is smtp but credentials are not configured; edit config.py or set EMVIEW_EMAIL_SINK=1"
        )
        return False
    return send_via_smtp(addrs, subject, content, content_type)
