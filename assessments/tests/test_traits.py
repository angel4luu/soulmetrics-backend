import json
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from assessments.traits import get_trait_conclusions, get_trait_description


class TraitLookupTests(SimpleTestCase):
    @patch("assessments.traits.random.choice", side_effect=lambda choices: choices[0])
    def test_descriptions_keep_requested_trait_order_and_random_selection(self, choice):
        levels = {"OPN": "high", "EXT": "low"}
        root = settings.BASE_DIR / "static"
        expected = []
        for filename, level in [
            ("openness_descriptions.json", "high"),
            ("extraversion_descriptions.json", "low"),
        ]:
            with (root / filename).open() as stream:
                expected.append(json.load(stream)[level][0])
        self.assertEqual(
            get_trait_description(levels),
            {"title": "Descripcion de personalidad", "description": " ".join(expected)},
        )
        self.assertEqual(choice.call_count, 2)

    @patch("assessments.traits.random.choice", side_effect=lambda choices: choices[-1])
    def test_est_preserves_neuroticism_conclusion_mapping(self, choice):
        with (
            settings.BASE_DIR / "static" / "neuroticism_conclusions.json"
        ).open() as stream:
            expected = json.load(stream)["high"][-1]
        self.assertEqual(
            get_trait_conclusions({"EST": "high"}),
            {"EST": {"conclusion": expected, "level": "high"}},
        )
        choice.assert_called_once()

    @override_settings(BASE_DIR="/tmp/soulmetrics-nonexistent-traits")
    def test_missing_lookup_files_preserve_fallbacks(self):
        self.assertEqual(
            get_trait_description({"EXT": "low", "unknown": "high"}),
            {
                "title": "Descripcion de personalidad",
                "description": "No hay descripciones disponibles.",
            },
        )
        self.assertEqual(get_trait_conclusions({"EXT": "low", "unknown": "high"}), {})
