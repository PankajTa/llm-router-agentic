import asyncio

import pytest

from llm_router_agentic.runtime_state import RuntimeState


@pytest.mark.asyncio
async def test_local_circuit_breaker_opens_and_recovers_after_cooldown() -> None:
    state = RuntimeState(
        redis_url=None,
        failure_threshold=2,
        cooldown_seconds=0.02,
    )
    await state.record_failure("deployment")
    assert not await state.is_open("deployment")
    await state.record_failure("deployment")
    assert await state.is_open("deployment")
    await asyncio.sleep(0.03)
    assert not await state.is_open("deployment")
