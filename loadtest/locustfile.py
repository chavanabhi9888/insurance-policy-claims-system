"""Mixed read/quote load.

Seed the data first, raise the throttles for the run, then:
    docker compose run --rm test locust -f loadtest/locustfile.py --host http://web:8000 \
        --headless -u 20 -r 5 -t 60s
"""

import os
import random

from locust import HttpUser, between, task

PASSWORD = os.environ.get("LOADTEST_PASSWORD", "Demo-Passw0rd!2026")
CUSTOMERS = ["aarav", "diya", "kabir", "ananya", "rohan", "isha", "vivaan", "saanvi"]


class CustomerUser(HttpUser):
    weight = 4
    wait_time = between(0.5, 2)

    def on_start(self):
        email = f"{random.choice(CUSTOMERS)}@example.test"
        response = self.client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        response.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {response.json()['access']}"

    @task(4)
    def policies(self):
        self.client.get("/api/v1/policies")

    @task(2)
    def claims(self):
        self.client.get("/api/v1/claims")

    @task(2)
    def products(self):
        self.client.get("/api/v1/products")

    @task(1)
    def motor_quote(self):
        self.client.post(
            "/api/v1/quotes",
            json={
                "product": "private-car",
                "motor": {
                    "registration_number": f"MH14LT{random.randint(1000, 9999)}",
                    "make_model": "Load Test Hatch",
                    "ex_showroom_price": "750000",
                    "engine_cc": 1197,
                    "registration_date": "2023-04-01",
                    "city": "Pune",
                    "ncb_years": 1,
                    "addons": ["RSA"],
                },
            },
        )


class AdminUser(HttpUser):
    weight = 1
    wait_time = between(2, 5)

    def on_start(self):
        response = self.client.post(
            "/api/v1/auth/login", json={"email": "admin@example.test", "password": PASSWORD}
        )
        response.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {response.json()['access']}"

    @task
    def dashboard(self):
        self.client.get("/api/v1/reports/dashboard")
