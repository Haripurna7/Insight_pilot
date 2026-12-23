from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_datasets_endpoint():
    response = client.get("/api/v1/datasets")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

import app.api as api


def test_run_step_with_insights_endpoint(monkeypatch):
    fake_investigation = {
        "success": True,
        "business_question": "Why are orders delayed?",
        "step_objective": "Compare delivery performance.",
        "verification": {
            "status": "passed",
        },
    }

    fake_insights = {
        "status": "generated",
        "finding_count": 1,
        "findings": [
            {
                "title": "Delivery performance",
                "observation": "A test finding.",
                "evidence_ids": ["E001"],
            }
        ],
    }

    def fake_run_investigation_step(**kwargs):
        assert kwargs["business_question"] == "Why are orders delayed?"
        assert kwargs["step_objective"] == "Compare delivery performance."
        assert kwargs["relevant_tables"] == ["orders"]

        return fake_investigation

    def fake_generate_business_insights(investigation):
        assert investigation is fake_investigation
        return fake_insights

    monkeypatch.setattr(
        api,
        "run_investigation_step",
        fake_run_investigation_step,
    )

    monkeypatch.setattr(
        api,
        "generate_business_insights",
        fake_generate_business_insights,
    )

    response = client.post(
        "/api/v1/investigations/run-step-with-insights",
        json={
            "business_question": "Why are orders delayed?",
            "step_objective": "Compare delivery performance.",
            "relevant_tables": ["orders"],
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["investigation"]["success"] is True
    assert result["insights"]["status"] == "generated"
    assert result["insights"]["finding_count"] == 1


def test_run_step_with_insights_handles_invalid_request(monkeypatch):
    def fake_run_investigation_step(**kwargs):
        raise ValueError("Test investigation validation error.")

    monkeypatch.setattr(
        api,
        "run_investigation_step",
        fake_run_investigation_step,
    )

    response = client.post(
        "/api/v1/investigations/run-step-with-insights",
        json={
            "business_question": "Why are orders delayed?",
            "step_objective": "Compare delivery performance.",
            "relevant_tables": ["orders"],
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Test investigation validation error."
    )
