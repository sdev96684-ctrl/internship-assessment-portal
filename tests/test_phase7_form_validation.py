"""Table-driven API and Playwright tests for Phase 7: 2.3 (strict registration validation)."""

import socket
import threading
import time
import uuid

import pytest
from playwright.sync_api import sync_playwright
from pydantic import ValidationError
import uvicorn

from app.main import app
from app.schemas.candidate import CandidateRegisterInput
from tests.conftest import get_csrf_headers


def _valid_payload(**overrides):
    base = {
        "full_name": "Aarav Sharma",
        "email": f"sdev180109_{uuid.uuid4().hex[:6]}@gmail.com",
        "phone": "9876543210",
        "college": "St. Xavier's College, Mumbai",
        "degree": "B.Tech (Computer Science)",
        "graduation_year": "2026",
        "cgpa_or_percentage": "8.4 CGPA",
        "consent_given": True,
    }
    base.update(overrides)
    return base


VALIDATION_CASES = [
    # (field, value, expected_valid)
    ("full_name", "Dev Soni", True),
    ("full_name", "José María O'Connor", True),
    ("full_name", "Dev123", False),
    ("full_name", "A", False),
    ("full_name", "12345", False),
    ("email", "sdev180109@gmail.com", True),
    ("email", "9876543210", False),
    ("email", "missing-at.com", False),
    ("email", "bad@nodot", False),
    ("phone", "9876543210", True),
    ("phone", "+919876543210", True),
    ("phone", "+91 9876543210", True),
    ("phone", "98765abcde", False),
    ("phone", "5876543210", False),
    ("phone", "987654321", False),
    ("college", "JG University", True),
    ("college", "L.D. College of Engineering (Ahmedabad)", True),
    ("college", "Gujarat 2", False),
    ("degree", "B.Tech Computer Science", True),
    ("degree", "B.Sc. IT / CS", True),
    ("degree", "BTech 2026", False),
    ("graduation_year", "2026", True),
    ("graduation_year", "20ab", False),
    ("graduation_year", "1999", False),
    ("cgpa_or_percentage", "8.4 CGPA", True),
    ("cgpa_or_percentage", "84%", True),
    ("cgpa_or_percentage", "74%", True),
    ("cgpa_or_percentage", "105%", False),
    ("cgpa_or_percentage", "12.5 CGPA", False),
    ("cgpa_or_percentage", "abc", False),
]


@pytest.mark.parametrize("field,value,expected_valid", VALIDATION_CASES)
def test_schema_validation_table(field, value, expected_valid):
    """Table-driven validation checks against CandidateRegisterInput."""
    payload = _valid_payload(**{field: value})
    if expected_valid:
        obj = CandidateRegisterInput(**payload)
        assert obj is not None
    else:
        with pytest.raises(ValidationError):
            CandidateRegisterInput(**payload)


@pytest.mark.parametrize("field,value,expected_valid", VALIDATION_CASES)
def test_api_register_validation_table(client, field, value, expected_valid):
    """Table-driven validation checks against POST /register endpoint directly."""
    payload = _valid_payload(**{field: value})
    payload["consent_given"] = "true"
    csrf = get_csrf_headers(client)
    resp = client.post("/register", data=payload, headers=csrf, follow_redirects=False)
    if expected_valid:
        assert resp.status_code == 303, f"Expected 303 for {field}={value!r}, got {resp.status_code}"
    else:
        assert resp.status_code == 400, f"Expected 400 for {field}={value!r}, got {resp.status_code}"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_live_server(port: int):
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    return server, thread


def test_playwright_register_form_live_validation():
    """Playwright verifies Continue stays disabled until valid, inline errors appear, and valid submission succeeds."""
    port = _free_port()
    server, thread = _start_live_server(port)
    base_url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"{base_url}/", wait_until="networkidle")

            # Button must start disabled
            assert page.is_disabled("#register-submit-btn")

            # Invalid email on blur shows inline error and keeps button disabled
            page.fill("#email", "9876543210")
            page.locator("#email").blur()
            assert not page.locator("#err-email").evaluate("el => el.classList.contains('hidden')")
            assert page.is_disabled("#register-submit-btn")

            # Digits typed in name are stripped/blocked on input
            page.fill("#full_name", "Dev123")
            assert page.input_value("#full_name") == "Dev"

            # Fill valid fields and consent -> button enables and submits to /resume
            page.fill("#full_name", "Dev Soni")
            page.fill("#email", f"sdev180109_{uuid.uuid4().hex[:6]}@gmail.com")
            page.fill("#phone", "+91 9876543210")
            page.fill("#college", "JG University")
            page.fill("#degree", "B.Sc. IT")
            page.fill("#graduation_year", "2026")
            page.fill("#cgpa_or_percentage", "8.4 CGPA")
            page.check("#consent_given")

            assert not page.is_disabled("#register-submit-btn")
            page.click("#register-submit-btn")
            page.wait_for_url("**/resume", timeout=10000)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)
