import json
import logging
from typing import Any

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaError

logger = logging.getLogger(__name__)


class TelemetryPublisher:
    def __init__(self, bootstrap_servers: str | None, topic: str) -> None:
        self._producer = (
            AIOKafkaProducer(bootstrap_servers=bootstrap_servers)
            if bootstrap_servers
            else None
        )
        self._topic = topic
        self._started = False

    async def start(self) -> None:
        if self._producer is not None:
            await self._producer.start()
            self._started = True

    async def publish(self, event: dict[str, Any]) -> None:
        if self._producer is None:
            return
        try:
            await self._producer.send_and_wait(
                self._topic, json.dumps(event, separators=(",", ":")).encode()
            )
        except (KafkaError, OSError):
            logger.exception("Failed to publish durable routing telemetry")

    async def close(self) -> None:
        if self._producer is not None and self._started:
            await self._producer.stop()
