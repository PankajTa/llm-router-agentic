from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROUTER_", env_file=".env", extra="ignore"
    )

    database_url: str = "sqlite+aiosqlite:////tmp/router.db"
    models_json: str = (
        '[{"id":"hosted-fast","provider":"openai","model_name":"openai/gpt-4o-mini",'
        '"task_capabilities":["*"],"modalities":["text"],"context_window":128000,'
        '"max_output_tokens":16384,"quality_score":0.78,"reliability_score":0.99,'
        '"input_cost_per_million":0.15,"output_cost_per_million":0.60,'
        '"allowed_privacy_tiers":["public"],"regions":["*"],"supports_tools":true},'
        '{"id":"hosted-reasoning","provider":"openai","model_name":"openai/gpt-4o",'
        '"task_capabilities":["*"],"modalities":["text"],"context_window":128000,'
        '"max_output_tokens":16384,"quality_score":0.93,"reliability_score":0.98,'
        '"input_cost_per_million":2.50,"output_cost_per_million":10.0,'
        '"allowed_privacy_tiers":["public"],"regions":["*"],"supports_tools":true}]'
    )
    redis_url: str | None = None
    kafka_bootstrap_servers: str | None = None
    kafka_topic: str = "router.telemetry"
    classifier_model: str | None = None
    circuit_breaker_failures: int = 3
    circuit_breaker_cooldown_seconds: int = 30
    request_timeout_seconds: float = 45.0
    otel_exporter_otlp_endpoint: str | None = None
