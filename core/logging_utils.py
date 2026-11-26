"""Logging filters that redact sensitive secrets and tokens."""

import logging
import re

SENSITIVE_PATTERN = re.compile(
    r'(?i)(password|secret|token|authorization|api_key|viber_bot_token|client_secret)\s*([:=])\s*([^\s,;]+)'
)


class SensitiveDataFilter(logging.Filter):
    """Mask secret tokens or passwords in formatted log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = SENSITIVE_PATTERN.sub(r'\1\2[REDACTED]', record.msg)
        return True
