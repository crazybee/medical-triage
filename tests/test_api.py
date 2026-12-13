"""HTTP contract tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_openapi_uses_the_sample_encounter(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    example = schema["components"]["schemas"]["TriageRequest"]["example"]

    assert example == {
        "patient_id": "p-100",
        "symptoms": "Sudden slurred speech and face drooping",
        "age": 66,
        "gender": "female",
        "channel": "web",
        "history": ["takes an anticoagulant"],
    }


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_triage_returns_decision(client: TestClient) -> None:
    response = client.post(
        "/v1/triage",
        json={
            "patient_id": "p-100",
            "symptoms": "Sudden slurred speech and face drooping",
            "age": 66,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["urgency"] == "emergency"
    assert body["specialty"] == "neurology"
    assert len(body["trace"]) == 4


def test_short_symptoms_are_rejected(client: TestClient) -> None:
    response = client.post("/v1/triage", json={"patient_id": "p-101", "symptoms": "x"})

    assert response.status_code == 422
