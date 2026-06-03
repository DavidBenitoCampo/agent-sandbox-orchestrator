from __future__ import annotations

import argparse
import logging
import time
from datetime import UTC, datetime

from docker.models.containers import Container

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.docker_sandbox import (
    ACTIVE_STATUSES,
    JOB_ID_LABEL,
    DockerSandboxManager,
)
from sandbox_orchestrator.logging import configure_logging
from sandbox_orchestrator.queueing import redis_connection
from sandbox_orchestrator.state import (
    get_job_state,
    list_job_states,
    parse_iso_datetime,
    set_job_state,
)


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sweep expired and failed sandboxes")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one reconciliation pass and exit.",
    )
    return parser


def release_sandbox(
    job_id: str,
    reason: str = "explicit_release",
    settings: Settings | None = None,
    redis_conn=None,
    manager: DockerSandboxManager | None = None,
) -> dict[str, str] | None:
    settings = settings or Settings.from_env()
    redis_conn = redis_conn or redis_connection(settings)
    manager = manager or DockerSandboxManager(settings)

    state = get_job_state(redis_conn, job_id)
    if state is None:
        return None

    container_id = state.get("containerId")
    if container_id:
        manager.cleanup_sandbox(job_id, container_id)
    set_job_state(
        redis_conn,
        job_id,
        "released" if reason == "explicit_release" else "completed",
        cleanupReason=reason,
        containerId=container_id,
    )
    LOGGER.info("released sandbox jobId=%s reason=%s container=%s", job_id, reason, container_id)
    return get_job_state(redis_conn, job_id)


def sweep_once(
    settings: Settings | None = None,
    redis_conn=None,
    manager: DockerSandboxManager | None = None,
) -> dict[str, int]:
    settings = settings or Settings.from_env()
    redis_conn = redis_conn or redis_connection(settings)
    manager = manager or DockerSandboxManager(settings)
    now = datetime.now(UTC)
    stats = {
        "checked": 0,
        "expired": 0,
        "failed": 0,
        "orphansRemoved": 0,
    }

    managed_containers = manager.list_managed_containers()
    containers_by_id = {container.id: container for container in managed_containers}
    states = list_job_states(redis_conn)
    states_by_job_id = {state["jobId"]: state for state in states}

    for state in states:
        if state.get("status") != "running":
            continue

        stats["checked"] += 1
        job_id = state["jobId"]
        container_id = state.get("containerId")
        if not container_id:
            set_job_state(redis_conn, job_id, "failed", error="missing containerId")
            stats["failed"] += 1
            continue

        container = containers_by_id.get(container_id) or manager.get_container(container_id)
        if container is None:
            set_job_state(
                redis_conn,
                job_id,
                "failed",
                containerId=container_id,
                error="container missing",
            )
            stats["failed"] += 1
            continue

        container.reload()
        if container.status not in ACTIVE_STATUSES:
            manager.cleanup_sandbox(job_id, container_id)
            set_job_state(
                redis_conn,
                job_id,
                "failed",
                containerId=container_id,
                error=f"container exited with status {container.status}",
                cleanupReason="container_exit",
            )
            stats["failed"] += 1
            continue

        reason = _expiry_reason(state, now)
        if reason:
            release_sandbox(
                job_id,
                reason=reason,
                settings=settings,
                redis_conn=redis_conn,
                manager=manager,
            )
            stats["expired"] += 1

    for container in managed_containers:
        labels = _container_labels(container)
        job_id = labels.get(JOB_ID_LABEL)
        if not job_id:
            continue
        state = states_by_job_id.get(job_id)
        if state is None or state.get("status") != "running":
            manager.cleanup_sandbox(job_id, container.id)
            stats["orphansRemoved"] += 1

    return stats


def _expiry_reason(state: dict[str, str], now: datetime) -> str | None:
    max_expires_at = parse_iso_datetime(state.get("maxExpiresAt"))
    if max_expires_at is not None and max_expires_at <= now:
        return "max_ttl"

    idle_expires_at = parse_iso_datetime(state.get("idleExpiresAt"))
    if idle_expires_at is not None and idle_expires_at <= now:
        return "idle_timeout"

    return None


def _container_labels(container: Container) -> dict[str, str]:
    labels = container.attrs.get("Config", {}).get("Labels") or {}
    return {str(key): str(value) for key, value in labels.items()}


def main() -> None:
    configure_logging()
    args = build_parser().parse_args()
    settings = Settings.from_env()

    while True:
        stats = sweep_once(settings=settings)
        LOGGER.info("sweeper pass stats=%s", stats)
        if args.once:
            return
        time.sleep(settings.sweeper_interval_seconds)


if __name__ == "__main__":
    main()

