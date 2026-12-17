import pytest
from django.db import IntegrityError
from rest_framework.throttling import ScopedRateThrottle

from apps.common import health
from apps.common.checks import payment_and_demo_settings
from apps.common.exceptions import api_exception_handler
from apps.common.logging import JSONFormatter, RequestIDFilter


def test_deploy_checks_flag_unsafe_payment_settings(settings):
    ids = {w.id for w in payment_and_demo_settings(None)}
    assert ids == {"insurance.W001", "insurance.W002"}
    settings.PAYMENTS_ALLOW_MOCK = settings.PAYMENTS_ALLOW_SIMULATION = False
    settings.RAZORPAY_KEY_ID = settings.RAZORPAY_KEY_SECRET = "x"
    assert payment_and_demo_settings(None) == []
    settings.RAZORPAY_WEBHOOK_SECRET = ""
    assert [w.id for w in payment_and_demo_settings(None)] == ["insurance.W003"]


def test_json_log_line_has_request_id_and_extras():
    import json
    import logging
    import sys

    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "f", 1, "failed %s", ("job",), sys.exc_info())
    record.claim = "CLM-1"
    RequestIDFilter().filter(record)
    line = json.loads(JSONFormatter().format(record))
    assert line["message"] == "failed job"
    assert line["claim"] == "CLM-1"
    assert line["request_id"] == "-"
    assert "ValueError: boom" in line["exception"]


def test_error_envelope_for_database_conflicts():
    response = api_exception_handler(IntegrityError("duplicate key"), {})
    assert response.status_code == 409
    assert response.data["error"]["code"] == "conflict"
    assert "duplicate key" not in str(response.data)  # no schema details leak
    assert api_exception_handler(RuntimeError(), {}) is None


@pytest.mark.django_db
def test_login_is_throttled(api, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"login": "2/min"})
    client = api()
    statuses = [
        client.post("/api/v1/auth/login", {"email": "a@b.test", "password": "x"}, format="json").status_code
        for _ in range(3)
    ]
    assert statuses == [401, 401, 429]


def test_database_url_is_parsed(monkeypatch):
    from config.settings.env import database_config, env_bool, env_list

    monkeypatch.setenv("DATABASE_URL", "postgres://u:p%40ss@db.internal:6543/app")
    config = database_config()
    assert (config["HOST"], config["PORT"], config["PASSWORD"], config["NAME"]) == (
        "db.internal",
        "6543",
        "p@ss",
        "app",
    )
    monkeypatch.setenv("FLAG", "Yes")
    monkeypatch.setenv("ITEMS", "a, b ,")
    assert env_bool("FLAG") is True
    assert env_list("ITEMS") == ["a", "b"]


def test_health_dependency_probes(monkeypatch):
    import kafka
    import redis

    seen = []

    class FakeRedis:
        def ping(self):
            seen.append("redis")

    class FakeAdmin:
        def __init__(self, **kwargs):
            seen.append("kafka")

        def close(self):
            seen.append("closed")

    monkeypatch.setattr(redis.Redis, "from_url", lambda *a, **k: FakeRedis())
    monkeypatch.setattr(kafka, "KafkaAdminClient", FakeAdmin)
    health.check_redis()
    health.check_kafka()
    assert seen == ["redis", "kafka", "closed"]
