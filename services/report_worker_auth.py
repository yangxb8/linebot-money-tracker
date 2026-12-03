"""Auth for internal monthly-report worker HTTP endpoint."""

from __future__ import annotations

import logging
import os
from typing import Optional

from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)


def _shared_secret() -> str:
    return (os.getenv('REPORT_WORKER_SHARED_SECRET') or '').strip()


def _oidc_audience() -> str:
    return (
        os.getenv('WORKER_OIDC_AUDIENCE')
        or os.getenv('REPORT_WORKER_URL')
        or ''
    ).strip()


def _expected_sa_email() -> str:
    return (os.getenv('CLOUD_TASKS_OIDC_SERVICE_ACCOUNT') or '').strip()


def verify_worker_request(
    request: Request,
    authorization: Optional[str] = None,
    x_report_worker_secret: Optional[str] = None,
) -> None:
    """Raise HTTPException 401 if the worker call is not authenticated."""
    secret = _shared_secret()
    if secret and (x_report_worker_secret or '').strip() == secret:
        return

    auth = authorization or request.headers.get('Authorization') or ''
    if not auth.lower().startswith('bearer '):
        logger.warning('report worker auth missing bearer')
        raise HTTPException(status_code=401, detail='unauthorized')

    token = auth.split(' ', 1)[1].strip()
    audience = _oidc_audience()
    if not audience:
        logger.warning('report worker OIDC audience unset')
        raise HTTPException(status_code=401, detail='unauthorized')

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token
    except ImportError as exc:
        logger.exception('google-auth unavailable for OIDC verify')
        raise HTTPException(status_code=401, detail='unauthorized') from exc

    try:
        claims = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=audience,
        )
    except Exception as exc:
        logger.warning('report worker OIDC verify failed: %s', exc)
        raise HTTPException(status_code=401, detail='unauthorized') from exc

    expected_email = _expected_sa_email()
    email = str(claims.get('email') or '')
    if expected_email and email and email != expected_email:
        logger.warning(
            'report worker OIDC email mismatch got=%s expected=%s',
            email,
            expected_email,
        )
        raise HTTPException(status_code=401, detail='unauthorized')
