from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase


class AccountsModelTests(TestCase):
    def test_user_is_owned_by_accounts(self):
        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.CustomUser")
        self.assertIs(get_user_model(), apps.get_model("accounts", "CustomUser"))
        self.assertEqual(get_user_model()._meta.db_table, "accounts_customuser")
        self.assertFalse(apps.is_installed("api"))
