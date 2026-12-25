"""
Locust load test simulating concurrent candidates registering, uploading a resume,
selecting a track, and polling/taking the exam.

Usage (headless 30s run with 25 concurrent users):
    locust -f tests/locustfile.py --headless -u 25 -r 5 -t 30s --host http://127.0.0.1:8010
"""

import json
import uuid
from locust import HttpUser, between, task


class CandidateExamUser(HttpUser):
    """Simulates a realistic candidate browsing and answering MCQ questions."""

    wait_time = between(0.2, 0.8)

    def on_start(self):
        # Fetch registration page to obtain signed csrf_token cookie
        self.client.get("/")
        self.csrf = self.client.cookies.get("csrf_token", "")
        self.email = f"load_{uuid.uuid4().hex[:10]}@example.com"

    @task(3)
    def browse_health_and_registration(self):
        self.client.get("/health")
        self.client.get("/")

    @task(2)
    def register_and_onboard(self):
        headers = {"X-CSRF-Token": self.csrf}
        r = self.client.post(
            "/register",
            data={
                "full_name": "Load Tester",
                "email": f"load_{uuid.uuid4().hex[:12]}@example.com",
                "phone": "9876543210",
                "college": "Load Institute",
                "degree": "BTech CS",
                "graduation_year": "2026",
                "cgpa_or_percentage": "8.5",
                "consent_given": "true",
                "csrf_token": self.csrf,
            },
            headers=headers,
            allow_redirects=False,
        )
        if r.status_code == 303:
            self.client.get("/resume")
            self.client.post(
                "/resume",
                files={"resume_file": ("cv.pdf", b"%PDF-1.4 sample resume text", "application/pdf")},
                data={"csrf_token": self.csrf},
                headers=headers,
                allow_redirects=False,
            )
            self.client.post(
                "/track",
                data={"track": "python", "csrf_token": self.csrf},
                headers=headers,
                allow_redirects=False,
            )
            self.client.get("/api/candidate/status")
