from typing import Any

from fastapi import status


class BizError(Exception):
    """Business exception; the front-end api.js interceptor shows a unified message by code

    Attributes:
        code: business error code (5 digits); see the constants below for ranges
        message: error message
        http_status: corresponding HTTP status code
    """

    def __init__(self, code: int, message: str, http_status: int = status.HTTP_400_BAD_REQUEST,
                 detail: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.detail = detail


# General 10000-10999
ERR_OK = 0
ERR_PARAM_INVALID = 10001
ERR_NOT_FOUND = 10002
ERR_UNAUTHORIZED = 10003
ERR_FORBIDDEN = 10004
ERR_INTERNAL = 10500

# Auth 20000-20999
ERR_LOGIN_FAILED = 20001
ERR_TOKEN_EXPIRED = 20002
ERR_USER_EXISTS = 20003

# Images 30000-30999
ERR_IMAGE_NOT_FOUND = 30001
ERR_IMAGE_FORMAT = 30002
ERR_IMAGE_TOO_LARGE = 30003
ERR_SCALE_MISSING = 30010

# AI tasks 40000-40999
ERR_MODEL_NOT_FOUND = 40001
ERR_TASK_FAILED = 40002

# Annotation 50000-50999
ERR_ANNOTATION_INVALID = 50001

# Statistics 60000-60999
ERR_STATS_NO_DATA = 60001

# Comparison 70000-70999
# Reports 80000-80999
ERR_REPORT_RENDER = 80001

# Teaching 90000-90999
