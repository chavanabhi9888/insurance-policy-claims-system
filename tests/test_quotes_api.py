import pytest

from apps.products.models import RateTable
from apps.quotes.models import Quote

pytestmark = pytest.mark.django_db


def quote_payload(motor_inputs, **extra):
    return {"product": "private-car", "motor": motor_inputs, **extra}


def test_customer_creates_and_lists_own_quote(api, catalogue, customer, other_customer, motor_inputs):
    response = api(customer).post("/api/v1/quotes", quote_payload(motor_inputs), format="json")
    assert response.status_code == 201, response.data
    assert response.data["number"].startswith("QTE-")
    assert response.data["sum_insured"] == "560000.00"

    detail = f"/api/v1/quotes/{response.data['id']}"
    assert api(customer).get(detail).status_code == 200
    assert api(customer).get("/api/v1/quotes").data["count"] == 1
    # object level: another customer cannot see it, not even that it exists
    assert api(other_customer).get(detail).status_code == 404
    assert api(other_customer).get("/api/v1/quotes").data["count"] == 0


def test_agent_quotes_for_customer(api, catalogue, customer, agent, underwriter, health_inputs):
    payload = {"product": "family-health", "health": health_inputs, "customer_email": customer.email}
    response = api(agent).post("/api/v1/quotes", payload, format="json")
    assert response.status_code == 201, response.data
    quote = Quote.objects.get(pk=response.data["id"])
    assert (quote.agent, quote.customer) == (agent, customer)
    for user in (agent, customer, underwriter):
        assert api(user).get(f"/api/v1/quotes/{quote.pk}").status_code == 200


def test_quote_numbers_are_sequential(api, catalogue, customer, motor_inputs):
    first = api(customer).post("/api/v1/quotes", quote_payload(motor_inputs), format="json").data
    second = api(customer).post("/api/v1/quotes", quote_payload(motor_inputs), format="json").data
    assert int(second["number"][-6:]) == int(first["number"][-6:]) + 1


def test_role_and_input_rules(api, catalogue, customer, other_customer, agent, surveyor, motor_inputs):
    assert api(surveyor).post("/api/v1/quotes", quote_payload(motor_inputs), format="json").status_code == 403
    foreign = api(customer).post(
        "/api/v1/quotes", quote_payload(motor_inputs, customer_email=other_customer.email), format="json"
    )
    assert foreign.status_code == 403
    missing = api(agent).post("/api/v1/quotes", quote_payload(motor_inputs), format="json")
    assert missing.data["error"]["code"] == "customer_required"
    wrong_block = api(customer).post("/api/v1/quotes", {"product": "private-car"}, format="json")
    assert wrong_block.status_code == 400
    bad_addon = api(customer).post(
        "/api/v1/quotes", quote_payload({**motor_inputs, "addons": ["NOPE"]}), format="json"
    )
    assert bad_addon.data["error"]["code"] == "rating_error"


def test_products_and_rate_publishing(api, catalogue, customer, admin_user, underwriter):
    products = api(customer).get("/api/v1/products").data
    assert {p["code"] for p in products["results"]} == {"private-car", "family-health"}
    assert api(customer).get("/api/v1/products/private-car").data["line"] == "MOTOR"
    assert api(customer).get("/api/v1/rate-tables").status_code == 403

    payload = {
        "product": "private-car",
        "effective_from": "2030-01-01",
        "rules": [{"factor": "GST", "value": "18"}],
    }
    assert api(underwriter).post("/api/v1/rate-tables", payload, format="json").status_code == 403
    created = api(admin_user).post("/api/v1/rate-tables", payload, format="json")
    assert created.status_code == 201, created.data
    assert created.data["version"] == 2
    assert api(underwriter).get(f"/api/v1/rate-tables/{created.data['id']}").status_code == 200
    assert RateTable.objects.filter(product=catalogue["motor"]).count() == 2


def test_future_rates_are_not_used(api, catalogue, customer, admin_user, motor_inputs):
    api(admin_user).post(
        "/api/v1/rate-tables",
        {
            "product": "private-car",
            "effective_from": "2099-01-01",
            "rules": [{"factor": "GST", "value": "1"}],
        },
        format="json",
    )
    assert api(customer).post("/api/v1/quotes", quote_payload(motor_inputs), format="json").status_code == 201


def test_openapi_schema_renders(api):
    assert api().get("/api/schema/").status_code == 200
