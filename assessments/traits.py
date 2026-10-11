import json
import os
import random

from django.conf import settings


def find_intensity(prediction_score):
    # Assuming score is 1-10
    if prediction_score >= 8.5:
        return "excellent"
    elif prediction_score >= 6:
        return "high"
    elif prediction_score >= 3.5:
        return "medium"
    else:
        return "low"


def get_trait_description(trait_levels):
    """
    Look up description for each trait, aggregate into a single paragraph.
    trait_levels: dict mapping trait name (EXT, AGR, CSN, EST, OPN) to level (low, medium, high)
    """

    descriptions = []

    # Mapping for file names
    file_map = {
        "EXT": "extraversion_descriptions.json",
        "AGR": "agreeableness_descriptions.json",
        "CSN": "conscientiousness_descriptions.json",
        "EST": "neuroticism_descriptions.json",  # Note: mapping EST to neuroticism based on typical usage
        "OPN": "openness_descriptions.json",
    }

    for trait, level in trait_levels.items():
        file_name = file_map.get(trait)
        if not file_name:
            continue

        file_path = os.path.join(settings.BASE_DIR, "static", file_name)

        try:
            with open(file_path, "r") as f:
                data = json.load(f)
                trait_descs = data.get(level, [])
                if trait_descs:
                    descriptions.append(random.choice(trait_descs))
        except Exception:
            continue

    # Aggregate descriptions
    aggregated_description = (
        " ".join(descriptions) if descriptions else "No hay descripciones disponibles."
    )

    return {
        "title": "Descripcion de personalidad",
        "description": aggregated_description,
    }


def get_trait_conclusions(trait_levels):
    """
    Look up conclusion for each trait.
    trait_levels: dict mapping trait name (EXT, AGR, CSN, EST, OPN) to level (low, medium, high, excellent)
    """
    conclusions = {}

    # Mapping for file names
    file_map = {
        "EXT": "extraversion_conclusions.json",
        "AGR": "agreeableness_conclusions.json",
        "CSN": "conscientiousness_conclusions.json",
        "EST": "neuroticism_conclusions.json",
        "OPN": "openness_conclusions.json",
    }

    for trait, level in trait_levels.items():
        file_name = file_map.get(trait)
        if not file_name:
            continue

        file_path = os.path.join(settings.BASE_DIR, "static", file_name)

        try:
            with open(file_path, "r") as f:
                data = json.load(f)
                trait_concs = data.get(level, [])
                if trait_concs:
                    conclusions[trait] = {
                        "conclusion": random.choice(trait_concs),
                        "level": level,
                    }
        except Exception:
            continue

    return conclusions
