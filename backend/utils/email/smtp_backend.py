"""Send email via SMTP in production."""
from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Iterable

import config
from utils.email.config import is_smtp_configured
from utils.log_util import get_logger


logger = get_logger("email.smtp")


def send_via_smtp(
    to_addrs: Iterable[str],
    subject: str,
    content: str,
    content_type: str = "plain",
) -> bool:
    """Send an email via SMTP

    Args:
        to_addrs: list of recipients
        subject: subject line
        content: body
        content_type: plain / html

    Returns:
        True if sent successfully
    """
    addrs = [a for a in to_addrs if a]
    if not addrs:
        logger.warning("SMTP send skipped: no recipients")
        return False
    if not is_smtp_configured():
        logger.error(
            "SMTP not configured: set EMAIL_HOST/USER/PASSWORD in config.py, "
            "or use EMVIEW_EMAIL_SINK=1 in development"
        )
        return False

    try:
        msg = MIMEMultipart()
        msg["From"] = config.EMAIL_USER
        msg["To"] = ", ".join(addrs)
        msg["Subject"] = subject
        msg.attach(MIMEText(content, content_type, "utf-8"))

        cls = smtplib.SMTP_SSL if config.EMAIL_USE_SSL else smtplib.SMTP
        with cls(config.EMAIL_HOST, config.EMAIL_PORT) as smtp:
            smtp.login(config.EMAIL_USER, config.EMAIL_PASSWORD)
            smtp.sendmail(config.EMAIL_USER, addrs, msg.as_string())
        logger.info("SMTP email sent to=%s subject=%s", addrs, subject)
        return True
    except Exception as exc:
        logger.error("SMTP email failed: %s", exc)
        return False
