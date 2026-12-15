
from typing import Optional

from fastapi import Request

from utils.chart_locale import normalize_chart_lang


def request_lang(request: Optional[Request]) -> str:
    """Resolve the UI language

    Args:
        request: FastAPI Request (may be None)

    Returns:
        "en" or "zh"; X-Lang first, then the first Accept-Language entry
    """
    if request is None:
        return "zh"
    raw = request.headers.get("x-lang") or ""
    if not raw:
        accept = request.headers.get("accept-language") or ""
        raw = accept.split(",")[0].strip()
    return normalize_chart_lang(raw)
