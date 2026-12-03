"""Thin Cloud Tasks HTTP enqueue wrapper (env-gated)."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class CloudTasksNotConfigured(RuntimeError):
    """Raised when Cloud Tasks env is incomplete."""


def cloud_tasks_configured() -> bool:
    return bool(
        (os.getenv('CLOUD_TASKS_PROJECT') or os.getenv('GOOGLE_CLOUD_PROJECT') or '').strip()
        and (os.getenv('CLOUD_TASKS_LOCATION') or '').strip()
        and (os.getenv('CLOUD_TASKS_QUEUE') or '').strip()
        and (os.getenv('REPORT_WORKER_URL') or '').strip()
        and (os.getenv('CLOUD_TASKS_OIDC_SERVICE_ACCOUNT') or '').strip()
    )


def _project() -> str:
    return (
        os.getenv('CLOUD_TASKS_PROJECT')
        or os.getenv('GOOGLE_CLOUD_PROJECT')
        or ''
    ).strip()


def create_http_task(
    *,
    task_id: str,
    payload: Dict[str, Any],
    url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create an HTTP Cloud Task with OIDC.

    Returns dict with keys: name, created (True), coalesced (False).
    On ALREADY_EXISTS-style conflicts, returns created=False, coalesced=True.
    """
    if not cloud_tasks_configured():
        raise CloudTasksNotConfigured('Cloud Tasks environment is not configured')

    project = _project()
    location = os.getenv('CLOUD_TASKS_LOCATION', '').strip()
    queue = os.getenv('CLOUD_TASKS_QUEUE', '').strip()
    worker_url = (url or os.getenv('REPORT_WORKER_URL') or '').strip()
    sa = os.getenv('CLOUD_TASKS_OIDC_SERVICE_ACCOUNT', '').strip()
    audience = (os.getenv('WORKER_OIDC_AUDIENCE') or worker_url).strip()

    safe_id = re.sub(r'[^A-Za-z0-9_-]', '-', task_id)[:500]
    parent = f'projects/{project}/locations/{location}/queues/{queue}'
    task_name = f'{parent}/tasks/{safe_id}'

    try:
        from google.cloud import tasks_v2
        from google.api_core import exceptions as gax_exceptions
    except ImportError as exc:
        raise CloudTasksNotConfigured(
            'google-cloud-tasks is not installed'
        ) from exc

    client = tasks_v2.CloudTasksClient()
    task = {
        'name': task_name,
        'http_request': {
            'http_method': tasks_v2.HttpMethod.POST,
            'url': worker_url,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps(payload).encode('utf-8'),
            'oidc_token': {
                'service_account_email': sa,
                'audience': audience,
            },
        },
    }
    try:
        created = client.create_task(request={'parent': parent, 'task': task})
        logger.info('cloud_tasks created name=%s', created.name)
        return {'name': created.name, 'created': True, 'coalesced': False}
    except gax_exceptions.AlreadyExists:
        logger.info('cloud_tasks coalesced name=%s', task_name)
        return {'name': task_name, 'created': False, 'coalesced': True}
    except Exception:
        logger.exception('cloud_tasks create_task failed name=%s', task_name)
        raise
