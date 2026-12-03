from datetime import timedelta

from django.test import SimpleTestCase
from rest_framework_simplejwt.settings import api_settings


class TokenLifetimeTests(SimpleTestCase):
    def test_access_token_outlives_a_test_session(self):
        # The web client does not refresh tokens; 5 minutes (the default) logged users out mid-test.
        self.assertEqual(api_settings.ACCESS_TOKEN_LIFETIME, timedelta(hours=12))
        self.assertEqual(api_settings.REFRESH_TOKEN_LIFETIME, timedelta(days=7))
