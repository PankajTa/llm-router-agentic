import json
from pydantic import ValidationError
from sqlalchemy import Boolean, Float, Integer, JSON, String, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from llm_router_agentic.domain import ModelDeployment

class Base(DeclarativeBase):
    pass


class ModelRecord(Base):
    __tablename__ = "model_deployments"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    task_capabilities: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    modalities: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False)
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False)
    quality_by_task: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_cost_per_million: Mapped[float] = mapped_column(Float, nullable=False)
    output_cost_per_million: Mapped[float] = mapped_column(Float, nullable=False)
    allowed_privacy_tiers: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    regions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    supports_tools: Mapped[bool] = mapped_column(Boolean, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)

    def to_deployment(self) -> ModelDeployment:
        return ModelDeployment.model_validate(
            {column.name: getattr(self, column.name) for column in self.__table__.columns}
        )


class ModelRegistry:
    def __init__(self, database_url: str, models_json: str) -> None:
        self._engine = create_async_engine(database_url, pool_pre_ping=True)
        self._sessions = async_sessionmaker(self._engine, expire_on_commit=False)
        self._models_json = models_json

    async def initialize(self) -> None:
        async with self._engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await self._seed_if_empty()

    async def _seed_if_empty(self) -> None:
        try:
            configured = json.loads(self._models_json)
        except (json.JSONDecodeError, TypeError, ValidationError) as error:
            raise ValueError(f"ROUTER_MODELS_JSON is invalid: {error}") from error
        if not isinstance(configured, list):
            raise ValueError("ROUTER_MODELS_JSON must be a JSON array")
        try:
            deployments = [ModelDeployment.model_validate(item) for item in configured]
        except ValidationError as error:
            raise ValueError(f"ROUTER_MODELS_JSON has an invalid model: {error}") from error
        if len({deployment.id for deployment in deployments}) != len(deployments):
            raise ValueError("ROUTER_MODELS_JSON contains duplicate deployment ids")
        async with self._sessions() as session:
            existing = await session.scalar(select(ModelRecord.id).limit(1))
            if existing is not None:
                return
            session.add_all(
                [ModelRecord(**deployment.model_dump()) for deployment in deployments]
            )
            await session.commit()

    async def list_models(self) -> list[ModelDeployment]:
        async with self._sessions() as session:
            records = await session.scalars(
                select(ModelRecord).where(ModelRecord.enabled.is_(True))
            )
            return [record.to_deployment() for record in records]

    async def close(self) -> None:
        await self._engine.dispose()
