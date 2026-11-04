import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response, status
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

from llm_router_agentic.classifier import RulesClassifier, TransformersClassifier
from llm_router_agentic.config import Settings
from llm_router_agentic.domain import ModelDeployment, RoutingRequest, RoutingResponse
from llm_router_agentic.gateway import (
    IntelligentRouter,
    ModelExecutionError,
    NoEligibleModelError,
)
from llm_router_agentic.registry import ModelRegistry
from llm_router_agentic.runtime_state import RuntimeState
from llm_router_agentic.telemetry import TelemetryPublisher

logger = logging.getLogger(__name__)


def _configure_tracing(endpoint: str | None) -> None:
    if not endpoint:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "llm-router-agentic"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        _configure_tracing(configured.otel_exporter_otlp_endpoint)
        registry = ModelRegistry(configured.database_url, configured.models_json)
        await registry.initialize()
        state = RuntimeState(
            configured.redis_url,
            configured.circuit_breaker_failures,
            configured.circuit_breaker_cooldown_seconds,
        )
        telemetry = TelemetryPublisher(
            configured.kafka_bootstrap_servers, configured.kafka_topic
        )
        try:
            await registry.initialize()
            await telemetry.start()
            classifier = (
                TransformersClassifier(configured.classifier_model)
                if configured.classifier_model
                else RulesClassifier()
            )
            application.state.registry = registry
            application.state.runtime_state = state
            application.state.telemetry = telemetry
            application.state.router = IntelligentRouter(
                registry,
                classifier,
                state,
                telemetry,
                configured.request_timeout_seconds,
            )
            yield
        finally:
            await telemetry.close()
            await state.close()
            await registry.close()

    application = FastAPI(
        title="Agentic LLM Router",
        version="0.1.0",
        description="Policy-first LLM, SLM, and JEV routing with LiteLLM failover.",
        lifespan=lifespan,
    )
    FastAPIInstrumentor.instrument_app(application)

    @application.get("/health", tags=["operations"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/v1/models", response_model=list[ModelDeployment], tags=["models"])
    async def list_models(request: Request) -> list[ModelDeployment]:
        return await request.app.state.registry.list_models()

    @application.post(
        "/v1/route",
        response_model=RoutingResponse,
        tags=["routing"],
        responses={422: {"description": "No eligible model"}, 502: {"description": "Model failures"}},
    )
    async def route_request(
        payload: RoutingRequest, request: Request, response: Response
    ) -> RoutingResponse:
        try:
            result = await request.app.state.router.route(payload)
        except NoEligibleModelError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
            ) from error
        except ModelExecutionError as error:
            logger.error("All eligible model deployments failed: %s", error)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error)
            ) from error
        response.headers["X-Model-Deployment"] = result.model_id
        return result

    return application


app = create_app()
