from django.urls import path

from assessments.api.views import (
    HistoryView,
    PersonalityProfileExportView,
    PersonalityProfileView,
    PredictionView,
    QuestionsView,
)

urlpatterns = [
    path("predict/", PredictionView.as_view()),
    path("history/", HistoryView.as_view(), name="history"),
    path("questions/", QuestionsView.as_view(), name="questions"),
    path(
        "profile/personality/",
        PersonalityProfileView.as_view(),
        name="personality_profile",
    ),
    path(
        "profile/personality/export/",
        PersonalityProfileExportView.as_view(),
        name="personality-export",
    ),
]
