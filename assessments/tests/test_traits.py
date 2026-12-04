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

    @patch("assessments.traits.random.choice", side_effect=lambda choices: choices[0])
    def test_est_is_stability_so_its_neuroticism_texts_are_inverted(self, choice):
        root = settings.BASE_DIR / "static"
        with (root / "neuroticism_conclusions.json").open() as stream:
            conclusions = json.load(stream)
        with (root / "neuroticism_descriptions.json").open() as stream:
            descriptions = json.load(stream)
        for stability, neuroticism in [
            ("excellent", "low"), ("high", "low"), ("medium", "medium"), ("low", "high"),
        ]:
            with self.subTest(stability):
                # The returned level stays the stability level shown to the user.
                self.assertEqual(
                    get_trait_conclusions({"EST": stability}),
                    {"EST": {"conclusion": conclusions[neuroticism][0], "level": stability}},
                )
                self.assertEqual(
                    get_trait_description({"EST": stability})["description"],
                    descriptions[neuroticism][0],
                )

    @patch("assessments.traits.random.choice", side_effect=lambda choices: choices[0])
    def test_other_traits_use_their_level_directly(self, choice):
        with (settings.BASE_DIR / "static" / "openness_conclusions.json").open() as stream:
            expected = json.load(stream)["high"][0]
        self.assertEqual(
            get_trait_conclusions({"OPN": "high"}),
            {"OPN": {"conclusion": expected, "level": "high"}},
        )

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
