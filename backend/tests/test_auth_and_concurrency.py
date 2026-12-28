"""Run from backend/:  python -m unittest"""
import base64
import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import fitz
from fastapi.testclient import TestClient
from supabase import AuthApiError

from app.dependencies import get_user_email, get_user_id
from app.routes import usc_news
from app.services import syllabus_extraction
from main import app

EMPTY = json.dumps({
    "class_name": "Test", "class_code": None, "semester": None, "first_day_of_classes": None, "meetings": [],
    "grading_unit": "percent", "grade_weights": [], "assignments": [], "office_hours": [],
})
AUTH = {"Authorization": "Bearer some-token"}


def make_token(claims: dict) -> str:
    body = json.dumps(claims, ensure_ascii=False, separators=(",", ":")).encode()
    return "header." + base64.urlsafe_b64encode(body).decode().rstrip("=") + ".signature"


def make_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Made-up syllabus")
    return doc.tobytes()


def fake_supabase(get_user):
    return lambda token: SimpleNamespace(auth=SimpleNamespace(get_user=get_user))


def fake_genai(generate):
    return SimpleNamespace(
        Client=lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    )


class TokenClaimsTest(unittest.TestCase):
    def test_reads_claims_whatever_the_name(self):
        for name in ["Ana Souza", "Zoë Müller", "陈小明", "王芳", "김민준"]:
            for pad in range(3):  # shifts the name across base64 group boundaries
                token = make_token({"sub": "user-1", "email": "a@example.com", "name": " " * pad + name})
                with self.subTest(name=name, pad=pad):
                    self.assertEqual(get_user_id(token), "user-1")
                    self.assertEqual(get_user_email(token), "a@example.com")


class SyllabusUploadTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.gemini_calls = 0

    def upload(self, get_user, generate=None):
        def default_generate(**_):
            self.gemini_calls += 1
            return SimpleNamespace(text=EMPTY)

        with (
            patch("app.dependencies.get_supabase", fake_supabase(get_user)),
            patch.object(syllabus_extraction, "genai", fake_genai(generate or default_generate)),
        ):
            return self.client.post(
                "/upload-syllabus/", headers=AUTH, files={"file": ("s.pdf", make_pdf(), "application/pdf")}
            )

    def test_signed_in_user_can_upload(self):
        res = self.upload(lambda token: SimpleNamespace(user="someone"))
        self.assertEqual((res.status_code, res.json().get("class_name")), (200, "Test"))

    def test_fake_token_never_reaches_gemini(self):
        def reject(token):
            raise AuthApiError("invalid JWT", 403, "bad_jwt")

        self.assertEqual(self.upload(reject).status_code, 401)
        self.assertEqual(self.gemini_calls, 0)

    def test_auth_outage_is_not_reported_as_signed_out(self):
        def fail(token):
            raise ConnectionError("down")

        self.assertEqual(self.upload(fail).status_code, 503)
        self.assertEqual(self.gemini_calls, 0)

    def test_other_requests_run_during_an_upload(self):
        started, release = threading.Event(), threading.Event()

        def slow_generate(**_):
            started.set()
            release.wait(5)
            return SimpleNamespace(text=EMPTY)

        with TestClient(app) as client, ThreadPoolExecutor() as pool:
            self.client = client
            job = pool.submit(self.upload, lambda token: SimpleNamespace(user="someone"), slow_generate)
            self.assertTrue(started.wait(5))
            health = pool.submit(client.get, "/health")
            try:
                self.assertEqual(health.result(timeout=2).status_code, 200)
                self.assertFalse(job.done())
            finally:
                release.set()
            self.assertEqual(job.result(timeout=5).status_code, 200)


class NewsTest(unittest.TestCase):
    def test_simultaneous_requests_share_one_gemini_call(self):
        calls = []

        def generate(**_):
            calls.append(1)
            time.sleep(0.2)
            return SimpleNamespace(text="{}")

        with (
            patch.dict(usc_news._cache, {"data": None, "expires_at": None}),
            patch.object(usc_news, "_fetch", lambda url: "news"),
            patch.object(usc_news, "genai", fake_genai(generate)),
            ThreadPoolExecutor() as pool,
        ):
            results = list(pool.map(lambda _: usc_news.get_usc_news(), range(5)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(results), 5)


if __name__ == "__main__":
    unittest.main()
