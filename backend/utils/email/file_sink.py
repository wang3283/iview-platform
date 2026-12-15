"""For development/E2E, write emails to JSON files without a real SMTP server."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Iterable, List

import config
from utils.log_util import get_logger


logger = get_logger("email.file_sink")


def _project_root() -> str:
    """Project root directory (one level above backend/)"""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def get_email_outbox_dir() -> str:
    """Absolute path of the email outbox directory"""
    rel = getattr(config, "EMAIL_SINK_DIR", "data/email_outbox")
    if os.path.isabs(rel):
        return rel
    return os.path.join(_project_root(), rel)


def list_outbox_messages() -> List[str]:
    """List the email JSON file paths in the outbox"""
    outbox = get_email_outbox_dir()
    if not os.path.isdir(outbox):
        return []
    return sorted(
        os.path.join(outbox, name)
        for name in os.listdir(outbox)
        if name.endswith(".json")
    )


def clear_email_outbox() -> int:
    """Clear the outbox and return the number of files deleted"""
    removed = 0
    for path in list_outbox_messages():
        try:
            os.remove(path)
            removed += 1
        except OSError:
            pass
    return removed


def send_via_file_sink(
    to_addrs: Iterable[str],
    subject: str,
    content: str,
    content_type: str,
) -> bool:
    """Write the email to the local outbox"""
    addrs = [a for a in to_addrs if a]
    outbox = get_email_outbox_dir()
    os.makedirs(outbox, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    fname = f"{ts}_{uuid.uuid4().hex[:8]}.json"
    path = os.path.join(outbox, fname)
    payload = {
        "to": addrs,
        "subject": subject,
        "content": content,
        "content_type": content_type,
        "from": getattr(config, "EMAIL_USER", ""),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    logger.info("Email written to outbox: %s", path)
    return True
