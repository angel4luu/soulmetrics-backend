import json
import os

from django.conf import settings


def get_test_questions():
    file_path = os.path.join(settings.BASE_DIR, "static", "test_questions.json")
    with open(file_path, "r") as f:
        return json.load(f)
