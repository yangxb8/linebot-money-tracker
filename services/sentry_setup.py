"""Optional Sentry initialization for webhook / Cloud Run and console harness."""

from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

# Roughly matches former send_default_pii=False under sentry-sdk 3.x data_collection.
_DATA_COLLECTION_NO_DEFAULT_PII = {
    'user_info': False,
    'http_bodies': [],
    'graphql': {
        'document': False,
        'variables': False,
    },
    'gen_ai': {
        'inputs': False,
        'outputs': False,
    },
    'mcp': {
        'inputs': False,
        'outputs': False,
    },
    'database_query_data': False,
    'queues': False,
    'http_headers': {
        'request': {
            'mode': 'denylist',
            'terms': ['forwarded', '-ip', 'remote-', 'via', '-user'],
        },
    },
    'cookies': {
        'mode': 'denylist',
        'terms': ['forwarded', '-ip', 'remote-', 'via', '-user'],
    },
    'url_query_params': {
        'mode': 'denylist',
        'terms': ['forwarded', '-ip', 'remote-', 'via', '-user'],
    },
}


def init_sentry(*, environment: Optional[str] = None) -> bool:
    """Initialize Sentry when ``SENTRY_DSN`` is set.

    Captures ERROR+ stdlib log records as Sentry issues only (no full log
    forwarding). FastAPI/Starlette request errors are still captured when present.

    Returns True when the SDK was initialized.
    """
    dsn = (os.getenv('SENTRY_DSN') or '').strip()
    if not dsn:
        return False

    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    env = (environment or os.getenv('SENTRY_ENVIRONMENT') or os.getenv('ENV') or '').strip()
    traces_sample_rate = _float_env('SENTRY_TRACES_SAMPLE_RATE', 0.0)

    sentry_sdk.init(
        dsn=dsn,
        environment=env or None,
        traces_sample_rate=traces_sample_rate,
        data_collection=_DATA_COLLECTION_NO_DEFAULT_PII,
        integrations=[
            LoggingIntegration(
                # 3.x: breadcrumb_level (was level); level=None disables structured logs
                # (replaces removed enable_logs=False).
                breadcrumb_level=logging.ERROR,
                event_level=logging.ERROR,
                level=None,
            ),
        ],
    )
    logger.info(
        'Sentry initialized (environment=%s traces_sample_rate=%s)',
        env or 'default',
        traces_sample_rate,
    )
    return True


def _float_env(name: str, default: float) -> float:
    raw = (os.getenv(name) or '').strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning('Invalid %s=%r; using default %s', name, raw, default)
        return default
    return max(0.0, min(1.0, value))
