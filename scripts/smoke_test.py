"""End-to-end smoke test of the deployed SoulMetrics system (functional cases PF-01..PF-08 + latency).

Runs against the live backend, which calls the model Space on Hugging Face. Standard library only.

    python scripts/smoke_test.py                                    # default: production backend
    python scripts/smoke_test.py --base-url http://localhost:8000 --runs 5
    python scripts/smoke_test.py --report qa_report.md              # also write a Markdown report

Each run registers a new user named smoke-<timestamp>. Pass --username/--password (or SMOKE_USERNAME /
SMOKE_PASSWORD) to reuse one QA account instead. Exit code 0 only if every case passes.
Every prediction uses a little of the model Space's free daily ZeroGPU quota: keep --runs small.
"""

import argparse
import base64
import json
import os
import secrets
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

DEFAULT_BASE_URL = "https://soulmetrics-0ndv.onrender.com"
ITEMS = ["EXT4", "EXT5", "EXT7", "AGR4", "AGR5", "AGR9", "CSN1", "CSN5", "CSN6",
         "EST1", "EST6", "EST8", "OPN1", "OPN2", "OPN10"]
TRAITS = ["EXT", "AGR", "CSN", "EST", "OPN"]
SAMPLE = dict(zip(ITEMS, [2, 4, 3, 5, 1, 4, 4, 3, 2, 3, 2, 2, 4, 2, 5]))
LATENCY_LIMIT_S = 5.0  # warm-request target agreed for SOUL-19


class Client:
    def __init__(self, base_url, timeout):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.token = None

    def request(self, method, path, body=None, auth=True, raw=False):
        headers = {"Content-Type": "application/json"}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status, payload, ctype = resp.status, resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as err:
            status, payload, ctype = err.code, err.read(), err.headers.get("Content-Type", "")
        elapsed = time.perf_counter() - t0
        if raw:
            return status, payload, ctype, elapsed
        try:
            parsed = json.loads(payload or b"null")
        except ValueError:
            parsed = payload.decode(errors="replace")[:300]
        return status, parsed, elapsed


