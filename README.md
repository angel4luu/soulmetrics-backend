# SoulMetrics Backend

SoulMetrics is a Django REST Framework backend for questionnaire-based Big Five
personality predictions, assessment history, personality profiles, and PDF reports.

## Architecture

The backend is a **layered modular monolith**: one Django deployment and one database,
with business capabilities organized into two Django applications.

```text
soulmetrics/                 Project settings, root URLs, ASGI/WSGI
accounts/
    models.py                CustomUser (identity and demographics)
    services.py              Registration, demographic updates, token blacklisting
    api/                     URLs, views, input/output serializers
    migrations/              Accounts schema history
    tests/
assessments/
    models.py                PredictionHistory and PersonalityProfile
    traits.py                Score levels and JSON-backed trait text lookups
    services/
        predictions.py       Prediction processing and history retrieval
        profiles.py          Synchronous profile aggregation
        questions.py         Questionnaire JSON loading
        reports.py           ReportLab PDF generation
    integrations/
        model_client.py      HTTP client for the external model service
    api/                     URLs, views, input/output serializers
    admin.py                 PredictionHistory admin registration
    migrations/              Assessment schema history
    tests/
static/                      Questionnaire and trait text JSON files
```

Views handle HTTP, permissions, validation, and serialization. Services coordinate
business workflows and persistence through Django's ORM. The model client handles
communication with the external prediction service. Simple user-scoped reads may
use the ORM directly; there is no repository abstraction.

`accounts.CustomUser` is the authentication model. Assessment models refer to it
through `settings.AUTH_USER_MODEL`. Accounts does not depend on assessments.
The old `api` application and its migrations have been removed; `api/` inside each
business module is an HTTP interface package, not another Django application.

## Current behavior

- Questions come from `static/test_questions.json`, in file order.
- Prediction accepts 15 integer answer fields: `EXT1/3/5`, `AGR1/3/5`,
  `CSN1/3/5`, `EST1/3/5`, and `OPN1/3/5`.
- Django calls `MODEL_SERVICE_URL` plus `/predict/` synchronously. The model lives
  in a separate service; this backend does not load the local pickle for inference.
- Scores are clamped to 1–10 and mapped to low, medium, high, or excellent levels.
  Trait descriptions are randomly selected from the existing JSON dictionaries.
- Predictions save history and return scores, descriptions, and chart data.
- GET `/api/profile/personality/` synchronously refreshes aggregates from history.
  The existing `EST` to neuroticism mapping is retained.
- Fields named `ai_summary`, `ai_trends_analysis`, and `ai_recommendation` currently
  contain static placeholder text. A real LLM integration is future work.
- PDF export uses ReportLab and the saved profile. It does not refresh the profile.
- Celery, Redis, and background workers are not part of the implementation.

## Local development

Use Python 3.12, matching the Docker image. The project continues to use
`requirements.txt`; uv can install those requirements without converting the repo
into a uv project.

```bash
uv venv --python 3.12 --managed-python .venv
uv pip install --python .venv/bin/python -r requirements.txt
source .venv/bin/activate

python manage.py migrate
python manage.py runserver
```

The development server listens on `http://127.0.0.1:8000/`. In VS Code, select
`.venv/bin/python` as the project interpreter. To use the existing admin site,
create an administrator with `python manage.py createsuperuser`.

Configuration is read from environment variables; `.env` files are not loaded
automatically.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Database connection; defaults to local `db.sqlite3` |
| `MODEL_SERVICE_URL` | External model URL; defaults to the configured Hugging Face Space |
| `SECRET_KEY` | Django signing key; set explicitly outside local development |
| `DEBUG` | Defaults to `True`; set `False` for deployment |

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/register/` | Register a user |
| POST | `/api/auth/login/` | Obtain access and refresh JWTs |
| POST | `/api/auth/login/refresh/` | Refresh an access JWT |
| POST | `/api/auth/logout/` | Blacklist `refresh_token` |
| GET, PUT | `/api/auth/profile/` | Read or partially update demographics |
| GET | `/api/questions/` | Public questionnaire |
| POST | `/api/predict/` | Submit answers and save a prediction |
| GET | `/api/history/` | User history, newest first |
| GET | `/api/profile/personality/` | Refresh and read the personality profile |
| GET | `/api/profile/personality/export/` | Download `personality_report.pdf` |

Registration, login, refresh, and questions are public. Other endpoints require
`Authorization: Bearer <access-token>`. Existing response fields, messages, and
URL names are preserved. History is unpaginated by default and supports DRF
pagination if configured.

## Migration reset for this refactor

This undeployed project's local database was intentionally recreated with clean
initial migrations for `accounts` and `assessments`. Old local users, predictions,
profiles, and JWT records were discarded with authorization. New tables use
`accounts_*` and `assessments_*`; there is no legacy compatibility application.

An old checkout's SQLite database cannot simply be migrated in place across this
change. For disposable local data, stop the app, remove only the project's
`db.sqlite3`, and rebuild it using an explicit local database URL:

```bash
DATABASE_URL=sqlite:///db.sqlite3 python manage.py migrate
```

Do not apply this reset to an external database. Any database whose data must be
retained needs a separate data-transfer migration plan.

## Verification

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts assessments
```

Tests mock the external ML service and exercise authentication, user isolation,
questionnaire lookup, prediction processing, profile aggregation, PDF responses,
model ownership, and optional pagination. Fresh migrations and the suite can also
be checked against a dedicated disposable PostgreSQL database by setting
`DATABASE_URL`. Django's test runner creates a separate test database; do not point
verification commands at a production database.

## Deployment

The existing Docker and Render setup is retained. Docker uses Python 3.12 and
Gunicorn with `soulmetrics.wsgi:application`; Render's `build.sh` installs
requirements, collects static files, and applies migrations. `render.yaml` wires
its managed PostgreSQL connection into `DATABASE_URL`.

`docker-compose.yml` supplies an app and a PostgreSQL service. The app still uses
SQLite by default unless a PostgreSQL `DATABASE_URL` is explicitly supplied.
Compose uses PostgreSQL 16, compatible with Django 6. Existing PostgreSQL 13 data
volumes require a database upgrade or dump/restore before using the new image;
they cannot be reused directly. Verification uses a disposable PostgreSQL 16
instance and does not modify existing database volumes.

LLM integration, background processing, and a future migration to uv project
metadata/lockfiles are separate changes.
