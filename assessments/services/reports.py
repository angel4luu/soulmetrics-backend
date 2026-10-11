from io import BytesIO

from django.utils import timezone
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_personality_report(profile):
    """Render the existing personality report as PDF bytes."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()

    content = []

    # TITLE
    content.append(Paragraph("Personality Report", styles["Title"]))
    content.append(Spacer(1, 12))

    # SUMMARY
    content.append(Paragraph("Summary", styles["Heading2"]))
    content.append(
        Paragraph(profile.ai_summary or "No summary available", styles["BodyText"])
    )
    content.append(Spacer(1, 12))

    # TRAITS
    content.append(Paragraph("Traits Analysis", styles["Heading2"]))

    traits = {
        "Openness": profile.openness_conclusions,
        "Conscientiousness": profile.conscientiousness_conclusions,
        "Extraversion": profile.extraversion_conclusions,
        "Agreeableness": profile.agreeableness_conclusions,
        "Neuroticism": profile.neuroticism_conclusions,
    }

    for key, value in traits.items():
        content.append(Paragraph(f"{key}", styles["Heading3"]))
        content.append(Paragraph(str(value), styles["BodyText"]))
        content.append(Spacer(1, 8))

    # METADATA
    content.append(Paragraph("Metadata", styles["Heading2"]))

    days_active = (timezone.now() - profile.first_test_date).days

    meta = f"""
    Total tests: {profile.total_tests_taken}<br/>
    Days active: {days_active}<br/>
    Primary trait: {profile.primary_dominant_trait}<br/>
    Highest variance: {profile.highest_variance_trait}
    """

    content.append(Paragraph(meta, styles["BodyText"]))

    doc.build(content)

    return buffer.getvalue()
