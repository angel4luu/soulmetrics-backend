import json
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from assessments.integrations import llm_client
from assessments.models import PersonalityProfile, PredictionHistory
from assessments.services import analysis
from assessments.services.reports import build_personality_report
from assessments.traits import find_intensity

TRAITS = ["EXT", "AGR", "CSN", "EST", "OPN"]
ANSWERS = {
    item: 3
    for item in ["EXT4", "EXT5", "EXT7", "AGR4", "AGR5", "AGR9", "CSN1", "CSN5",
                 "CSN6", "EST1", "EST6", "EST8", "OPN1", "OPN2", "OPN10"]
}
AI_RESULT = {
    "evaluation": {
        "summary": "Resumen de la evaluación.",
        "traits": {t: f"Texto de {t}." for t in TRAITS},
    },
    "profile": {
        "summary": "Resumen del perfil.",
        "trends": "Tendencia estable.",
        "recommendation": "Organiza tu semana.",
    },
}


def gemini_reply(result=AI_RESULT, status=200):
    reply = Mock(status_code=status)
    reply.json.return_value = {"candidates": [{"content": {"parts": [
        {"text": "pensando...", "thought": True},
        {"text": json.dumps(result)},
    ]}}]}
    if status >= 400:
        reply.text = "quota"
        reply.raise_for_status.side_effect = requests.HTTPError(response=reply)
    return reply


def routed_post(gemini):
    """requests.post is shared by the model client and the Gemini client: route by URL."""
    def post(url, **kwargs):
        if "generativelanguage" in url:
            return gemini(url, **kwargs)
        reply = Mock(status_code=200)
        reply.json.return_value = {"event_id": "evt1"}
        return reply
    return post


def model_scores(get, scores):
    get.return_value = Mock(status_code=200, text=f"event: complete\ndata: {json.dumps([scores])}\n\n")


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-test", GEMINI_TIMEOUT=7)
class AIAnalysisFlowTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alice_secret_name")
        self.client.force_authenticate(self.user)

    @patch("requests.get")
    @patch("requests.post")
    def test_one_call_fills_evaluation_and_profile_and_profile_views_keep_it(self, post, get):
        gemini = Mock(return_value=gemini_reply())
        post.side_effect = routed_post(gemini)
        model_scores(get, {"EXT": 4, "AGR": 7, "CSN": 6, "EST": 7, "OPN": 8})

        response = self.client.post("/api/predict/", ANSWERS, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(gemini.call_count, 1)

        url, kwargs = gemini.call_args.args[0], gemini.call_args.kwargs
        self.assertEqual(url, llm_client.ENDPOINT.format(model="gemini-test"))
        self.assertEqual(kwargs["headers"], {"x-goog-api-key": "test-key"})  # key not in the URL
        self.assertEqual(kwargs["timeout"], (5, 7))
        prompt = json.dumps(kwargs["json"])
        self.assertNotIn("alice_secret_name", prompt)  # only anonymous numbers are sent
        self.assertEqual(kwargs["json"]["generationConfig"]["responseMimeType"], "application/json")

        descriptions = response.json()["trait_descriptions"]
        self.assertEqual(descriptions["description"], "Resumen de la evaluación.")
        self.assertEqual({t: descriptions[t] for t in TRAITS}, AI_RESULT["evaluation"]["traits"])
        self.assertTrue(all(isinstance(v, str) for v in descriptions.values()))  # Flutter reads Map<String, String>

        for _ in range(2):  # profile views recalculate the profile; they must not call Gemini or reset the texts
            body = self.client.get(reverse("personality_profile")).json()
        self.assertEqual(gemini.call_count, 1)
        self.assertEqual(body["ai_conclusions"], {
            "summary": "Resumen del perfil.",
            "trends_analysis": "Tendencia estable.",
            "recommendation": "Organiza tu semana.",
        })
        self.assertTrue(self.client.get(reverse("personality-export")).content.startswith(b"%PDF-"))

    @patch("requests.get")
    @patch("requests.post")
    def test_gemini_failures_fall_back_without_failing_the_prediction(self, post, get):
        model_scores(get, {"EXT": 4, "AGR": 7, "CSN": 6, "EST": 7, "OPN": 8})
        failures = {
            "http error": Mock(return_value=gemini_reply(status=429)),
            "timeout": Mock(side_effect=requests.Timeout()),
            "missing fields": Mock(return_value=gemini_reply({"evaluation": {"summary": "x"}})),
            "not json": Mock(return_value=Mock(status_code=200, json=Mock(return_value={
                "candidates": [{"content": {"parts": [{"text": "no es json"}]}}]}))),
        }
        for name, gemini in failures.items():
            with self.subTest(name):
                post.side_effect = routed_post(gemini)
                response = self.client.post("/api/predict/", ANSWERS, format="json")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["trait_descriptions"]["title"], "Descripcion de personalidad")
                profile = PersonalityProfile.objects.get(user=self.user)
                self.assertEqual(profile.ai_summary, analysis.FALLBACK_SUMMARY)


