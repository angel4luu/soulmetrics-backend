from django.utils import timezone
from rest_framework import serializers

from assessments.models import PredictionHistory
from assessments.services.analysis import recommendation_with_support


class PredictionInputSerializer(serializers.Serializer):
    # The 15 IPIP items the Big Five model was trained on (Likert 1-5, as answered).
    EXT4 = serializers.IntegerField(min_value=1, max_value=5)
    EXT5 = serializers.IntegerField(min_value=1, max_value=5)
    EXT7 = serializers.IntegerField(min_value=1, max_value=5)
    AGR4 = serializers.IntegerField(min_value=1, max_value=5)
    AGR5 = serializers.IntegerField(min_value=1, max_value=5)
    AGR9 = serializers.IntegerField(min_value=1, max_value=5)
    CSN1 = serializers.IntegerField(min_value=1, max_value=5)
    CSN5 = serializers.IntegerField(min_value=1, max_value=5)
    CSN6 = serializers.IntegerField(min_value=1, max_value=5)
    EST1 = serializers.IntegerField(min_value=1, max_value=5)
    EST6 = serializers.IntegerField(min_value=1, max_value=5)
    EST8 = serializers.IntegerField(min_value=1, max_value=5)
    OPN1 = serializers.IntegerField(min_value=1, max_value=5)
    OPN2 = serializers.IntegerField(min_value=1, max_value=5)
    OPN10 = serializers.IntegerField(min_value=1, max_value=5)


class PredictionResultSerializer(serializers.Serializer):
    status = serializers.CharField(default="success")
    personality_prediction = serializers.JSONField(source="predicted_scores")
    trait_descriptions = serializers.JSONField()
    graphics_data = serializers.JSONField()
    message = serializers.CharField(default="Predicción realizada correctamente")


class PredictionHistorySerializer(serializers.ModelSerializer):
    # Leave datetime encoding to the renderer, as in the original responses.
    created_at = serializers.DateTimeField(format=None)

    class Meta:
        model = PredictionHistory
        fields = (
            "id",
            "answers_data",
            "predicted_scores",
            "trait_descriptions",
            "graphics_data",
            "created_at",
        )


class ReportMetadataSerializer(serializers.Serializer):
    total_tests_taken = serializers.IntegerField()
    first_test_date = serializers.DateTimeField(format=None)
    days_active = serializers.SerializerMethodField()
    primary_dominant_trait = serializers.CharField()
    highest_variance_trait = serializers.CharField()

    def get_days_active(self, profile):
        return (timezone.now() - profile.first_test_date).days


class AIConclusionsSerializer(serializers.Serializer):
    summary = serializers.CharField(source="ai_summary")
    trends_analysis = serializers.CharField(source="ai_trends_analysis")
    recommendation = serializers.SerializerMethodField()

    def get_recommendation(self, profile):
        return recommendation_with_support(profile)


class TraitConclusionsSerializer(serializers.Serializer):
    Openness = serializers.JSONField(source="openness_conclusions")
    Conscientiousness = serializers.JSONField(source="conscientiousness_conclusions")
    Extraversion = serializers.JSONField(source="extraversion_conclusions")
    Agreeableness = serializers.JSONField(source="agreeableness_conclusions")
    Neuroticism = serializers.JSONField(source="neuroticism_conclusions")


class HistoricalBaselinesSerializer(serializers.Serializer):
    first_test_scores = serializers.JSONField()
    latest_test_scores = serializers.JSONField()


class PersonalityProfileSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    user_id = serializers.IntegerField()
    has_personality_profile = serializers.BooleanField(default=True)
    last_updated = serializers.DateTimeField(source="updated_at", format=None)
    report_metadata = ReportMetadataSerializer(source="*")
    ai_conclusions = AIConclusionsSerializer(source="*")
    traits_conclusions = TraitConclusionsSerializer(source="*")
    historical_baselines = HistoricalBaselinesSerializer(source="*")
    graphics_data = serializers.JSONField(source="historical_graphics_data")


class EmptyPersonalityProfileSerializer(serializers.Serializer):
    has_personality_profile = serializers.BooleanField(default=False)
    report_metadata = serializers.DictField(default=dict)
    ai_conclusions = serializers.DictField(default=dict)
    traits_conclusions = serializers.DictField(default=dict)
    historical_baselines = serializers.DictField(default=dict)
    graphics_data = serializers.DictField(default=dict)
