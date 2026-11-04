import json

from fastapi.testclient import TestClient

from llm_router_agentic.api import create_app
from llm_router_agentic.config import Settings


def test_api_health_registry_and_policy_rejection(tmp_path) -> None:
    model = {
        "id": "public-model",
        "provider": "test",
        "model_name": "test/model",
        "task_capabilities": ["*"],
        "modalities": ["text"],
        "context_window": 8192,
        "max_output_tokens": 2048,
        "quality_score": 0.8,
        "allowed_privacy_tiers": ["public"],
        "regions": ["*"],
    }
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'registry.db'}",
        models_json=json.dumps([model]),
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert [entry["id"] for entry in client.get("/v1/models").json()] == [
            "public-model"
        ]
        response = client.post(
            "/v1/route",
            json={
                "messages": [{"role": "user", "content": "restricted request"}],
                "privacy_tier": "restricted",
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"] == "No deployment satisfies the request policy"
