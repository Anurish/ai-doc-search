import json
from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache
def get_queue_client() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
    )


def enqueue_document(document_id: str) -> None:
    get_queue_client().lpush(
        get_settings().document_queue_name,
        json.dumps({"document_id": document_id, "attempt": 1}),
    )


def dequeue_document(timeout_seconds: int = 5) -> dict[str, object] | None:
    result = get_queue_client().brpop(
        get_settings().document_queue_name,
        timeout=timeout_seconds,
    )
    if result is None:
        return None
    _, payload = result
    return json.loads(payload)


def requeue_document(document_id: str, attempt: int) -> None:
    get_queue_client().lpush(
        get_settings().document_queue_name,
        json.dumps({"document_id": document_id, "attempt": attempt}),
    )
