from django.conf import settings
from django.db import models


class PredictionHistory(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    answers_data = models.JSONField(default=dict)
    predicted_scores = models.JSONField(default=dict)
    trait_descriptions = models.JSONField(default=dict)
    graphics_data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)


class PersonalityProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    updated_at = models.DateTimeField(auto_now=True)
    # historical fields
    first_test_date = models.DateTimeField(null=True, blank=True)
    first_test_scores = models.JSONField(default=dict)
    # updated per prediction fields
    total_tests_taken = models.IntegerField(default=0)
    primary_dominant_trait = models.CharField(max_length=3, default="N/A")
    highest_variance_trait = models.CharField(max_length=3, default="N/A")
    ai_summary = models.TextField(default="")
    ai_trends_analysis = models.TextField(default="")
    ai_recommendation = models.TextField(default="")
    openness_conclusions = models.JSONField(default=dict)
    conscientiousness_conclusions = models.JSONField(default=dict)
    extraversion_conclusions = models.JSONField(default=dict)
    agreeableness_conclusions = models.JSONField(default=dict)
    neuroticism_conclusions = models.JSONField(default=dict)
    latest_test_scores = models.JSONField(default=dict)
    historical_graphics_data = models.JSONField(default=dict)
