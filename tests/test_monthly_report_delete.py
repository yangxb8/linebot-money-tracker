import unittest
from datetime import date

from services import monthly_report_repository as repo
from services.monthly_report_period import ReportPeriod
from services.tenant_context import TenantContext


class TestMonthlyReportDelete(unittest.TestCase):
    def setUp(self):
        repo.clear_memory_store()
        self.tenant = TenantContext(
            tenant_type='user',
            tenant_id='U-test',
            logged_by_line_user_id='U-test',
        )
        self.period = ReportPeriod(
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            fiscal_start_day=1,
            label='2026-11',
        )

    def tearDown(self):
        repo.clear_memory_store()

    def test_delete_removes_ready_artifact_and_keeps_tips(self):
        preparing = repo.upsert_preparing(
            self.tenant,
            self.period,
            data_fingerprint='d1',
            style_fingerprint='s1',
        )
        repo.mark_ready(
            self.tenant,
            self.period,
            artifact_id=preparing.id,
            data_fingerprint='d1',
            style_fingerprint='s1',
            insight_text='ok',
            snapshot_json={'total': 1},
            png_bytes=b'png',
        )
        repo.mark_tip_shown(self.tenant, self.period.period_start)
        self.assertTrue(repo.tip_already_shown(self.tenant, self.period.period_start))

        deleted = repo.delete_artifact(self.tenant, self.period.period_start)
        self.assertTrue(deleted)
        self.assertIsNone(repo.get_artifact(self.tenant, self.period.period_start))
        self.assertTrue(repo.tip_already_shown(self.tenant, self.period.period_start))

    def test_delete_missing_returns_false(self):
        self.assertFalse(repo.delete_artifact(self.tenant, date(2020, 1, 1)))


if __name__ == '__main__':
    unittest.main()
