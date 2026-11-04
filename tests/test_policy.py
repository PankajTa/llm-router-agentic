from llm_router_agentic.domain import ModelDeployment, RoutingRequest
from llm_router_agentic.policy import eligible_models, estimated_cost_usd, rank_models


def deployment(**overrides) -> ModelDeployment:
    values = {
        "id": "test",
        "provider": "test",
        "model_name": "test/model",
        "context_window": 8192,
        "max_output_tokens": 2048,
        "quality_score": 0.8,
        "input_cost_per_million": 1.0,
        "output_cost_per_million": 2.0,
        "allowed_privacy_tiers": ["public"],
    }
    return ModelDeployment(**(values | overrides))


def test_policy_rejects_models_that_violate_privacy_and_context() -> None:
    request = RoutingRequest(
        messages=[{"role": "user", "content": "private information"}],
        privacy_tier="confidential",
        max_output_tokens=4096,
    )
    assert eligible_models(
        [
            deployment(id="privacy"),
            deployment(id="context", context_window=10_000, max_output_tokens=1024),
        ],
        request,
    ) == []


def test_policy_applies_capability_budget_and_quality_constraints() -> None:
    request = RoutingRequest(
        messages=[{"role": "user", "content": "hello"}],
        task="coding",
        require_tools=True,
        max_budget_usd=0.01,
        minimum_quality=0.75,
    )
    models = [
        deployment(id="good", task_capabilities=["coding"], supports_tools=True),
        deployment(id="wrong-task", task_capabilities=["summary"], supports_tools=True),
        deployment(id="no-tools", task_capabilities=["coding"]),
        deployment(id="too-expensive", task_capabilities=["coding"], supports_tools=True,
                   output_cost_per_million=100_000),
        deployment(id="low-quality", task_capabilities=["coding"], supports_tools=True,
                   quality_score=0.5),
    ]
    assert [model.id for model in eligible_models(models, request)] == ["good"]


def test_reasoning_ranks_quality_over_cheapest_candidate() -> None:
    request = RoutingRequest(
        messages=[{"role": "user", "content": "reason about this"}]
    )
    cheap = deployment(id="cheap", quality_score=0.70, input_cost_per_million=0.1)
    capable = deployment(id="capable", quality_score=0.99, input_cost_per_million=5)
    ranked = rank_models([cheap, capable], request, "reasoning")
    assert ranked[0].id == "capable"


def test_equal_scores_use_registry_priority_then_stable_id() -> None:
    request = RoutingRequest(messages=[{"role": "user", "content": "hello"}])
    models = [
        deployment(id="z-model", priority=10),
        deployment(id="b-model", priority=1),
        deployment(id="a-model", priority=1),
    ]
    ranked = rank_models(models, request, "balanced")
    assert [model.id for model in ranked] == ["a-model", "b-model", "z-model"]


def test_cost_estimate_accounts_for_input_and_output_tokens() -> None:
    request = RoutingRequest(
        messages=[{"role": "user", "content": "abcdefgh"}], max_output_tokens=4
    )
    model = deployment(input_cost_per_million=1, output_cost_per_million=2)
    assert estimated_cost_usd(model, request) == 0.000011
