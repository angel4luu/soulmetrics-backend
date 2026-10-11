from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase

from assessments.models import PersonalityProfile, PredictionHistory


class AssessmentsModelTests(TestCase):
    def test_models_belong_to_assessments_and_reference_accounts(self):
        for model in [PredictionHistory, PersonalityProfile]:
            with self.subTest(model=model.__name__):
                self.assertIs(apps.get_model("assessments", model.__name__), model)
                self.assertEqual(
                    model._meta.db_table, f"assessments_{model.__name__.lower()}"
                )
                self.assertIs(
                    model._meta.get_field("user").remote_field.model, get_user_model()
                )

    def test_user_deletion_cascades_to_assessments(self):
        user = get_user_model().objects.create_user(username="cascade")
        PredictionHistory.objects.create(user=user)
        PersonalityProfile.objects.create(user=user)
        user.delete()
        self.assertFalse(PredictionHistory.objects.exists())
        self.assertFalse(PersonalityProfile.objects.exists())

    def test_prediction_history_admin_registration_is_preserved(self):
        self.assertTrue(admin.site.is_registered(PredictionHistory))
        self.assertFalse(admin.site.is_registered(PersonalityProfile))
