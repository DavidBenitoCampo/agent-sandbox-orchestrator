from __future__ import annotations

from redis import Redis
from rq import Queue

from sandbox_orchestrator.config import Settings


def redis_connection(settings: Settings) -> Redis:
    return Redis.from_url(settings.redis_url)


def job_queue(settings: Settings, redis_conn: Redis | None = None) -> Queue:
    return Queue(settings.queue_name, connection=redis_conn or redis_connection(settings))

