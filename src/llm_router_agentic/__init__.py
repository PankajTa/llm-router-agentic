from llm_router_agentic.api import app, create_app


def main() -> None:
    import uvicorn

    uvicorn.run("llm_router_agentic.api:app", host="0.0.0.0", port=8000)


__all__ = ["app", "create_app", "main"]
