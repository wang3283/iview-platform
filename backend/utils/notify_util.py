"""Business-layer email notifications: training finished."""
from typing import List, Optional, Tuple

import config
from models.mysql.user import User
from sqlalchemy.orm import Session
from utils.email_util import send_email
from utils.log_util import get_logger

logger = get_logger("notify_util")


def _resolve_recipients(db: Session, user_id: Optional[str]) -> List[str]:
    """Parse the list of notification recipient emails"""
    addrs: List[str] = []
    if user_id:
        row = db.query(User).filter(User.user_id == user_id).first()
        if row and row.email:
            addrs.append(row.email)
    admin = getattr(config, "EMAIL_NOTIFY_ADMIN", "") or ""
    if admin and admin not in addrs:
        addrs.append(admin)
    return addrs


def _should_send() -> bool:
    """Whether email notification is enabled"""
    return bool(getattr(config, "EMAIL_NOTIFY_ENABLED", False))


def build_training_email(training_id: str, model_name: str,
                         output_model_id: Optional[str]) -> Tuple[str, str]:
    """Build the subject and body of the training-finished email"""
    subject = f"[iView] Training job finished - {training_id}"
    body = (
        f"Training job {training_id} is done.\n\n"
        f"Model name: {model_name}\n"
        f"Output model ID: {output_model_id or '—'}\n\n"
        "Please sign in to iView to view the training details and evaluation measures."
    )
    return subject, body


def get_notify_status() -> dict:
    """Return the email notification configuration and outbox status"""
    from utils.email.config import get_email_status

    status = get_email_status()
    # Compatible with legacy field names
    status["smtp_host"] = status.get("smtp", {}).get("host", "")
    return status


def notify_training_complete(db: Session, *, training_id: str, model_name: str,
                             output_model_id: Optional[str],
                             created_by: Optional[str]) -> bool:
    """Send an email notification after training finishes"""
    subject, body = build_training_email(training_id, model_name, output_model_id)
    if not _should_send():
        logger.info("Email notification disabled, skipping training notification: %s", training_id)
        return False
    recipients = _resolve_recipients(db, created_by)
    if not recipients:
        logger.info("Training notification has no recipients training_id=%s user=%s", training_id, created_by)
        return False
    ok = send_email(recipients, subject, body)
    if ok:
        logger.info("Training-finished email sent training_id=%s to=%s", training_id, recipients)
    return ok

