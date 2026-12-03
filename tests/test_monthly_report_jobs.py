"""Unit tests for monthly-report job enqueue / coalesce / inline executor."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.cloud_tasks_client import CloudTasksNotConfigured
from services.monthly_report_jobs import (
    CloudTasksExecutor,
    EnqueueResult,
    InlineExecutor,
    enqueue_monthly_report_prepare,
    task_name_for_prepare,
)
from services.monthly_report_period import ReportPeriod
from services.tenant_context import TenantContext


def _period() -> ReportPeriod:
    return ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )


def test_task_name_for_prepare_is_stable_and_safe():
    name = task_name_for_prepare(
        tenant_type='user',
        tenant_id='U/abc:def',
        period_start=date(2026, 10, 1),
        artifact_id='art-1',
        attempt_id='attempt1',
    )
    assert name.startswith('mr-prepare__')
    assert '/' not in name
    assert ':' not in name
    again = task_name_for_prepare(
        tenant_type='user',
        tenant_id='U/abc:def',
        period_start=date(2026, 10, 1),
        artifact_id='art-1',
        attempt_id='attempt1',
    )
    assert name == again
    other = task_name_for_prepare(
        tenant_type='user',
        tenant_id='U/abc:def',
        period_start=date(2026, 10, 1),
        artifact_id='art-1',
        attempt_id='attempt2',
    )
    assert name != other


@pytest.mark.asyncio
async def test_inline_executor_invokes_prepare():
    prepare = AsyncMock(return_value=MagicMock(status='ready'))
    tenant = TenantContext.personal('U-jobs')
    with patch('services.monthly_report.run_monthly_report_prepare', prepare):
        result = await InlineExecutor().enqueue_monthly_report_prepare(
            artifact_id='art-inline',
            tenant=tenant,
            period=_period(),
            data_fingerprint='df',
            style_fingerprint='sf',
            language='en',
            gemini=MagicMock(),
        )
        # Allow scheduled task to run
        import asyncio

        await asyncio.sleep(0.05)

    assert isinstance(result, EnqueueResult)
    assert result.enqueued is True
    assert result.coalesced is False
    assert result.mode == 'inline'
    prepare.assert_awaited()


@pytest.mark.asyncio
async def test_cloud_tasks_executor_coalesce_on_already_exists():
    tenant = TenantContext.personal('U-ct')
    with patch(
        'services.monthly_report_jobs.create_http_task',
        return_value={'name': 'projects/p/locations/l/queues/q/tasks/t', 'created': False, 'coalesced': True},
    ):
        result = await CloudTasksExecutor().enqueue_monthly_report_prepare(
            artifact_id='art-ct',
            tenant=tenant,
            period=_period(),
            data_fingerprint='df',
            style_fingerprint='sf',
            language='en',
        )

    assert result.enqueued is False
    assert result.coalesced is True
    assert result.mode == 'cloud_tasks'


@pytest.mark.asyncio
async def test_enqueue_falls_back_to_inline_when_tasks_misconfigured():
    prepare = AsyncMock(return_value=MagicMock(status='ready'))
    with patch(
        'services.monthly_report_jobs.cloud_tasks_configured', return_value=True
    ), patch(
        'services.monthly_report_jobs.CloudTasksExecutor.enqueue_monthly_report_prepare',
        AsyncMock(side_effect=CloudTasksNotConfigured('missing')),
    ), patch(
        'services.monthly_report.run_monthly_report_prepare', prepare
    ):
        result = await enqueue_monthly_report_prepare(
            artifact_id='art-fb',
            tenant=TenantContext.personal('U-fb'),
            period=_period(),
            data_fingerprint='df',
            style_fingerprint='sf',
            language='en',
            gemini=MagicMock(),
        )
        import asyncio

        await asyncio.sleep(0.05)

    assert result.mode == 'inline'
    prepare.assert_awaited()


@pytest.mark.asyncio
async def test_already_exists_retries_with_new_attempt_name():
    """Tombstone ALREADY_EXISTS must not leave preparing with no live task."""
    calls = {'n': 0}
    names: list[str] = []

    def create_side_effect(*, task_id, **_kwargs):
        calls['n'] += 1
        names.append(task_id)
        if calls['n'] == 1:
            return {'name': task_id, 'created': False, 'coalesced': True}
        return {'name': task_id, 'created': True, 'coalesced': False}

    tenant = TenantContext.personal('U-coal')
    with patch('services.monthly_report_jobs.create_http_task', side_effect=create_side_effect):
        result = await CloudTasksExecutor().enqueue_monthly_report_prepare(
            artifact_id='art-coal',
            tenant=tenant,
            period=_period(),
            data_fingerprint='df',
            style_fingerprint='sf',
            language='en',
        )

    assert result.enqueued and not result.coalesced
    assert calls['n'] == 2
    assert names[0] != names[1]
