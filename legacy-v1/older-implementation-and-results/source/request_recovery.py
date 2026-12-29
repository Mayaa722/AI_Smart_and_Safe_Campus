"""Recovery classification; persistent request/token budgets remain authoritative."""
import random
import re
import math
import time
from datetime import timezone
from email.utils import parsedate_to_datetime


def transient_failure(message):
    if 'provider_cooldown:' in message:return False
    return any(code in message for code in (
        'provider_http_408', 'provider_http_429', 'provider_http_500',
        'provider_http_502', 'provider_http_503', 'provider_http_504',
        'ReadTimeout', 'ConnectTimeout', 'ConnectionError', 'ProxyError'))


def groq_output_ceiling(description):
    """Read a per-request oversized-output rejection, distinct from a spent quota window."""
    if 'request too large' not in description.casefold():
        return None
    match = re.search(r'\(OTPM\):\s*Limit\s+([\d,]+),\s*Requested\s+([\d,]+)', description, re.I)
    if match:
        limit, requested = (int(value.replace(',', '')) for value in match.groups())
        if 0 < limit < requested:
            return limit
    return None


def retry_delay(attempt, base=10, retry_after=0):
    return max(float(retry_after), min(60, base * 2 ** attempt + random.uniform(0, 3)))


def retry_after_seconds(headers, observed_at=None):
    value = next((value for key, value in headers.items() if key.lower() == 'retry-after'), '')
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            date = parsedate_to_datetime(str(value))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            seconds = date.timestamp() - (time.time() if observed_at is None else observed_at)
        except (ValueError, TypeError, OverflowError):
            return 0.0
    return max(0.0, seconds) if math.isfinite(seconds) else 0.0
