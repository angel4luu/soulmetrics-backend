"""Personality profile report (PDF) built with ReportLab."""

from io import BytesIO
from zoneinfo import ZoneInfo

from django.utils import timezone
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.charts.spider import SpiderChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from assessments.models import PredictionHistory
from assessments.services.analysis import is_ai_text, recommendation_with_support

TRAITS = ["EXT", "AGR", "CSN", "EST", "OPN"]
TRAIT_NAMES = {
    "EXT": "Extraversión",
    "AGR": "Amabilidad",
    "CSN": "Responsabilidad",
    "EST": "Estabilidad emocional",
    "OPN": "Apertura a la experiencia",
}
TRAIT_HINTS = {
    "EXT": "Energía social, sociabilidad y búsqueda de estimulación.",
    "AGR": "Cooperación, empatía y confianza en los demás.",
    "CSN": "Organización, constancia y orientación a metas.",
    "EST": "Serenidad y manejo del estrés y de las emociones.",
    "OPN": "Curiosidad, imaginación y apertura a ideas nuevas.",
}
CONCLUSION_FIELDS = {
    "EXT": "extraversion_conclusions",
    "AGR": "agreeableness_conclusions",
    "CSN": "conscientiousness_conclusions",
    "EST": "neuroticism_conclusions",
    "OPN": "openness_conclusions",
}
SHORT_NAMES = {
    "EXT": "Extraversión",
    "AGR": "Amabilidad",
    "CSN": "Responsabilidad",
    "EST": "Estabilidad",
    "OPN": "Apertura",
}
LIMA = ZoneInfo("America/Lima")
LEVEL_NAMES = {"low": "Bajo", "medium": "Medio", "high": "Alto", "excellent": "Muy alto"}

NAVY = colors.HexColor("#1F2A6B")
INK = colors.HexColor("#1E1E1E")
MUTED = colors.HexColor("#6B6B6B")
LINE = colors.HexColor("#E3E5EE")
PANEL = colors.HexColor("#F4F5FA")
FIRST = colors.HexColor("#B5838D")
TRAIT_COLORS = {
    "EXT": colors.HexColor("#2E4A7D"),
    "AGR": colors.HexColor("#B5838D"),
    "CSN": colors.HexColor("#4F8A8B"),
    "EST": colors.HexColor("#7A6FB0"),
    "OPN": colors.HexColor("#D19A3A"),
}
LEVEL_COLORS = {
    "low": colors.HexColor("#9AA0B4"),
    "medium": colors.HexColor("#6C8EBF"),
    "high": colors.HexColor("#2E4A7D"),
    "excellent": colors.HexColor("#1F2A6B"),
}

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
DISCLAIMER = (
    "Este informe orienta el autoconocimiento y no constituye un diagnóstico clínico.",
    "Ante cualquier inquietud, acude a UNAYOE o a un profesional de salud mental.",
)


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold",
                                fontSize=20, leading=24, textColor=NAVY, alignment=0, spaceAfter=2),
        "subtitle": ParagraphStyle("st", parent=base["Normal"], fontSize=10, textColor=MUTED, leading=14),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=13,
                             textColor=NAVY, spaceBefore=10, spaceAfter=6),
        "body": ParagraphStyle("b", parent=base["BodyText"], fontSize=9.5, leading=13.5, textColor=INK),
        "small": ParagraphStyle("s", parent=base["BodyText"], fontSize=8, leading=11, textColor=MUTED),
        "kpi_value": ParagraphStyle("kv", parent=base["Normal"], fontName="Helvetica-Bold",
                                    fontSize=15, leading=18, textColor=NAVY, alignment=TA_CENTER),
        "kpi_label": ParagraphStyle("kl", parent=base["Normal"], fontSize=8, leading=10,
                                    textColor=MUTED, alignment=TA_CENTER),
        "card_title": ParagraphStyle("ct", parent=base["Normal"], fontName="Helvetica-Bold",
                                     fontSize=10.5, leading=13, textColor=INK),
    }


