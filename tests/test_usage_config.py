import unittest

from services.usage_config import (
    get_free_tier_limits,
    get_limits_for_tier,
    get_paid_tier_limits,
)
from services.usage_repository import current_jst_year_month


class TestUsageConfig(unittest.TestCase):
    def test_free_tier_defaults(self):
        limits = get_free_tier_limits()
        self.assertEqual(limits.monthly_total, 300)
        self.assertEqual(limits.monthly_receipt_analyses, 100)
        self.assertEqual(limits.rate_per_minute, 10)
        self.assertEqual(limits.rate_per_day, 100)
        self.assertEqual(limits.max_text_words, 1000)
        self.assertEqual(limits.max_image_bytes, 10 * 1024 * 1024)

    def test_paid_tier_defaults_higher_than_free(self):
        free = get_free_tier_limits()
        paid = get_paid_tier_limits()
        self.assertEqual(paid.tier, 'paid')
        self.assertGreater(paid.monthly_total, free.monthly_total)
        self.assertGreater(paid.monthly_receipt_analyses, free.monthly_receipt_analyses)

    def test_get_limits_for_tier(self):
        self.assertEqual(get_limits_for_tier('paid').tier, 'paid')
        self.assertEqual(get_limits_for_tier('free').tier, 'free')
        self.assertEqual(get_limits_for_tier('unknown').tier, 'free')

    def test_jst_year_month_format(self):
        value = current_jst_year_month()
        self.assertRegex(value, r'^\d{4}-\d{2}$')


if __name__ == '__main__':
    unittest.main()
