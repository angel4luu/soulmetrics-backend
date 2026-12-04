import numpy as np

from assessments.models import PersonalityProfile, PredictionHistory
from assessments.services.analysis import (
    FALLBACK_RECOMMENDATION,
    FALLBACK_SUMMARY,
    FALLBACK_TRENDS,
)
from assessments.traits import get_trait_conclusions


def update_personality_profile(user):
    """Recalculate persisted profile fields from this user's assessment history."""
    histories = PredictionHistory.objects.filter(user=user).order_by("created_at")

    if not histories.exists():
        return

    latest_history = histories.latest("created_at")
    latest_test_scores = latest_history.predicted_scores
    first_history = histories.first()

    traits = ["EXT", "AGR", "CSN", "EST", "OPN"]

    historical_graphics_data = {
        "line_chart": {
            "title": "Trait Evolution Timeline",
            "x_axis_labels": [h.created_at.strftime("%b %Y") for h in histories],
            "datasets": [],
        },
        "comparison_radar_chart": {
            "title": "Baseline Shift (First vs. Latest)",
            "labels": traits,
            "datasets": [
                {
                    "label": "Initial Baseline",
                    "data": [
                        first_history.predicted_scores.get(trait, {}).get("score", 0)
                        for trait in traits
                    ],
                },
                {
                    "label": "Current Status",
                    "data": [
                        latest_history.predicted_scores.get(trait, {}).get("score", 0)
                        for trait in traits
                    ],
                },
            ],
        },
    }

    # Building datasets for line_chart
    for trait in traits:
        data = [h.predicted_scores.get(trait, {}).get("score", 0) for h in histories]
        historical_graphics_data["line_chart"]["datasets"].append(
            {"label": trait, "data": data}
        )

    total_tests_taken = histories.count()

    # Simple dominant trait logic: sum of scores
    trait_sums = {trait: 0 for trait in traits}
    for h in histories:
        for trait, data in h.predicted_scores.items():
            trait_sums[trait] += data.get("score", 0)
    primary_dominant_trait = max(trait_sums, key=trait_sums.get)

    # Highest variance trait
    trait_variances = {trait: 0 for trait in traits}
    for trait in traits:
        scores = [h.predicted_scores.get(trait, {}).get("score", 0) for h in histories]
        trait_variances[trait] = np.var(scores)
    highest_variance_trait = max(trait_variances, key=trait_variances.get)

    trait_levels = {
        trait: latest_history.predicted_scores.get(trait, {}).get("level", "medium")
        for trait in traits
    }
    conclusions = get_trait_conclusions(trait_levels)

    # Mapping to requested fields
    mapping = {
        "OPN": "openness_conclusions",
        "CSN": "conscientiousness_conclusions",
        "EXT": "extraversion_conclusions",
        "AGR": "agreeableness_conclusions",
        "EST": "neuroticism_conclusions",
    }

    conclusion_data = {}
    for trait, field in mapping.items():
        data = conclusions.get(trait, {"conclusion": "", "level": ""})
        conclusion_data[field] = {
            "overall_percentage": str(
                latest_history.predicted_scores.get(trait, {}).get("score", 0) / 10
            ),
            "level": data["level"],
            "conclusion": data["conclusion"],
        }

    # Fixed texts only seed an empty profile; AI texts (written once per new evaluation by
    # services.analysis) must survive this recalculation, which runs on every profile view.
    ai_summary = FALLBACK_SUMMARY
    ai_trends_analysis = FALLBACK_TRENDS
    ai_recommendation = FALLBACK_RECOMMENDATION

    profile, created = PersonalityProfile.objects.get_or_create(
        user=user,
        defaults={
            "first_test_date": first_history.created_at,
            "first_test_scores": first_history.predicted_scores,
            "total_tests_taken": total_tests_taken,
            "primary_dominant_trait": primary_dominant_trait,
            "highest_variance_trait": highest_variance_trait,
            "ai_summary": ai_summary,
            "ai_trends_analysis": ai_trends_analysis,
            "ai_recommendation": ai_recommendation,
            "latest_test_scores": latest_test_scores,
            "historical_graphics_data": historical_graphics_data,
            **conclusion_data,
        },
    )

    if not created:
        profile.total_tests_taken = total_tests_taken
        profile.primary_dominant_trait = primary_dominant_trait
        profile.highest_variance_trait = highest_variance_trait
        profile.ai_summary = profile.ai_summary or ai_summary
        profile.ai_trends_analysis = profile.ai_trends_analysis or ai_trends_analysis
        profile.ai_recommendation = profile.ai_recommendation or ai_recommendation
        profile.latest_test_scores = latest_test_scores
        profile.historical_graphics_data = historical_graphics_data
        for field, data in conclusion_data.items():
            setattr(profile, field, data)
        profile.save()


def get_personality_profile(user):
    """Refresh derived data synchronously, then retrieve the user's profile."""
    update_personality_profile(user)
    return PersonalityProfile.objects.filter(user=user).first()