def _score(scores, trait):
    try:
        return float((scores or {}).get(trait, {}).get("score", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _level(scores, trait):
    level = (scores or {}).get(trait, {}).get("level", "") if isinstance(scores, dict) else ""
    return level if level in LEVEL_NAMES else "medium"


def _fmt(value):
    return f"{value:.1f}".replace(".", ",")


def _on_page(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(NAVY)
    canvas.rect(0, PAGE_H - 14 * mm, PAGE_W, 14 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(MARGIN, PAGE_H - 9 * mm, "SoulMetrics")
    canvas.setFont("Helvetica", 8.5)
    canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 9 * mm, "Informe de perfil de personalidad · Big Five")
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7)
    canvas.drawString(MARGIN, 9.5 * mm, DISCLAIMER[0])
    canvas.drawString(MARGIN, 6.5 * mm, DISCLAIMER[1])
    canvas.drawRightString(PAGE_W - MARGIN, 8 * mm, f"Página {doc.page}")
    canvas.restoreState()


def _kpis(profile, histories, st):
    days = (timezone.now() - profile.first_test_date).days if profile.first_test_date else 0
    cells = [
        (str(profile.total_tests_taken or len(histories)), "evaluaciones"),
        (str(max(days, 0)), "días de seguimiento"),
        (SHORT_NAMES.get(profile.primary_dominant_trait, "—"), "rasgo dominante"),
        (SHORT_NAMES.get(profile.highest_variance_trait, "—") if len(histories) > 1 else "—",
         "rasgo con más cambio"),
    ]
    row = [[Paragraph(v, st["kpi_value"]), Spacer(1, 2), Paragraph(lbl, st["kpi_label"])] for v, lbl in cells]
    table = Table([row], colWidths=[CONTENT_W / 4] * 4)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PANEL),
        ("LINEAFTER", (0, 0), (-2, -1), 0.6, colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return table


def _radar(latest, first, compare):
    size = 78 * mm
    d = Drawing(size, size)
    chart = SpiderChart()
    chart.x, chart.y, chart.width, chart.height = 14 * mm, 12 * mm, size - 28 * mm, size - 28 * mm
    series = [[_score(latest, t) for t in TRAITS]]
    palette = [NAVY]
    if compare:
        series.insert(0, [_score(first, t) for t in TRAITS])
        palette.insert(0, FIRST)
    # SpiderChart scales to the largest value; an invisible strand of 10s pins the scale to 0-10
    # so shapes are comparable between reports.
    chart.data = series + [[10] * len(TRAITS)]
    chart.labels = [SHORT_NAMES[t] for t in TRAITS]
    chart.spokeLabels.fontName = "Helvetica"
    chart.spokeLabels.fontSize = 7.5
    chart.spokeLabels.fillColor = INK
    chart.spokes.strokeColor = LINE
    for i, c in enumerate(palette):
        chart.strands[i].strokeColor = c
        chart.strands[i].strokeWidth = 2.2 if i == len(palette) - 1 else 1.6
        chart.strands[i].fillColor = colors.Color(c.red, c.green, c.blue, alpha=0.18)
    chart.strands[len(series)].strokeColor = None
    chart.strands[len(series)].fillColor = None
    chart.strandLabels.visible = False
    d.add(chart)
    if compare:
        legend = Legend()
        legend.x, legend.y = 6 * mm, 4 * mm
        legend.alignment = "right"
        legend.columnMaximum = 1
        legend.fontName, legend.fontSize = "Helvetica", 7.5
        legend.deltax = 34 * mm
        legend.colorNamePairs = [(FIRST, "Primera evaluación"), (NAVY, "Última evaluación")]
        d.add(legend)
    return d


def _bars(latest):
    row_h = 13 * mm
    width = CONTENT_W - 82 * mm
    d = Drawing(width, row_h * len(TRAITS))
    label_w, value_w = 30 * mm, 24 * mm
    track_w = width - label_w - value_w
    for i, t in enumerate(TRAITS):
        y = d.height - (i + 1) * row_h + 4 * mm
        score, level = _score(latest, t), _level(latest, t)
        d.add(String(0, y + 1.6 * mm, SHORT_NAMES[t], fontName="Helvetica-Bold", fontSize=8.5, fillColor=INK))
        d.add(Rect(label_w, y, track_w, 5 * mm, rx=2.5 * mm, ry=2.5 * mm, fillColor=PANEL, strokeColor=None))
        filled = max(min((score - 1) / 9, 1), 0) * track_w
        if filled > 0:
            d.add(Rect(label_w, y, max(filled, 5 * mm), 5 * mm, rx=2.5 * mm, ry=2.5 * mm,
                       fillColor=TRAIT_COLORS[t], strokeColor=None))
        d.add(String(label_w + track_w + 2.5 * mm, y + 1.4 * mm, _fmt(score), fontName="Helvetica-Bold",
                     fontSize=9.5, fillColor=INK))
        d.add(String(label_w + track_w + 10.5 * mm, y + 1.5 * mm, LEVEL_NAMES[level], fontName="Helvetica",
                     fontSize=7.5, fillColor=LEVEL_COLORS[level]))
    return d


def _trait_cards(profile, latest, first, compare, st):
    rows = []
    for t in TRAITS:
        conclusion = getattr(profile, CONCLUSION_FIELDS[t], {}) or {}
        text = conclusion.get("conclusion") or "Sin conclusión disponible."
        score, level = _score(latest, t), _level(latest, t)
        delta = ""
        if compare:
            diff = score - _score(first, t)
            sign = "+" if diff > 0 else ""
            delta = f"  ·  {sign}{_fmt(diff)} desde la primera evaluación"
        head = Paragraph(
            f'{TRAIT_NAMES[t]} <font color="#6B6B6B" size="8.5">— {_fmt(score)} / 10 · '
            f'{LEVEL_NAMES[level]}{delta}</font>', st["card_title"])
        rows.append([
            "",
            [head, Spacer(1, 2), Paragraph(TRAIT_HINTS[t], st["small"]), Spacer(1, 3),
             Paragraph(text, st["body"])],
        ])
    table = Table(rows, colWidths=[2.2 * mm, CONTENT_W - 2.2 * mm])
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (1, 0), (1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINE),
    ]
    for i, t in enumerate(TRAITS):
        style.append(("BACKGROUND", (0, i), (0, i), TRAIT_COLORS[t]))
    table.setStyle(TableStyle(style))
    return table


def _evolution(histories):
    width, height = CONTENT_W, 62 * mm
    d = Drawing(width, height)
    plot = LinePlot()
    plot.x, plot.y = 12 * mm, 16 * mm
    plot.width, plot.height = width - 18 * mm, height - 22 * mm
    n = len(histories)
    plot.data = [[(i, _score(h.predicted_scores, t)) for i, h in enumerate(histories)] for t in TRAITS]
    for i, t in enumerate(TRAITS):
        plot.lines[i].strokeColor = TRAIT_COLORS[t]
        plot.lines[i].strokeWidth = 1.8
        plot.lines[i].symbol = makeMarker("FilledCircle", size=3.5, fillColor=TRAIT_COLORS[t])
    plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = -0.3, n - 0.7
    plot.xValueAxis.valueSteps = list(range(n))
    labels = [timezone.localtime(h.created_at, LIMA).strftime("%d/%m") for h in histories]
    plot.xValueAxis.labelTextFormat = lambda v: labels[int(round(v))] if 0 <= round(v) < n else ""
    plot.xValueAxis.labels.fontName = "Helvetica"
    plot.xValueAxis.labels.fontSize = 7
    plot.xValueAxis.strokeColor = LINE
    plot.yValueAxis.valueMin, plot.yValueAxis.valueMax, plot.yValueAxis.valueStep = 0, 10, 2
    plot.yValueAxis.labels.fontName = "Helvetica"
    plot.yValueAxis.labels.fontSize = 7
    plot.yValueAxis.strokeColor = LINE
    plot.yValueAxis.visibleGrid = True
    plot.yValueAxis.gridStrokeColor = LINE
    d.add(plot)
    legend = Legend()
    legend.x, legend.y = 12 * mm, 4 * mm
    legend.alignment = "right"
    legend.columnMaximum = 1
    legend.deltax = 33 * mm
    legend.fontName, legend.fontSize = "Helvetica", 7.5
    legend.colorNamePairs = [(TRAIT_COLORS[t], SHORT_NAMES[t]) for t in TRAITS]
    d.add(legend)
    return d


def _history_table(histories, st):
    recent = list(reversed(histories))[:10]
    header = ["Fecha"] + ["EXT", "AGR", "CSN", "EST", "OPN"]
    data = [header] + [
        [timezone.localtime(h.created_at, LIMA).strftime("%d/%m/%Y %H:%M")]
        + [_fmt(_score(h.predicted_scores, t)) for t in TRAITS]
        for h in recent
    ]
    table = Table(data, colWidths=[46 * mm] + [(CONTENT_W - 46 * mm) / 5] * 5, repeatRows=1)
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PANEL]),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    note = ""
    if len(histories) > len(recent):
        note = f"Se muestran las {len(recent)} evaluaciones más recientes de {len(histories)}."
    return table, note


