import requests
from django.conf import settings


def predict(model_params):
    """Send the validated questionnaire to the configured external model."""
    url = settings.MODEL_SERVICE_URL.rstrip("/") + "/predict/"
    response = requests.post(url, json=model_params)
    response.raise_for_status()
    return response.json()
