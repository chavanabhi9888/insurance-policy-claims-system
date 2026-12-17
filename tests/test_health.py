import pytest

from apps.common import health


@pytest.mark.django_db
def test_readiness_ok(client, monkeypatch):
    monkeypatch.setattr(health, "check_redis", lambda: None)
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


@pytest.mark.django_db
def test_readiness_reports_failing_dependency(client, monkeypatch, settings):
    settings.EVENT_PUBLISHER = "kafka"

    def boom():
        raise ConnectionError("down")

    monkeypatch.setattr(health, "check_redis", lambda: None)
    monkeypatch.setattr(health, "check_kafka", boom)
    response = client.get("/health/")
    assert response.status_code == 503
    assert response.json()["checks"]["kafka"] == "error"


def test_liveness_echoes_safe_request_id(client):
    response = client.get("/health/live/", headers={"X-Request-ID": "abc12345-trace"})
    assert response["X-Request-ID"] == "abc12345-trace"


def test_unsafe_request_id_is_replaced(client):
    response = client.get("/health/live/", headers={"X-Request-ID": "bad id"})
    assert response["X-Request-ID"] != "bad id"
