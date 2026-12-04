"""Worker HTTP route auth + status mapping."""

from __future__ import annotations

import os
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

os.environ.setdefault('LINE_CHANNEL_SECRET', 'test_secret')
os.environ.setdefault('LINE_CHANNEL_ACCESS_TOKEN', 'test_token')
os.environ.setdefault('GEMINI_API_KEY', 'test_gemini_key')

from starlette.testclient import TestClient

import main
from services.monthly_report_period import ReportPeriod
from services.monthly_report_repository import (
    clear_memory_store,
    mark_failed,
    upsert_preparing,
)
from services.tenant_context import TenantContext


@pytest.fixture(autouse=True)
def _clear_store(monkeypatch):
    monkeypatch.setattr(
        'services.monthly_report_repository.is_supabase_configured',
        lambda: False,
    )
    clear_memory_store()
    yield
    clear_memory_store()


@pytest.fixture
def worker_client(monkeypatch):
    monkeypatch.setenv('REPORT_WORKER_SHARED_SECRET', 'test-worker-secret')
    monkeypatch.delenv('CLOUD_TASKS_PROJECT', raising=False)
    monkeypatch.delenv('CLOUD_TASKS_LOCATION', raising=False)
    monkeypatch.delenv('CLOUD_TASKS_QUEUE', raising=False)
    monkeypatch.delenv('REPORT_WORKER_URL', raising=False)
    with TestClient(main.app) as client:
        yield client


def _payload(**overrides):
    base = {
        'job_type': 'monthly_report_prepare',
        'artifact_id': 'art-w1',
        'tenant_type': 'user',
        'tenant_id': 'U-worker',
        'period_start': '2026-10-01',
        'period_end': '2026-10-31',
        'data_fingerprint': 'df',
        'style_fingerprint': 'sf',
        'language': 'en',
        'fiscal_start_day': 1,
        'period_label': 'Oct 2026',
    }
    base.update(overrides)
    return base


def test_worker_unauthorized_without_secret(worker_client):
    resp = worker_client.post(
        '/internal/jobs/monthly-report-prepare',
        json=_payload(),
    )
    assert resp.status_code == 401


def test_worker_noop_missing_artifact(worker_client):
    resp = worker_client.post(
        '/internal/jobs/monthly-report-prepare',
        json=_payload(),
        headers={'X-Report-Worker-Secret': 'test-worker-secret'},
    )
    assert resp.status_code == 200
    assert resp.json()['status'] == 'noop_missing'


def test_worker_hard_failure_returns_200_failed(worker_client, monkeypatch):
    tenant = TenantContext.personal('U-worker')
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )
    art = upsert_preparing(tenant, period, data_fingerprint='df', style_fingerprint='sf')

    failed = mark_failed(
        tenant,
        period,
        artifact_id=art.id,
        data_fingerprint='df',
        style_fingerprint='sf',
        error_code='prepare_failed',
    )

    monkeypatch.setattr(main, 'gemini_client', MagicMock())
    with patch(
        'services.monthly_report.run_monthly_report_prepare',
        AsyncMock(return_value=failed),
    ):
        resp = worker_client.post(
            '/internal/jobs/monthly-report-prepare',
            json=_payload(artifact_id=art.id),
            headers={'X-Report-Worker-Secret': 'test-worker-secret'},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body['status'] == 'failed'
    assert body.get('error_code') == 'prepare_failed'


def test_worker_exception_clears_preparing_status(worker_client, monkeypatch):
    from services.monthly_report_repository import get_artifact

    tenant = TenantContext.personal('U-worker')
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )
    art = upsert_preparing(tenant, period, data_fingerprint='df', style_fingerprint='sf')
    assert art.status == 'preparing'

    monkeypatch.setattr(main, 'gemini_client', MagicMock())
    with patch(
        'services.monthly_report.run_monthly_report_prepare',
        AsyncMock(side_effect=RuntimeError('boom')),
    ):
        resp = worker_client.post(
            '/internal/jobs/monthly-report-prepare',
            json=_payload(artifact_id=art.id),
            headers={'X-Report-Worker-Secret': 'test-worker-secret'},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body['status'] == 'failed'
    assert body.get('error_code') == 'prepare_failed'
    stored = get_artifact(tenant, period.period_start)
    assert stored is not None
    assert stored.status == 'failed'
    assert stored.error_code == 'prepare_failed'


def test_worker_already_ready(worker_client, monkeypatch):
    from services.monthly_report_repository import mark_ready

    tenant = TenantContext.personal('U-worker')
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )
    art = mark_ready(
        tenant,
        period,
        artifact_id='art-ready',
        data_fingerprint='df',
        style_fingerprint='sf',
        insight_text='ok',
        snapshot_json={},
        png_bytes=b'\x89PNG',
    )
    monkeypatch.setattr(main, 'gemini_client', MagicMock())
    resp = worker_client.post(
        '/internal/jobs/monthly-report-prepare',
        json=_payload(artifact_id=art.id),
        headers={'X-Report-Worker-Secret': 'test-worker-secret'},
    )
    assert resp.status_code == 200
    assert resp.json()['status'] == 'already_ready'
