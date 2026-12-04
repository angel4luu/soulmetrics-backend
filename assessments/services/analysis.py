"""AI analysis of a new evaluation and of the user's profile: one Gemini call per evaluation.

Only anonymous numbers are sent (scores, levels, dates); never names or answers.
If the call fails, the existing texts stay and the app keeps working.
"""

import json

from django.utils import timezone

from assessments.integrations import llm_client
from assessments.models import PersonalityProfile, PredictionHistory

TRAITS = ["EXT", "AGR", "CSN", "EST", "OPN"]
MAX_EVALUATIONS = 12  # history sent to the model: the latest N are enough to describe trends

FALLBACK_SUMMARY = "Estás progresando mucho en la comprensión de tus rasgos de personalidad."
FALLBACK_TRENDS = "Tus tendencias parecen muy alentadoras; continúa monitoreando tu crecimiento personal."
FALLBACK_RECOMMENDATION = "Sigue adelante, tu dedicación al autoconocimiento es inspiradora."
SUPPORT_NOTE = (
    "Si en algún momento te sientes sobrepasado, la UNAYOE de la FISI ofrece orientación "
    "y apoyo psicológico gratuito."
)

SYSTEM_PROMPT = """Eres el asistente de SoulMetrics, una app de autoconocimiento para estudiantes
universitarios de la FISI (UNMSM). Recibes puntajes Big Five estimados por un modelo a partir de 15
ítems IPIP, en escala de 1 a 10, y escribes una retroalimentación breve en español, en segunda persona
(tú), cálida, concreta y útil para un estudiante.

Rasgos: EXT = Extraversión, AGR = Amabilidad, CSN = Responsabilidad,
EST = Estabilidad emocional (puntaje ALTO = más calma y manejo del estrés; BAJO = más sensibilidad al estrés),
OPN = Apertura a la experiencia.
Niveles: low (<3.5), medium (3.5-6), high (6-8.5), excellent (>=8.5).

Reglas:
- Orienta, no diagnostica: nunca uses términos clínicos (depresión, ansiedad, trastorno, patología)
  ni des consejos médicos. No etiquetes a la persona; habla de tendencias.
- Ningún rasgo es bueno o malo: resalta fortalezas y sugiere áreas de crecimiento con tacto.
- Usa solo los datos recibidos; no inventes hechos sobre la persona.
- Puedes mencionar algún puntaje, pero no los enumeres todos.
- Con una sola evaluación, en "trends" indica que es la primera y que repetir el test permitirá ver su evolución.
- Recomendaciones prácticas y realistas para la vida universitaria (estudio, trabajo en equipo, descanso).
- Escribe con ortografía española correcta: siempre con tildes y ñ (evaluación, compañeros, académico).
- Longitud: evaluation.summary <= 3 oraciones; cada rasgo 1 oración; profile.summary, trends y
  recommendation <= 3 oraciones cada uno. Sin markdown ni emojis."""

TEXT = {"type": "STRING"}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "evaluation": {
            "type": "OBJECT",
            "properties": {
                "summary": TEXT,
                "traits": {
                    "type": "OBJECT",
                    "properties": {t: TEXT for t in TRAITS},
                    "required": TRAITS,
                },
            },
            "required": ["summary", "traits"],
        },
        "profile": {
            "type": "OBJECT",
            "properties": {"summary": TEXT, "trends": TEXT, "recommendation": TEXT},
            "required": ["summary", "trends", "recommendation"],
        },
    },
    "required": ["evaluation", "profile"],
}


def _clean(value, limit):
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    return cut[: end + 1] if end > limit // 2 else cut.rstrip() + "…"


def _scores(h):
    return {t: round(float(h.predicted_scores.get(t, {}).get("score", 0)), 1) for t in TRAITS}


def build_prompt(histories):
    """Anonymous summary of the latest evaluations, oldest first, for the model."""
    recent = histories[-MAX_EVALUATIONS:]
    latest, first = histories[-1], histories[0]
    payload = {
        "total_evaluaciones": len(histories),
        "dias_desde_la_primera": (latest.created_at - first.created_at).days,
        "ultima_evaluacion": {
            "puntajes": _scores(latest),
            "niveles": {t: latest.predicted_scores.get(t, {}).get("level") for t in TRAITS},
        },
        "cambio_desde_la_primera": (
            {t: round(_scores(latest)[t] - _scores(first)[t], 1) for t in TRAITS}
            if len(histories) > 1 else None
        ),
        "historial": [
            {"fecha": timezone.localtime(h.created_at).strftime("%Y-%m-%d"), "puntajes": _scores(h)}
            for h in recent
        ],
    }
    return (
        "Analiza la última evaluación y el perfil de este estudiante. Datos (JSON):\n"
        + json.dumps(payload, ensure_ascii=False)
    )


def _parse(result):
    try:
        ev, pr = result["evaluation"], result["profile"]
        parsed = {
            "summary": _clean(ev["summary"], 600),
            "traits": {t: _clean(ev["traits"][t], 300) for t in TRAITS},
            "profile_summary": _clean(pr["summary"], 600),
            "trends": _clean(pr["trends"], 600),
            "recommendation": _clean(pr["recommendation"], 600),
        }
    except (KeyError, TypeError):
        return None
    if not parsed["summary"] or not all(parsed["traits"].values()) or not parsed["profile_summary"]:
        return None
    return parsed


def analyze_new_evaluation(user, history):
    """Ask Gemini once and store both analyses. Returns True if AI texts were saved."""
    if not llm_client.is_enabled():
        return False
    from assessments.services.profiles import update_personality_profile  # avoids a circular import

    update_personality_profile(user)  # make sure the profile exists before storing its AI texts
    histories = list(PredictionHistory.objects.filter(user=user).order_by("created_at", "id"))
    if not histories:
        return False
    parsed = _parse(llm_client.generate_json(SYSTEM_PROMPT, build_prompt(histories), SCHEMA) or {})
    if parsed is None:
        return False

    history.trait_descriptions = {
        "title": "Análisis de tu evaluación",
        "description": parsed["summary"],
        **parsed["traits"],
    }
    history.save(update_fields=["trait_descriptions"])
    PersonalityProfile.objects.filter(user=user).update(
        ai_summary=parsed["profile_summary"],
        ai_trends_analysis=parsed["trends"],
        ai_recommendation=parsed["recommendation"],
    )
    return True


def is_ai_text(profile):
    return bool(profile.ai_summary) and profile.ai_summary != FALLBACK_SUMMARY


def recommendation_with_support(profile):
    """The recommendation, plus the UNAYOE note whenever emotional stability is low (decided here, not by the AI)."""
    text = profile.ai_recommendation or FALLBACK_RECOMMENDATION
    level = (profile.latest_test_scores or {}).get("EST", {}).get("level")
    if level == "low" and SUPPORT_NOTE not in text:
        text = f"{text} {SUPPORT_NOTE}"
    return text
