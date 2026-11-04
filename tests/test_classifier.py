import pytest

from llm_router_agentic.classifier import RulesClassifier
from llm_router_agentic.domain import RoutingRequest


@pytest.mark.parametrize(
    ("task", "text", "expected"),
    [
        ("general", "Hello there", "economy"),
        ("coding", "Write a function", "balanced"),
        ("general", "Analyze this incident and plan a recovery", "reasoning"),
    ],
)
async def test_rules_classifier_assigns_routing_tiers(task, text, expected) -> None:
    request = RoutingRequest(messages=[{"role": "user", "content": text}], task=task)
    assert await RulesClassifier().classify(request) == expected
