import json
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework.pagination import PageNumberPagination
from rest_framework.test import APITestCase

from assessments.integrations import model_client
from assessments.models import PersonalityProfile, PredictionHistory
from assessments.traits import find_intensity

POST = "assessments.integrations.model_client.requests.post"
GET = "assessments.integrations.model_client.requests.get"


def gradio_reply(post, get, scores=None, event="complete", data=None):
    """Mock the Space's two-step Gradio API: POST -> event_id, GET -> server-sent events."""
    post.return_value = Mock(status_code=200)
    post.return_value.json.return_value = {"event_id": "evt1"}
    body = data if data is not None else json.dumps([scores])
    get.return_value = Mock(status_code=200, text=f"event: {event}\ndata: {body}\n\n")


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    GEMINI_API_KEY="",  # these tests cover the non-AI behaviour, even if a key is set locally
)
class AssessmentsAPITests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="alice", password="secret"
        )
        self.other = get_user_model().objects.create_user(username="bob")
        self.client.force_authenticate(self.user)
        self.answers = {
            item: 3
            for item in [
                "EXT4", "EXT5", "EXT7", "AGR4", "AGR5", "AGR9", "CSN1", "CSN5",
                "CSN6", "EST1", "EST6", "EST8", "OPN1", "OPN2", "OPN10",
            ]
        }

    def history(self, scores=None, user=None):
        scores = scores or {"EXT": 2, "AGR": 4, "CSN": 6, "EST": 8.5, "OPN": 10}
        return PredictionHistory.objects.create(
            user=user or self.user,
            answers_data=self.answers,
            predicted_scores={
                trait: {"score": score, "level": find_intensity(score)}
                for trait, score in scores.items()
            },
            trait_descriptions={"title": "Description", "description": "Example"},
            graphics_data={"labels": list(scores), "data": list(scores.values())},
        )

    def test_questions_are_public_and_match_json_order(self):
        self.client.force_authenticate(None)
        with (settings.BASE_DIR / "static" / "test_questions.json").open() as stream:
            expected = json.load(stream)
        response = self.client.get(reverse("questions"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)

    @override_settings(MODEL_SERVICE_URL="https://model.example/base/", HF_TOKEN="")
    @patch(GET)
    @patch(POST)
    def test_prediction_payload_scores_and_persistence(self, post, get):
        gradio_reply(
            post, get, {"EXT": -1, "AGR": 3.5, "CSN": 6, "EST": 8.5, "OPN": 12}
        )
        response = self.client.post("/api/predict/", self.answers, format="json")
        self.assertEqual(response.status_code, 200)
        post.assert_called_once_with(
            "https://model.example/base/gradio_api/call/predict",
            json={"data": [self.answers]},
            headers={},
            timeout=model_client.TIMEOUT,
        )
        get.assert_called_once_with(
            "https://model.example/base/gradio_api/call/predict/evt1",
            headers={},
            timeout=model_client.TIMEOUT,
        )
        history = PredictionHistory.objects.get()
        self.assertEqual(history.user, self.user)
        self.assertEqual(history.answers_data, self.answers)
        scores = {
            trait: {"score": score, "level": level}
            for trait, score, level in [
                ("EXT", 1.0, "low"),
                ("AGR", 3.5, "medium"),
                ("CSN", 6.0, "high"),
                ("EST", 8.5, "excellent"),
                ("OPN", 10.0, "excellent"),
            ]
        }
        self.assertEqual(history.predicted_scores, scores)
        self.assertEqual(
            response.json(),
            {
                "status": "success",
                "personality_prediction": scores,
                "trait_descriptions": history.trait_descriptions,
                "graphics_data": {"labels": list(scores), "data": [1, 3.5, 6, 8.5, 10]},
                "message": "Predicción realizada correctamente",
            },
        )
        self.assertFalse(PersonalityProfile.objects.exists())

    @patch("assessments.integrations.model_client.requests.post")
    def test_invalid_prediction_does_not_call_model(self, post):
        response = self.client.post("/api/predict/", {"EXT4": "invalid"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("EXT4", response.json())
        post.assert_not_called()
        self.assertFalse(PredictionHistory.objects.exists())

    @patch("assessments.integrations.model_client.requests.post")
    def test_out_of_range_answer_does_not_call_model(self, post):
        response = self.client.post(
            "/api/predict/", {**self.answers, "OPN10": 6}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("OPN10", response.json())
        post.assert_not_called()

    @override_settings(HF_TOKEN="hf_test")
    @patch(GET)
    @patch(POST)
    def test_hf_token_is_sent_when_configured(self, post, get):
        gradio_reply(post, get, {"EXT": 5, "AGR": 5, "CSN": 5, "EST": 5, "OPN": 5})
        self.client.post("/api/predict/", self.answers, format="json")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer hf_test"})
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer hf_test"})

    @patch(GET)
    @patch(POST)
    def test_model_error_event_does_not_save_history(self, post, get):
        gradio_reply(post, get, event="error", data=json.dumps({"error": "EXT4 must be 1-5"}))
        response = self.client.post("/api/predict/", self.answers, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Model service error: EXT4 must be 1-5"})
        self.assertFalse(PredictionHistory.objects.exists())

    @patch("assessments.integrations.model_client.requests.post")
    def test_model_failures_do_not_save_history(self, post):
        for error in [
            requests.RequestException("offline"),
            requests.HTTPError("bad status"),
            ValueError("invalid JSON"),
        ]:
            with self.subTest(error=str(error)):
                post.reset_mock(side_effect=True)
                post.return_value = Mock(status_code=500, text="error")
                if isinstance(error, requests.HTTPError):
                    post.return_value.raise_for_status.side_effect = error
                elif isinstance(error, ValueError):
                    post.return_value.json.side_effect = error
                else:
                    post.side_effect = error
                response = self.client.post(
                    "/api/predict/", self.answers, format="json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"error": str(error)})
                self.assertFalse(PredictionHistory.objects.exists())

    def test_history_order_ownership_and_shape(self):
        first, second = self.history(), self.history()
        self.history(user=self.other)
        PredictionHistory.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        response = self.client.get(reverse("history"))
        self.assertEqual([row["id"] for row in response.json()], [second.pk, first.pk])
        self.assertEqual(
            set(response.json()[0]),
            {
                "id",
                "answers_data",
                "predicted_scores",
                "trait_descriptions",
                "graphics_data",
                "created_at",
            },
        )
        self.assertTrue(response.json()[0]["created_at"].endswith("Z"))

    def test_empty_personality_and_missing_pdf(self):
        self.assertEqual(
            self.client.get(reverse("personality_profile")).json(),
            {
                "has_personality_profile": False,
                "report_metadata": {},
                "ai_conclusions": {},
                "traits_conclusions": {},
                "historical_baselines": {},
                "graphics_data": {},
            },
        )
        response = self.client.get(reverse("personality-export"))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "Profile not found"})

    def test_single_history_creates_profile_synchronously(self):
        history = self.history()
        response = self.client.get(reverse("personality_profile"))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["has_personality_profile"])
        self.assertEqual(
            set(body),
            {
                "id",
                "user_id",
                "has_personality_profile",
                "last_updated",
                "report_metadata",
                "ai_conclusions",
                "traits_conclusions",
                "historical_baselines",
                "graphics_data",
            },
        )
        self.assertEqual(body["report_metadata"]["total_tests_taken"], 1)
        self.assertEqual(body["report_metadata"]["primary_dominant_trait"], "OPN")
        self.assertEqual(body["report_metadata"]["highest_variance_trait"], "EXT")
        self.assertEqual(
            body["historical_baselines"],
            {
                "first_test_scores": history.predicted_scores,
                "latest_test_scores": history.predicted_scores,
            },
        )
        self.assertEqual(
            body["traits_conclusions"]["Neuroticism"]["overall_percentage"], "0.85"
        )
        self.assertEqual(
            body["ai_conclusions"],
            {
                "summary": "Estás progresando mucho en la comprensión de tus rasgos de personalidad.",
                "trends_analysis": "Tus tendencias parecen muy alentadoras; continúa monitoreando tu crecimiento personal.",
                "recommendation": "Sigue adelante, tu dedicación al autoconocimiento es inspiradora.",
            },
        )
        self.assertTrue(body["last_updated"].endswith("Z"))
        self.assertTrue(body["report_metadata"]["first_test_date"].endswith("Z"))

    def test_multiple_histories_update_profile_and_charts(self):
        first = self.history()
        first_date = timezone.now() - timedelta(days=10)
        PredictionHistory.objects.filter(pk=first.pk).update(created_at=first_date)
        self.client.get(reverse("personality_profile"))
        profile_id = PersonalityProfile.objects.get(user=self.user).pk
        latest = self.history({"EXT": 10, "AGR": 4, "CSN": 6, "EST": 8.5, "OPN": 10})
        self.history(user=self.other)
        body = self.client.get(reverse("personality_profile")).json()
        self.assertEqual(body["id"], profile_id)
        self.assertEqual(body["report_metadata"]["total_tests_taken"], 2)
        self.assertEqual(body["report_metadata"]["days_active"], 10)
        self.assertEqual(body["report_metadata"]["highest_variance_trait"], "EXT")
        self.assertEqual(
            body["historical_baselines"],
            {
                "first_test_scores": first.predicted_scores,
                "latest_test_scores": latest.predicted_scores,
            },
        )
        graphics = body["graphics_data"]
        self.assertEqual(
            graphics["line_chart"]["datasets"][0], {"label": "EXT", "data": [2, 10]}
        )
        self.assertEqual(
            graphics["line_chart"]["x_axis_labels"],
            [first_date.strftime("%b %Y"), latest.created_at.strftime("%b %Y")],
        )
        self.assertEqual(
            graphics["comparison_radar_chart"]["labels"],
            ["EXT", "AGR", "CSN", "EST", "OPN"],
        )
        self.assertEqual(PersonalityProfile.objects.filter(user=self.user).count(), 1)
        self.assertFalse(PersonalityProfile.objects.filter(user=self.other).exists())

    def test_pdf_download_and_ownership(self):
        self.history()
        self.client.get(reverse("personality_profile"))
        response = self.client.get(reverse("personality-export"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="personality_report.pdf"',
        )
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", response.content)
        self.client.force_authenticate(self.other)
        self.assertEqual(
            self.client.get(reverse("personality-export")).status_code, 404
        )

    def test_existing_names_and_paths(self):
        for name, url in {
            "profile": "/api/auth/profile/",
            "history": "/api/history/",
            "questions": "/api/questions/",
            "personality_profile": "/api/profile/personality/",
            "personality-export": "/api/profile/personality/export/",
        }.items():
            with self.subTest(name=name):
                self.assertEqual(reverse(name), url)
                self.assertEqual(resolve(url).url_name, name)

    def test_trait_intensity_boundaries(self):
        for score, level in [
            (1, "low"),
            (3.49, "low"),
            (3.5, "medium"),
            (5.99, "medium"),
            (6, "high"),
            (8.49, "high"),
            (8.5, "excellent"),
            (10, "excellent"),
        ]:
            with self.subTest(score=score):
                self.assertEqual(find_intensity(score), level)

    def test_history_preserves_optional_pagination(self):
        class TwoPerPage(PageNumberPagination):
            page_size = 2

        from assessments.api.views import HistoryView

        records = [self.history() for _ in range(3)]
        with patch.object(HistoryView, "pagination_class", TwoPerPage):
            response = self.client.get("/api/history/")
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual(body["count"], 3)
            self.assertEqual(
                [row["id"] for row in body["results"]], [records[2].pk, records[1].pk]
            )
            self.assertIsNotNone(body["next"])
            response = self.client.get("/api/history/?page=2")
            self.assertEqual(
                [row["id"] for row in response.json()["results"]], [records[0].pk]
            )

    @patch(GET)
    @patch(POST)
    def test_absent_model_traits_keep_existing_clamping_fallback(self, post, get):
        gradio_reply(post, get, {"EXT": 4.126})
        response = self.client.post("/api/predict/", self.answers, format="json")
        self.assertEqual(response.status_code, 200)
        scores = response.json()["personality_prediction"]
        self.assertEqual(scores["EXT"], {"score": 4.13, "level": "medium"})
        for trait in ["AGR", "CSN", "EST", "OPN"]:
            self.assertEqual(scores[trait], {"score": 1.0, "level": "low"})
