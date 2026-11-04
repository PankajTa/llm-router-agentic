from llm_router_agentic.domain import ModelDeployment, RoutingRequest


def estimated_cost_usd(model: ModelDeployment, request: RoutingRequest) -> float:
    input_cost = request.input_tokens_estimate * model.input_cost_per_million
    output_cost = request.max_output_tokens * model.output_cost_per_million
    return (input_cost + output_cost) / 1_000_000


def eligible_models(
    models: list[ModelDeployment], request: RoutingRequest
) -> list[ModelDeployment]:
    eligible: list[ModelDeployment] = []
    for model in models:
        quality = model.quality_by_task.get(request.task, model.quality_score)
        if not model.enabled:
            continue
        if "*" not in model.task_capabilities and request.task not in model.task_capabilities:
            continue
        if not set(request.modalities).issubset(model.modalities):
            continue
        if (request.require_tools or request.tools) and not model.supports_tools:
            continue
        if request.input_tokens_estimate > model.context_window:
            continue
        if request.max_output_tokens > model.max_output_tokens:
            continue
        if quality < request.minimum_quality:
            continue
        if request.privacy_tier not in model.allowed_privacy_tiers:
            continue
        if request.region and "*" not in model.regions and request.region not in model.regions:
            continue
        if request.max_latency_ms and model.p95_latency_ms > request.max_latency_ms:
            continue
        if (
            request.max_budget_usd is not None
            and estimated_cost_usd(model, request) > request.max_budget_usd
        ):
            continue
        eligible.append(model)
    return eligible


def rank_models(
    models: list[ModelDeployment], request: RoutingRequest, tier: str
) -> list[ModelDeployment]:
    if not models:
        return []
    max_cost = max(
        (estimated_cost_usd(model, request) for model in models), default=0
    )
    min_latency = min(model.p95_latency_ms for model in models)

    def score(model: ModelDeployment) -> float:
        quality = model.quality_by_task.get(request.task, model.quality_score)
        cost = estimated_cost_usd(model, request)
        cost_score = 1 - cost / max_cost if max_cost else 1.0
        latency_score = min_latency / model.p95_latency_ms
        if tier == "economy":
            weights = (0.25, 0.55, 0.15, 0.05)
        elif tier == "reasoning":
            weights = (0.60, 0.10, 0.20, 0.10)
        else:
            weights = (0.40, 0.30, 0.20, 0.10)
        return (
            weights[0] * quality
            + weights[1] * cost_score
            + weights[2] * model.reliability_score
            + weights[3] * latency_score
        )

    return sorted(
        models,
        key=lambda model: (-score(model), model.priority, model.id),
    )
