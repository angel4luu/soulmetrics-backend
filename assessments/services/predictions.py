import logging

import numpy as np

from assessments.integrations import model_client
from assessments.models import PredictionHistory
from assessments.services.analysis import analyze_new_evaluation
from assessments.traits import find_intensity, get_trait_description

log = logging.getLogger(__name__)


class PredictionService:
    def get_prediction(self, user, model_params):
        prediction = model_client.predict(model_params)
        traits = ["EXT", "AGR", "CSN", "EST", "OPN"]
        scores = {
            trait: round(float(np.clip(prediction.get(trait, 0.0), 1.0, 10.0)), 2)
            for trait in traits
        }
        trait_data = {
            trait: {"score": score, "level": find_intensity(score)}
            for trait, score in scores.items()
        }
        descriptions = get_trait_description(
            {trait: data["level"] for trait, data in trait_data.items()}
        )
        graphics = {"labels": list(scores), "data": list(scores.values())}
        history = PredictionHistory.objects.create(
            user=user,
            answers_data=model_params,
            predicted_scores=trait_data,
            trait_descriptions=descriptions,
            graphics_data=graphics,
        )
        # The scores are saved first; the AI analysis is best-effort and never fails the request.
        try:
            analyze_new_evaluation(user, history)
        except Exception:
            log.exception("AI analysis skipped")
        return history


def get_prediction_history(user):
    return PredictionHistory.objects.filter(user=user).order_by("-created_at")
