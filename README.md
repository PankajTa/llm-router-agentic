# Agentic LLM Router

A policy-first FastAPI router for agent workflows. It selects a qualified hosted or self-hosted model from a PostgreSQL-backed registry, calls it through LiteLLM's unified API, and performs bounded failover. Deterministic classification is the default; an optional Transformers zero-shot classifier can assign economy, balanced, or reasoning tiers.

## Architecture

```text
Agent applications
        |
LangGraph / custom workflow orchestration
        |
FastAPI intelligent router
  - deterministic rules or optional SLM/JEV-style classifier
  - privacy, region, modality, context, quality, latency and budget eligibility
  - quality/cost/reliability/latency ranking; bounded model failover
        |
LiteLLM gateway             PostgreSQL model registry
        |                           |
Hosted APIs / Bedrock / vLLM       Approved model catalog

Redis: shared circuit-breaker state     Kafka: durable routing events
OpenTelemetry: traces
```

The router owns model selection and provider failover; it does not execute agent tools, embeddings, reranking, or business recovery actions. Enforce business approvals and safety-sensitive actions in the workflow/policy layer. JEV is represented as a classifier interface rather than assuming a particular LiteLLM auto-router API; evaluate classifier accuracy, latency, and cost before enabling it.

## Run locally

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
uv run uvicorn llm_router_agentic.api:app --reload
```

Open `http://localhost:8000/docs` for the API documentation. `GET /health` checks process liveness and `GET /v1/models` lists enabled deployments. The first startup creates the local SQLite registry and seeds it from `ROUTER_MODELS_JSON`.

Set the provider credentials expected by LiteLLM (for example, `OPENAI_API_KEY`) before calling `POST /v1/route`:

```bash
curl -X POST http://localhost:8000/v1/route \
  -H 'Content-Type: application/json' \
  -d '{
    "task": "summarization",
    "messages": [{"role": "user", "content": "Summarize this report..."}],
    "max_output_tokens": 300
  }'
```

The response includes the selected deployment, classifier tier, model attempts, estimated cost, and elapsed time. Pass OpenAI-compatible `tools` and `tool_choice` in the request when the agent workflow needs model tool calls; the router returns those calls for the orchestrator to validate and execute. The estimate uses registry prices and a conservative character/byte-based token estimate; it is for routing/budget screening, not billing. Requests with no qualified deployments receive HTTP 422; failed model attempts receive HTTP 502. Model prompts and completions are not included in telemetry.

## Configuration

Settings use the `ROUTER_` prefix and can be supplied in the environment or a `.env` file. For example:

| Variable | Purpose |
| --- | --- |
| `ROUTER_DATABASE_URL` | Async SQLAlchemy URL; use `postgresql+asyncpg://...` in production. |
| `ROUTER_MODELS_JSON` | JSON array of approved deployments used to seed an empty registry. |
| `ROUTER_REDIS_URL` | Optional shared Redis circuit-breaker state. |
| `ROUTER_KAFKA_BOOTSTRAP_SERVERS` | Optional Kafka brokers for durable routing events. |
| `ROUTER_KAFKA_TOPIC` | Telemetry topic (default `router.telemetry`). |
| `ROUTER_CLASSIFIER_MODEL` | Optional Hugging Face zero-shot classification model; install `.[classifier]`. |
| `ROUTER_CIRCUIT_BREAKER_FAILURES` | Consecutive failures before opening a deployment circuit. |
| `ROUTER_CIRCUIT_BREAKER_COOLDOWN_SECONDS` | Circuit-breaker TTL. |
| `ROUTER_REQUEST_TIMEOUT_SECONDS` | Per-deployment LiteLLM request timeout. |
| `ROUTER_OTEL_EXPORTER_OTLP_ENDPOINT` | Optional OTLP/HTTP trace collector endpoint. |

Each registry entry defines `id`, LiteLLM `model_name`, `provider`, `task_capabilities`, `modalities`, `context_window`, `max_output_tokens`, `quality_score`, optional `quality_by_task`, `reliability_score`, `p95_latency_ms`, per-million input/output costs, `allowed_privacy_tiers`, `regions`, `supports_tools`, and optional `priority` (lower values break score ties first). Provider identifiers and credentials are deployment-specific. LiteLLM supports hosted providers and OpenAI-compatible self-hosted endpoints such as vLLM; configure each model's LiteLLM name and provider endpoint/credentials using LiteLLM's documented environment variables. The bundled example deployments are for demonstration and accept only public data.

For example, registry `model_name` values can use `bedrock/<approved-bedrock-model-id>` for AWS Bedrock or `hosted_vllm/<served-model-name>` for a vLLM endpoint; provide AWS task-role permissions or the appropriate LiteLLM endpoint/key environment variables. Pin approved model versions and verify the exact LiteLLM provider syntax and model identifiers for your deployment.

The service seeds the registry only when it is empty: update `ROUTER_MODELS_JSON` before first startup or manage approved registry rows through your deployment/migration process. Do not expose database credentials or provider keys to clients.

## Local infrastructure

```bash
docker compose up --build
```

Compose runs the API, PostgreSQL, Redis, and a single-node Redpanda Kafka-compatible broker. For a production deployment, configure managed PostgreSQL, Redis, and Kafka, and send OTLP traces to your collector.

## Tests

```bash
uv run pytest
```

The tests exercise eligibility, policy-ranked selection, fallback, circuit breaking, and API behavior without making provider calls.

## Container and AWS ECS

Build and run the container:

```bash
docker build -t llm-router-agentic .
docker run --rm -p 8000:8000 \
  -e OPENAI_API_KEY="$OPENAI_API_KEY" \
  llm-router-agentic
```

`infra/ecs` contains Terraform for an ECS Fargate cluster, VPC, security group, task definition, IAM roles, and service. Create an ECR repository and configure GitLab's OIDC trust/IAM role before running the pipeline. Set GitLab variables `AWS_ROLE_ARN`, `AWS_REGION`, `ECR_REPOSITORY_URI`, `DATABASE_URL_SECRET_ARN`, and `ALLOWED_INGRESS_CIDRS` (CIDRs are required to avoid an unintentionally public endpoint). Create the ECR repository and configure protected GitLab OIDC trust before running the pipeline. Provider keys and Redis credentials can be passed as Terraform variable `provider_api_key_secret_arns` (a map of environment variable names to Secrets Manager ARNs); configure provider credentials with a secret or task-role IAM rather than baking them into the image. Configure Kafka brokers or other non-secrets using `task_environment_variables`, and pass least-privilege Bedrock permissions in `task_policy_arns`. The Terraform workload exposes port 8000 directly for an MVP; place it behind a TLS-terminating load balancer and use private subnets for production.

The ECS Terraform stack requires a reachable PostgreSQL URL, supplied as a Secrets Manager secret. Redis and Kafka are optional and can be configured through task secrets and environment variables when provisioned. The GitLab pipeline stores Terraform state using the GitLab HTTP state backend. The stack does not provision managed database, Redis, Kafka, TLS load balancer, or vLLM/EKS resources.

## Scope and next steps

The MVP provides a persistent registry, deterministic/optional SLM classification, policy filtering, scored routing, bounded failover, circuit breakers, Kafka telemetry, and OpenTelemetry tracing. Before production, add authenticated registry administration, database migrations, tenant quotas, health probes per provider, schema/evidence validation, shadow evaluation, and benchmark-driven quality scores. Use deterministic controls and human approval for financial, security, or Saga-compensation actions.