def build_personality_report(profile):
    """Render the user's personality profile as PDF bytes."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=22 * mm, bottomMargin=20 * mm,
        title="Informe de perfil de personalidad", author="SoulMetrics",
    )
    st = _styles()
    user = profile.user
    histories = list(PredictionHistory.objects.filter(user=user).order_by("created_at", "id"))
    latest = profile.latest_test_scores or (histories[-1].predicted_scores if histories else {})
    first = profile.first_test_scores or (histories[0].predicted_scores if histories else {})
    compare = len(histories) > 1

    full_name = user.get_full_name() or user.username
    details = [f"Usuario: {user.username}"]
    if getattr(user, "age", None):
        details.append(f"Edad: {user.age}")
    if getattr(user, "occupation", None):
        details.append(f"Ocupación: {user.occupation}")
    details.append(f"Generado: {timezone.localtime(timezone=LIMA).strftime('%d/%m/%Y %H:%M')}")

    story = [
        Paragraph("Informe de perfil de personalidad", st["title"]),
        Paragraph(f"<b>{full_name}</b>  ·  " + "  ·  ".join(details), st["subtitle"]),
        Spacer(1, 10),
        _kpis(profile, histories, st),
        Spacer(1, 6),
        Paragraph("Resumen" + (' <font size="8" color="#6B6B6B">· generado con IA</font>'
                               if is_ai_text(profile) else ""), st["h2"]),
        Paragraph(profile.ai_summary or "Aún no hay un resumen disponible.", st["body"]),
    ]
    if profile.ai_trends_analysis:
        story += [Spacer(1, 3), Paragraph(profile.ai_trends_analysis, st["body"])]

    snapshot = Table([[_radar(latest, first, compare), _bars(latest)]],
                     colWidths=[80 * mm, CONTENT_W - 80 * mm])
    snapshot.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [
        KeepTogether([Paragraph("Perfil actual", st["h2"]), snapshot,
                      Paragraph("Puntajes en escala de 1 a 10 estimados a partir de 15 ítems IPIP.",
                                st["small"])]),
        Paragraph("Interpretación por rasgo", st["h2"]),
        _trait_cards(profile, latest, first, compare, st),
    ]

    if compare:
        story += [KeepTogether([Paragraph("Evolución en el tiempo", st["h2"]), _evolution(histories)])]
    if histories:
        table, note = _history_table(histories, st)
        story += [KeepTogether([Paragraph("Historial de evaluaciones", st["h2"]), table])]
        if note:
            story += [Spacer(1, 3), Paragraph(note, st["small"])]

    story += [Paragraph("Recomendación", st["h2"]),
              Paragraph(recommendation_with_support(profile), st["body"])]

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return buffer.getvalue()
