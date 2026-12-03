import requests
from django.conf import settings

# (connect, read) seconds. The free HF Space can take minutes to wake up after sleeping.
TIMEOUT = (10, 180)


def predict(model_params):
    """Send the validated questionnaire to the configured external model."""
    url = settings.MODEL_SERVICE_URL.rstrip("/") + "/predict/"
    response = requests.post(url, json=model_params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()