@override_settings(GEMINI_API_KEY="")
class AIDisabledTests(TestCase):
    @patch("requests.post")
    def test_no_key_means_no_call(self, post):
        user = get_user_model().objects.create_user(username="u")
        history = PredictionHistory.objects.create(user=user, predicted_scores={})
        self.assertFalse(analysis.analyze_new_evaluation(user, history))
        post.assert_not_called()
        self.assertFalse(PersonalityProfile.objects.exists())


class AnalysisHelpersTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="u")

    def add(self, scores):
        return PredictionHistory.objects.create(user=self.user, predicted_scores={
            t: {"score": s, "level": find_intensity(s)} for t, s in scores.items()})

    def test_prompt_has_change_since_first_and_caps_history(self):
        first = self.add({t: 4 for t in TRAITS})
        for _ in range(analysis.MAX_EVALUATIONS + 3):
            self.add({t: 6 for t in TRAITS})
        histories = list(PredictionHistory.objects.filter(user=self.user).order_by("created_at", "id"))
        data = json.loads(analysis.build_prompt(histories).split("\n", 1)[1])
        self.assertEqual(data["total_evaluaciones"], analysis.MAX_EVALUATIONS + 4)
        self.assertEqual(len(data["historial"]), analysis.MAX_EVALUATIONS)
        self.assertEqual(data["cambio_desde_la_primera"], {t: 2.0 for t in TRAITS})
        self.assertIsNotNone(first)

    def test_single_evaluation_has_no_change_block(self):
        history = self.add({t: 5 for t in TRAITS})
        data = json.loads(analysis.build_prompt([history]).split("\n", 1)[1])
        self.assertIsNone(data["cambio_desde_la_primera"])

    def test_long_texts_are_trimmed(self):
        long = "Una oración. " * 200
        self.assertLessEqual(len(analysis._clean(long, 300)), 301)

    def test_support_note_is_added_only_for_low_emotional_stability(self):
        profile = PersonalityProfile(user=self.user, ai_recommendation="Descansa bien.",
                                     latest_test_scores={"EST": {"score": 2.5, "level": "low"}})
        self.assertIn("UNAYOE", analysis.recommendation_with_support(profile))
        profile.latest_test_scores = {"EST": {"score": 7, "level": "high"}}
        self.assertEqual(analysis.recommendation_with_support(profile), "Descansa bien.")

    def test_pdf_marks_ai_text(self):
        self.add({t: 5 for t in TRAITS})
        profile = PersonalityProfile.objects.create(user=self.user, ai_summary="Texto IA.",
                                                    first_test_date=PredictionHistory.objects.get().created_at)
        self.assertTrue(analysis.is_ai_text(profile))
        self.assertTrue(build_personality_report(profile).startswith(b"%PDF-"))
