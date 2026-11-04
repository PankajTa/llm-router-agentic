from types import SimpleNamespace

import pytest

from llm_router_agentic.domain import ModelDeployment, RoutingRequest
from llm_router_agentic.gateway import IntelligentRouter
from llm_router_agentic.classifier import RulesClassifier


def model(model_id: str) -> ModelDeployment:
    return ModelDeployment(
        id=model_id,
        provider="test",
        model_name=model_id,
        task_capabilities=["*"],
        context_window=100_000,
        max_output_tokens=4096,
        quality_score=0.8,
        input_cost_per_million=0,
        output_cost_per_million=0,
        allowed_privacy_tiers=["public"],
        regions=["*"],
        supports_tools=True,
    )


class Registry:
    async def list_models(self):
        return [model("first"), model("second")]


class State:
    def __init__(self):
        self.failed = []

    async def is_open(self, model_id):
        return False

    async def record_failure(self, model_id):
        self.failed.append(model_id)

    async def record_success(self, model_id):
        pass


class Telemetry:
    def __init__(self):
        self.events = []

    async def publish(self, event):
        self.events.append(event)


@pytest.mark.asyncio
async def test_gateway_fails_over_and_publishes_success(monkeypatch) -> None:
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs["model"])
        if kwargs["model"] == "first":
            raise TimeoutError("provider timed out")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="answer", tool_calls=None)
                )
            ]
        )

    monkeypatch.setattr("llm_router_agentic.gateway.litellm.acompletion", complete)
    state = State()
    telemetry = Telemetry()
    router = IntelligentRouter(
        Registry(), RulesClassifier(), state, telemetry, request_timeout_seconds=1
    )
    result = await router.route(
        RoutingRequest(messages=[{"role": "user", "content": "Hello"}])
    )
    assert result.content == "answer"
    assert result.model_id == "second"
    assert result.attempts == ["first", "second"]
    assert calls == ["first", "second"]
    assert state.failed == ["first"]
    assert telemetry.events[0]["status"] == "success"


@pytest.mark.asyncio
async def test_gateway_does_not_retry_open_circuit(monkeypatch) -> None:
    class OpenFirstState(State):
        async def is_open(self, model_id):
            return model_id == "first"

    async def complete(**kwargs):
        assert kwargs["model"] == "second"
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="answer", tool_calls=None)
                )
            ]
        )

    monkeypatch.setattr("llm_router_agentic.gateway.litellm.acompletion", complete)
    router = IntelligentRouter(
        Registry(), RulesClassifier(), OpenFirstState(), Telemetry(), 1
    )
    result = await router.route(
        RoutingRequest(messages=[{"role": "user", "content": "Hello"}])
    )
    assert result.attempts == ["second"]


@pytest.mark.asyncio
async def test_gateway_forwards_tool_schemas_and_returns_tool_calls(monkeypatch) -> None:
    tool = {
        "type": "function",
        "function": {"name": "lookup", "parameters": {"type": "object"}},
    }

    async def complete(**kwargs):
        assert kwargs["tools"] == [tool]
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                model_dump=lambda: {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {"name": "lookup", "arguments": "{}"},
                                }
                            )
                        ],
                    )
                )
            ]
        )

    monkeypatch.setattr("llm_router_agentic.gateway.litellm.acompletion", complete)
    router = IntelligentRouter(
        Registry(), RulesClassifier(), State(), Telemetry(), request_timeout_seconds=1
    )
    result = await router.route(
        RoutingRequest(
            messages=[{"role": "user", "content": "Look this up"}],
            tools=[tool],
        )
    )
    assert result.content is None
    assert result.tool_calls[0]["function"]["name"] == "lookup"
