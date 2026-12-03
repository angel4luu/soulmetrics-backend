import json

import requests
from django.conf import settings

# (connect, read) seconds. The free HF Space can take minutes to wake up after sleeping.
TIMEOUT = (10, 180)


def _headers():
    # Optional: lets the ZeroGPU Space count usage against this account's quota.
    token = getattr(settings, "HF_TOKEN", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _parse_sse(body):
    """Return (event, data) of the last event in a Gradio server-sent-events reply."""
    event, data = None, None
    for line in body.splitlines():
        if line.startswith("event:"):
            event = line[len("event:"):].strip()
        elif line.startswith("data:"):
            data = line[len("data:"):].strip()
    return event, data


def predict(model_params):
    """Send the validated questionnaire to the model Space (Gradio API, endpoint /predict)."""
    base = settings.MODEL_SERVICE_URL.rstrip("/") + "/gradio_api/call/predict"
    response = requests.post(
        base, json={"data": [model_params]}, headers=_headers(), timeout=TIMEOUT
    )
    response.raise_for_status()
    event_id = response.json()["event_id"]

    result = requests.get(f"{base}/{event_id}", headers=_headers(), timeout=TIMEOUT)
    result.raise_for_status()
    event, data = _parse_sse(result.text)
    if event != "complete" or data is None:
        detail = data
        try:
            detail = json.loads(data).get("error") or data
        except (TypeError, ValueError, AttributeError):
            pass
        raise ValueError(f"Model service error: {detail}")
    return json.loads(data)[0]
