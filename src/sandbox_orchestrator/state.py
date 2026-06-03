from __future__ import annotations

from datetime import UTC, datetime, timedelta
from collections.abc import Iterable
from typing import Any

from redis import Redis


JOBS_INDEX_KEY = "sandbox:jobs"


def job_state_key(job_id: str) -> str:
    return f"sandbox:jobs:{job_id}"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _decode(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def _decode_mapping(mapping: dict[Any, Any]) -> dict[str, str]:
    return {_decode(key): _decode(value) for key, value in mapping.items()}


def set_job_state(
    redis_conn: Redis,
    job_id: str,
    status: str,
    clear_fields: Iterable[str] | None = None,
    **fields: Any,
) -> None:
    now = utc_now_iso()
    mapping = {
        "jobId": job_id,
        "status": status,
        "updatedAt": now,
    }
    if not redis_conn.hexists(job_state_key(job_id), "createdAt"):
        mapping["createdAt"] = now
    for key, value in fields.items():
        if value is None:
            continue
        mapping[key] = str(value)

    pipe = redis_conn.pipeline()
    pipe.sadd(JOBS_INDEX_KEY, job_id)
    if clear_fields:
        pipe.hdel(job_state_key(job_id), *clear_fields)
    pipe.hset(job_state_key(job_id), mapping=mapping)
    pipe.execute()


def get_job_state(redis_conn: Redis, job_id: str) -> dict[str, str] | None:
    state = redis_conn.hgetall(job_state_key(job_id))
    if not state:
        return None
    return _decode_mapping(state)


def list_job_states(redis_conn: Redis) -> list[dict[str, str]]:
    job_ids = sorted(_decode(job_id) for job_id in redis_conn.smembers(JOBS_INDEX_KEY))
    states = [
        state
        for job_id in job_ids
        if (state := get_job_state(redis_conn, job_id)) is not None
    ]
    return sorted(states, key=lambda item: item.get("createdAt", ""), reverse=True)


def touch_job(
    redis_conn: Redis,
    job_id: str,
    idle_timeout_seconds: int,
) -> dict[str, str] | None:
    state = get_job_state(redis_conn, job_id)
    if state is None or state.get("status") != "running":
        return state

    now = datetime.now(UTC)
    max_expires_at = parse_iso_datetime(state.get("maxExpiresAt"))
    idle_expires_at = now
    if max_expires_at is not None:
        idle_expires_at = min(
            now.replace(microsecond=0) + timedelta(seconds=idle_timeout_seconds),
            max_expires_at,
        )
    else:
        idle_expires_at = now.replace(microsecond=0) + timedelta(
            seconds=idle_timeout_seconds
        )

    set_job_state(
        redis_conn,
        job_id,
        "running",
        lastSeenAt=now.isoformat(),
        idleExpiresAt=idle_expires_at.isoformat(),
    )
    return get_job_state(redis_conn, job_id)
