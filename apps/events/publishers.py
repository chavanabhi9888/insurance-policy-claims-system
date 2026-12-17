import json
from functools import lru_cache
from typing import ClassVar

from django.conf import settings


class KafkaPublisher:
    def __init__(self, servers):
        from kafka import KafkaProducer

        self.producer = KafkaProducer(
            bootstrap_servers=servers,
            acks="all",
            retries=3,
            max_block_ms=5000,
            key_serializer=str.encode,
            value_serializer=lambda value: json.dumps(value).encode(),
        )

    def publish(self, topic: str, key: str, value: dict) -> None:
        self.producer.send(topic, key=key, value=value).get(timeout=10)  # wait for the broker ack


class InMemoryPublisher:
    published: ClassVar[list[tuple[str, str, dict]]] = []

    def publish(self, topic: str, key: str, value: dict) -> None:
        self.published.append((topic, key, value))


@lru_cache(maxsize=1)
def _kafka(servers: tuple) -> KafkaPublisher:
    return KafkaPublisher(list(servers))


def get_publisher():
    if settings.EVENT_PUBLISHER == "kafka":
        return _kafka(tuple(settings.KAFKA_BOOTSTRAP_SERVERS))
    return InMemoryPublisher()
