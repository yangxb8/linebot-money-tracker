"""Enqueue / coalesce monthly-report prepare jobs (Cloud Tasks or inline)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Optional, Protocol

from services.cloud_tasks_client import (
    CloudTasksNotConfigured,
    cloud_tasks_configured,
    create_http_task,
)
from services.gemini_client import GeminiClient
from services.monthly_report_period import ReportPeriod
from services.tenant_context import TenantContext

logger = logging.getLogger(__name__)

JOB_TYPE_MONTHLY_REPORT_PREPARE = 'monthly_report_prepare'


@dataclass
class EnqueueResult:
    enqueued: bool
    coalesced: bool
    task_name: str
    mode: str  # cloud_tasks | inline


def task_name_for_prepare(
    *,
    tenant_type: str,
    tenant_id: str,
    period_start: date,
    artifact_id: str,
    attempt_id: Optional[str] = None,
) -> str:
    """
    Build an idempotent-ish Cloud Tasks name.

    ``attempt_id`` must change on each *new* prepare start. Same artifact id after a
    deleted/failed task hits Cloud Tasks name tombstones (ALREADY_EXISTS with an
    empty queue); a fresh attempt_id avoids false coalesce and stuck preparing.
    Concurrent duplicate asks are coalesced by the ask-path ``preparing`` short-circuit
    before enqueue, not by reusing task names forever.
    """
    attempt = (attempt_id or uuid.uuid4().hex[:12]).strip() or uuid.uuid4().hex[:12]
    raw = (
        f'mr-prepare__{tenant_type}__{tenant_id}__{period_start.isoformat()}'
        f'__{artifact_id}__{attempt}'
    )
    safe = re.sub(r'[^A-Za-z0-9_-]', '-', raw)
    if len(safe) <= 500:
        return safe
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]
    return f'mr-prepare__{digest}'


class AsyncJobExecutor(Protocol):
    async def enqueue_monthly_report_prepare(
        self,
        *,
        artifact_id: str,
        tenant: TenantContext,
        period: ReportPeriod,
        data_fingerprint: str,
        style_fingerprint: str,
        language: str,
        gemini: Optional[GeminiClient] = None,
    ) -> EnqueueResult: ...


class InlineExecutor:
    """Local/dev/test: fire prepare on the current event loop (no Cloud Tasks)."""

    async def enqueue_monthly_report_prepare(
        self,
        *,
        artifact_id: str,
        tenant: TenantContext,
        period: ReportPeriod,
        data_fingerprint: str,
        style_fingerprint: str,
        language: str,
        gemini: Optional[GeminiClient] = None,
    ) -> EnqueueResult:
        from services.monthly_report import run_monthly_report_prepare

        attempt_id = uuid.uuid4().hex[:12]
        name = task_name_for_prepare(
            tenant_type=tenant.tenant_type,
            tenant_id=tenant.tenant_id,
            period_start=period.period_start,
            artifact_id=artifact_id,
            attempt_id=attempt_id,
        )
        if gemini is None:
            from services.metered_gemini import create_gemini_client

            gemini = create_gemini_client()

        async def _run() -> None:
            await run_monthly_report_prepare(
                tenant=tenant,
                period=period,
                artifact_id=artifact_id,
                data_fp=data_fingerprint,
                style_fp=style_fingerprint,
                language=language,
                gemini=gemini,
            )

        asyncio.create_task(_run())
        logger.info('inline_executor enqueued task_name=%s artifact=%s', name, artifact_id)
        return EnqueueResult(enqueued=True, coalesced=False, task_name=name, mode='inline')


class CloudTasksExecutor:
    async def enqueue_monthly_report_prepare(
        self,
        *,
        artifact_id: str,
        tenant: TenantContext,
        period: ReportPeriod,
        data_fingerprint: str,
        style_fingerprint: str,
        language: str,
        gemini: Optional[GeminiClient] = None,
    ) -> EnqueueResult:
        del gemini  # worker constructs its own client
        attempt_id = uuid.uuid4().hex[:12]
        name = task_name_for_prepare(
            tenant_type=tenant.tenant_type,
            tenant_id=tenant.tenant_id,
            period_start=period.period_start,
            artifact_id=artifact_id,
            attempt_id=attempt_id,
        )
        payload = {
            'job_type': JOB_TYPE_MONTHLY_REPORT_PREPARE,
            'artifact_id': artifact_id,
            'tenant_type': tenant.tenant_type,
            'tenant_id': tenant.tenant_id,
            'period_start': period.period_start.isoformat(),
            'period_end': period.period_end.isoformat(),
            'data_fingerprint': data_fingerprint,
            'style_fingerprint': style_fingerprint,
            'language': language,
            'fiscal_start_day': period.fiscal_start_day,
            'period_label': period.label,
        }
        result = await asyncio.to_thread(create_http_task, task_id=name, payload=payload)
        # Tombstone / race: never treat ALREADY_EXISTS as "job is running" without a live task.
        if result.get('coalesced') and not result.get('created'):
            retry_name = task_name_for_prepare(
                tenant_type=tenant.tenant_type,
                tenant_id=tenant.tenant_id,
                period_start=period.period_start,
                artifact_id=artifact_id,
                attempt_id=uuid.uuid4().hex[:12],
            )
            logger.warning(
                'cloud_tasks name conflict; retrying with new attempt name=%s',
                retry_name,
            )
            result = await asyncio.to_thread(
                create_http_task, task_id=retry_name, payload=payload
            )
            name = retry_name
        return EnqueueResult(
            enqueued=bool(result.get('created')),
            coalesced=bool(result.get('coalesced')),
            task_name=str(result.get('name') or name),
            mode='cloud_tasks',
        )


def get_default_executor() -> AsyncJobExecutor:
    if cloud_tasks_configured():
        return CloudTasksExecutor()
    return InlineExecutor()


async def enqueue_monthly_report_prepare(
    *,
    artifact_id: str,
    tenant: TenantContext,
    period: ReportPeriod,
    data_fingerprint: str,
    style_fingerprint: str,
    language: str,
    gemini: Optional[GeminiClient] = None,
    executor: Optional[AsyncJobExecutor] = None,
) -> EnqueueResult:
    ex = executor or get_default_executor()
    try:
        return await ex.enqueue_monthly_report_prepare(
            artifact_id=artifact_id,
            tenant=tenant,
            period=period,
            data_fingerprint=data_fingerprint,
            style_fingerprint=style_fingerprint,
            language=language,
            gemini=gemini,
        )
    except CloudTasksNotConfigured:
        logger.warning('Cloud Tasks misconfigured; falling back to InlineExecutor')
        return await InlineExecutor().enqueue_monthly_report_prepare(
            artifact_id=artifact_id,
            tenant=tenant,
            period=period,
            data_fingerprint=data_fingerprint,
            style_fingerprint=style_fingerprint,
            language=language,
            gemini=gemini,
        )
