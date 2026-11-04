import logging
import time
from typing import Any

import litellm

from llm_router_agentic.classifier import TaskClassifier
from llm_router_agentic.domain import ModelDeployment, RoutingRequest, RoutingResponse
from llm_router_agentic.policy import eligible_models, estimated_cost_usd, rank_models
from llm_router_agentic.registry import ModelRegistry
from llm_router_agentic.runtime_state import RuntimeState
from llm_router_agentic.telemetry import TelemetryPublisher

logger = logging.getLogger(__name__)


class NoEligibleModelError(Exception):
    pass


class ModelExecutionError(Exception):
    pass


class IntelligentRouter:
    def __init__(
        self,
        registry: ModelRegistry,
        classifier: TaskClassifier,
        runtime_state: RuntimeState,
        telemetry: TelemetryPublisher,
        request_timeout_seconds: float,
    ) -> None:
        self._registry = registry
        self._classifier = classifier
        self._runtime_state = runtime_state
        self._telemetry = telemetry
        self._request_timeout_seconds = request_timeout_seconds

    async def route(self, request: RoutingRequest) -> RoutingResponse:
        tier = await self._classifier.classify(request)
        candidates = rank_models(
            eligible_models(await self._registry.list_models(), request),
            request,
            tier,
        )
        if not candidates:
            raise NoEligibleModelError("No deployment satisfies the request policy")

        start = time.monotonic()
        attempts: list[str] = []
        errors: list[str] = []
        for model in candidates:
            if await self._runtime_state.is_open(model.id):
                continue
            attempts.append(model.id)
            try:
                content, tool_calls = await self._complete(model, request)
                await self._runtime_state.record_success(model.id)
                result = RoutingResponse(
                    model_id=model.id,
                    model_name=model.model_name,
                    tier=tier,
                    content=content,
                    tool_calls=tool_calls,
                    attempts=attempts,
                    estimated_cost_usd=estimated_cost_usd(model, request),
                    latency_ms=round((time.monotonic() - start) * 1000),
                )
                await self._telemetry.publish(
                    {
                        "event": "routing.completed",
                        "tenant_id": request.tenant_id,
                        "task": request.task,
                        "tier": tier,
                        "selected_model_id": model.id,
                        "attempted_model_ids": attempts,
                        "estimated_cost_usd": result.estimated_cost_usd,
                        "latency_ms": result.latency_ms,
                        "status": "success",
                    }
                )
                return result
            except Exception as error:
                logger.warning("Model deployment %s failed", model.id, exc_info=True)
                errors.append(f"{model.id}: {type(error).__name__}")
                await self._runtime_state.record_failure(model.id)

        await self._telemetry.publish(
            {
                "event": "routing.completed",
                "tenant_id": request.tenant_id,
                "task": request.task,
                "tier": tier,
                "attempted_model_ids": attempts,
                "status": "failure",
            }
        )
        detail = "; ".join(errors) if errors else "all eligible deployments have open circuits"
        raise ModelExecutionError(f"No deployment completed the request: {detail}")

    async def _complete(
        self, model: ModelDeployment, request: RoutingRequest
    ) -> tuple[str | None, list[dict[str, Any]]]:
        parameters: dict[str, Any] = {
            "model": model.model_name,
            "messages": [message.model_dump() for message in request.messages],
            "max_tokens": request.max_output_tokens,
            "timeout": self._request_timeout_seconds,
        }
        if request.tools:
            parameters["tools"] = request.tools
        if request.tool_choice is not None:
            parameters["tool_choice"] = request.tool_choice
        response = await litellm.acompletion(**parameters)
        message = response.choices[0].message
        tool_calls = [
            call.model_dump() if hasattr(call, "model_dump") else call
            for call in (getattr(message, "tool_calls", None) or [])
        ]
        content = message.content
        if content is not None and not isinstance(content, str):
            raise ValueError(f"Model {model.id} returned a non-text response")
        if content is None and not tool_calls:
            raise ValueError(f"Model {model.id} returned an empty response")
        return content, tool_calls