class Runner:
    def __init__(self):
        self.results = []

    def case(self, code, title, fn):
        t0 = time.perf_counter()
        try:
            detail = fn() or ""
            ok = True
        except AssertionError as err:
            ok, detail = False, str(err)
        except Exception as err:  # network errors etc.
            ok, detail = False, f"{type(err).__name__}: {err}"
        self.results.append((code, title, ok, time.perf_counter() - t0, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {code}  {title}  ({time.perf_counter() - t0:.1f}s)  {detail}", flush=True)
        return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", default=os.environ.get("SMOKE_BASE_URL", DEFAULT_BASE_URL))
    p.add_argument("--username", default=os.environ.get("SMOKE_USERNAME"))
    p.add_argument("--password", default=os.environ.get("SMOKE_PASSWORD"))
    p.add_argument("--runs", type=int, default=3, help="warm predictions timed for latency (default 3)")
    p.add_argument("--timeout", type=float, default=240, help="per-request timeout; covers cold starts")
    p.add_argument("--report", help="write a Markdown report to this file")
    args = p.parse_args()

    c, r = Client(args.base_url, args.timeout), Runner()
    started = datetime.now(timezone.utc)
    print(f"Smoke test against {c.base_url} at {started:%Y-%m-%d %H:%M UTC}\n")

    # Wake the free Render service first so case timings are not dominated by its cold start.
    t0 = time.perf_counter()
    status, _, _ = c.request("GET", "/api/questions/", auth=False)
    wake_s = time.perf_counter() - t0
    print(f"backend reachable: HTTP {status} after {wake_s:.1f}s (includes cold start if it was asleep)\n")

    username = args.username or f"smoke-{started:%Y%m%d%H%M%S}"
    password = args.password or secrets.token_urlsafe(16)

    def pf01():
        if args.username:
            return f"skipped registration, using existing user {username}"
        status, body, _ = c.request("POST", "/api/auth/register/", {
            "username": username, "email": f"{username}@example.com", "password": password,
            "age": 25, "occupation": "QA"}, auth=False)
        assert status == 201, f"HTTP {status}: {body}"
        return f"user {username} created"

    def pf02():
        status, body, _ = c.request("POST", "/api/auth/login/", {"username": username, "password": password}, auth=False)
        assert status == 200 and "access" in body and "refresh" in body, f"HTTP {status}: {body}"
        c.token = body["access"]
        claims = json.loads(base64.urlsafe_b64decode(c.token.split(".")[1] + "=="))
        hours = (claims["exp"] - claims["iat"]) / 3600
        # The web client never refreshes its token; a short lifetime logs users out mid-test (401).
        assert hours >= 1, f"access token lasts only {hours * 60:.0f} min"
        status, _, _ = c.request("POST", "/api/auth/login/", {"username": username, "password": "wrong"}, auth=False)
        assert status == 401, f"wrong password gave HTTP {status}, expected 401"
        return f"JWT issued (valid {hours:.0f} h); wrong password rejected"

    def pf03():
        status, _, _ = c.request("POST", "/api/predict/", SAMPLE, auth=False)
        assert status == 401, f"HTTP {status}, expected 401"
        return "predict without token rejected (401)"

    def pf04():
        status, body, _ = c.request("GET", "/api/questions/", auth=False)
        assert status == 200, f"HTTP {status}"
        assert list(body) == ITEMS, f"items {list(body)}"
        assert all(q.get("text") and q.get("category") for q in body.values()), "question without text/category"
        return "15 IPIP items in the model's order"

    def pf05():
        status, body, _ = c.request("POST", "/api/predict/", {**SAMPLE, "OPN10": 6})
        assert status == 400 and "OPN10" in body, f"out of range: HTTP {status}: {body}"
        partial = {k: v for k, v in SAMPLE.items() if k != "EXT4"}
        status, body, _ = c.request("POST", "/api/predict/", partial)
        assert status == 400 and "EXT4" in body, f"missing item: HTTP {status}: {body}"
        return "out-of-range and missing answers rejected (400)"

    first_predict = {}

    def pf06():
        status, body, elapsed = c.request("POST", "/api/predict/", SAMPLE)
        first_predict["s"] = elapsed
        assert status == 200, f"HTTP {status}: {body}"
        scores = body["personality_prediction"]
        assert list(scores) == TRAITS, f"traits {list(scores)}"
        for t, v in scores.items():
            assert 1 <= v["score"] <= 10 and v["level"] in {"low", "medium", "high", "excellent"}, f"{t}: {v}"
        assert body["trait_descriptions"], "empty trait descriptions"
        return ", ".join(f"{t} {v['score']}" for t, v in scores.items()) + f" (first call {elapsed:.1f}s)"

    def pf07():
        status, body, _ = c.request("GET", "/api/history/")
        assert status == 200, f"HTTP {status}"
        rows = body["results"] if isinstance(body, dict) and "results" in body else body
        assert rows and rows[0]["answers_data"] == SAMPLE, "latest history entry does not match the submitted answers"
        return f"{len(rows)} entr{'y' if len(rows) == 1 else 'ies'}; latest matches the submission"

    def pf08():
        status, body, _ = c.request("GET", "/api/profile/personality/")
        assert status == 200 and body.get("has_personality_profile"), f"profile: HTTP {status}: {str(body)[:200]}"
        status, payload, ctype, _ = c.request("GET", "/api/profile/personality/export/", raw=True)
        assert status == 200 and payload[:4] == b"%PDF", f"PDF: HTTP {status}, content-type {ctype}"
        return f"profile built; PDF report {len(payload) / 1024:.0f} KB"

    cases = [
        ("PF-01", "Registro de usuario", pf01),
        ("PF-02", "Inicio de sesión (JWT)", pf02),
        ("PF-03", "Acceso sin token rechazado", pf03),
        ("PF-04", "Cuestionario IPIP-15", pf04),
        ("PF-05", "Validación de respuestas inválidas", pf05),
        ("PF-06", "Inferencia de rasgos Big Five", pf06),
        ("PF-07", "Historial de evaluaciones", pf07),
        ("PF-08", "Perfil y reporte PDF", pf08),
    ]
    for code, title, fn in cases:
        ok = r.case(code, title, fn)
        if not ok and code in {"PF-01", "PF-02"} and not c.token:
            print("\nCannot continue without a logged-in user.")
            break

    latencies = []
    if c.token and any(code == "PF-06" and ok for code, _, ok, _, _ in r.results):
        print(f"\nLatency: {args.runs} warm predictions")
        for i in range(args.runs):
            status, _, elapsed = c.request("POST", "/api/predict/", SAMPLE)
            print(f"  run {i + 1}: HTTP {status} in {elapsed:.2f}s")
            if status == 200:
                latencies.append(elapsed)
    lat_ok = bool(latencies) and statistics.mean(latencies) < LATENCY_LIMIT_S
    if latencies:
        print(f"  mean {statistics.mean(latencies):.2f}s, max {max(latencies):.2f}s "
              f"(target < {LATENCY_LIMIT_S:.0f}s): {'PASS' if lat_ok else 'FAIL'}")

    passed = sum(ok for _, _, ok, _, _ in r.results)
    all_ok = passed == len(cases) and lat_ok
    print(f"\n{passed}/{len(cases)} functional cases passed; latency {'PASS' if lat_ok else 'FAIL'}")

    if args.report:
        lines = [
            "# SoulMetrics: reporte de pruebas de humo (producción)",
            "",
            f"- Fecha: {started:%Y-%m-%d %H:%M UTC}",
            f"- Backend: {c.base_url}",
            f"- Usuario de prueba: `{username}`",
            f"- Primera respuesta del backend: {wake_s:.1f} s (incluye arranque en frío si estaba dormido)",
            "",
            "| Caso | Descripción | Resultado | Tiempo | Detalle |",
            "|---|---|---|---|---|",
            *[f"| {code} | {title} | {'✅ PASS' if ok else '❌ FAIL'} | {secs:.1f} s | {detail} |"
              for code, title, ok, secs, detail in r.results],
            "",
            "## Latencia de inferencia (POST /api/predict/, en caliente)",
            "",
        ]
        if latencies:
            lines += [
                f"- Ejecuciones: {len(latencies)}",
                f"- Promedio: {statistics.mean(latencies):.2f} s; máximo: {max(latencies):.2f} s; "
                f"primera llamada: {first_predict.get('s', 0):.2f} s",
                f"- Objetivo: < {LATENCY_LIMIT_S:.0f} s → {'✅ cumple' if lat_ok else '❌ no cumple'}",
            ]
        else:
            lines.append("- No medida (falló la inferencia).")
        lines += ["", f"**Resultado global: {'✅ APROBADO' if all_ok else '❌ CON FALLAS'}** "
                      f"({passed}/{len(cases)} casos funcionales)"]
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"Report written to {args.report}")

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
