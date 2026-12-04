import unittest
from unittest.mock import patch

from services import line_user_profile_repository as profiles


class TestLineUserProfileRepository(unittest.TestCase):
    def setUp(self):
        profiles.clear_memory_store()

    def tearDown(self):
        profiles.clear_memory_store()

    def test_missing_profile_defaults(self):
        profile = profiles.get_profile('U-missing')
        self.assertFalse(profile.is_developer)
        self.assertEqual(profile.usage_tier, 'free')
        self.assertFalse(profiles.is_developer('U-missing'))
        self.assertEqual(profiles.get_usage_tier('U-missing'), 'free')

    @patch(
        'services.line_user_profile_repository.is_supabase_configured',
        return_value=False,
    )
    def test_memory_profile_and_tier_upsert(self, _supabase_off):
        profiles.set_memory_profile('U1', is_developer=True, usage_tier='free')
        self.assertTrue(profiles.is_developer('U1'))
        updated = profiles.upsert_usage_tier('U1', 'paid')
        self.assertEqual(updated.usage_tier, 'paid')
        self.assertTrue(updated.is_developer)
        self.assertEqual(profiles.get_usage_tier('U1'), 'paid')


if __name__ == '__main__':
    unittest.main()
