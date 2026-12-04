"""Minimal Gemini client (REST generateContent with JSON output). No SDK needed.

Returns the parsed JSON object, or None when the key is missing or anything fails:
callers always have a non-AI fallback, so this never raises.
"""

import json
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def is_enabled():
    return bool(getattr(settings, "GEMINI_API_KEY", ""))


def generate_json(system_prompt, user_prompt, schema):
    if not is_enabled():
        return None
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.5,
            "maxOutputTokens": 2048,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
    }
    try:
        response = requests.post(
            ENDPOINT.format(model=settings.GEMINI_MODEL),
            json=body,
            headers={"x-goog-api-key": settings.GEMINI_API_KEY},
            timeout=(5, settings.GEMINI_TIMEOUT),
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return json.loads(text)
    except requests.HTTPError as exc:
        # Never log the request (it carries the key in a header); status + body is enough.
        log.warning("Gemini HTTP %s: %s", exc.response.status_code, exc.response.text[:300])
    except Exception as exc:  # timeout, connection, malformed or blocked output
        log.warning("Gemini call failed: %s", exc.__class__.__name__)
    return None
