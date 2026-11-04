import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ModelDeployment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100)
    provider: str = Field(min_length=1, max_length=80)
    model_name: str = Field(min_length=1, max_length=200)
    task_capabilities: list[str] = Field(default_factory=lambda: ["*"])
    modalities: list[str] = Field(default_factory=lambda: ["text"])
    context_window: int = Field(gt=0)
    max_output_tokens: int = Field(default=4096, gt=0)
    quality_score: float = Field(default=0.8, ge=0, le=1)
    quality_by_task: dict[str, float] = Field(default_factory=dict)
    reliability_score: float = Field(default=0.99, ge=0, le=1)
    p95_latency_ms: int = Field(default=1000, gt=0)
    input_cost_per_million: float = Field(default=0, ge=0)
    output_cost_per_million: float = Field(default=0, ge=0)
    allowed_privacy_tiers: list[str] = Field(default_factory=lambda: ["public"])
    regions: list[str] = Field(default_factory=lambda: ["*"])
    supports_tools: bool = False
    enabled: bool = True
    priority: int = Field(default=100, ge=0)

    @field_validator("quality_by_task")
    @classmethod
    def validate_task_quality(cls, values: dict[str, float]) -> dict[str, float]:
        if any(not 0 <= score <= 1 for score in values.values()):
            raise ValueError("Task quality scores must be between 0 and 1")
        return values


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class RoutingRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    task: str = Field(default="general", min_length=1, max_length=80)
    tier: Literal["economy", "balanced", "reasoning"] | None = None
    tenant_id: str = Field(default="default", min_length=1, max_length=100)
    region: str | None = None
    privacy_tier: str = "public"
    modalities: list[str] = Field(default_factory=lambda: ["text"])
    require_tools: bool = False
    tools: list[dict[str, Any]] = Field(default_factory=list)
    tool_choice: str | dict[str, Any] | None = None
    max_output_tokens: int = Field(default=1024, gt=0)
    max_budget_usd: float | None = Field(default=None, gt=0)
    minimum_quality: float = Field(default=0, ge=0, le=1)
    max_latency_ms: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_text_modality(self) -> "RoutingRequest":
        if not self.modalities:
            raise ValueError("At least one modality is required")
        return self

    @property
    def input_tokens_estimate(self) -> int:
        prompt_bytes = sum(len(message.content.encode("utf-8")) for message in self.messages)
        return max(1, math.ceil(prompt_bytes / 3))


class RoutingResponse(BaseModel):
    model_id: str
    model_name: str
    tier: Literal["economy", "balanced", "reasoning"]
    content: str | None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    attempts: list[str]
    estimated_cost_usd: float
    latency_ms: int
