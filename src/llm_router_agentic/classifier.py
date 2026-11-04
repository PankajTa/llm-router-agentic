import asyncio
import logging
from typing import Protocol

from llm_router_agentic.domain import RoutingRequest

logger = logging.getLogger(__name__)


class TaskClassifier(Protocol):
    async def classify(self, request: RoutingRequest) -> str: ...


class RulesClassifier:
    _reasoning_terms = ("analyze", "compare", "design", "diagnose", "plan", "reason")
    _code_terms = ("code", "debug", "implement", "program", "test")

    async def classify(self, request: RoutingRequest) -> str:
        if request.tier:
            return request.tier
        text = " ".join(message.content for message in request.messages).lower()
        if request.task in {"reasoning", "incident_analysis", "planning"} or any(
            term in text for term in self._reasoning_terms
        ):
            return "reasoning"
        if request.task in {"coding", "code"} or any(
            term in text for term in self._code_terms
        ):
            return "balanced"
        return "economy"


class TransformersClassifier(RulesClassifier):
    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._pipeline = None

    def _classify_sync(self, text: str) -> dict:
        if self._pipeline is None:
            try:
                from transformers import pipeline
            except ImportError as error:
                raise RuntimeError(
                    "Install the 'classifier' extra to enable the Transformers classifier"
                ) from error
            self._pipeline = pipeline("zero-shot-classification", model=self._model_name)
        return self._pipeline(
            text,
            candidate_labels=["economy", "balanced", "reasoning"],
        )

    async def classify(self, request: RoutingRequest) -> str:
        if request.tier:
            return request.tier
        text = " ".join(message.content for message in request.messages)
        try:
            result = await asyncio.to_thread(self._classify_sync, text)
        except Exception:
            logger.exception("Transformers classification failed; using deterministic rules")
            return await super().classify(request)
        label = result["labels"][0]
        if label not in {"economy", "balanced", "reasoning"}:
            raise ValueError(f"Classifier returned unsupported routing tier: {label}")
        return label
