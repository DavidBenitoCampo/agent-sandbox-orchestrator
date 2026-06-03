from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.docker_sandbox import DockerSandboxManager
from sandbox_orchestrator.jobs import (
    ensure_supported_job_type,
    validate_job_payload,
)
from sandbox_orchestrator.queueing import redis_connection
from sandbox_orchestrator.sandbox_types import sandbox_type_specs
from sandbox_orchestrator.state import set_job_state


LOGGER = logging.getLogger(__name__)


def process_job(payload: dict[str, str]) -> dict[str, str]:
    settings = Settings.from_env()
    redis_conn = redis_connection(settings)
    job = validate_job_payload(payload)

    LOGGER.info("picked job jobId=%s type=%s", job.job_id, job.job_type)
    set_job_state(redis_conn, job.job_id, "dequeued", type=job.job_type)

    try:
        specs = sandbox_type_specs(settings)
        ensure_supported_job_type(job, set(specs))
        spec = specs[job.job_type]
        sandbox = DockerSandboxManager(settings).start_sandbox(job.job_id, spec)
        now = datetime.now(UTC)
        idle_expires_at = now + timedelta(
            seconds=settings.sandbox_idle_timeout_seconds
        )
        max_expires_at = now + timedelta(seconds=settings.sandbox_max_ttl_seconds)
        set_job_state(
            redis_conn,
            job.job_id,
            "running",
            clear_fields=["error", "cleanupReason", "expiresAt", "url", "cdpUrl"],
            type=job.job_type,
            containerId=sandbox.container_id,
            lastSeenAt=now.isoformat(),
            idleExpiresAt=min(idle_expires_at, max_expires_at).isoformat(),
            maxExpiresAt=max_expires_at.isoformat(),
            **sandbox.endpoints,
        )
        LOGGER.info(
            "started sandbox jobId=%s type=%s container=%s endpoints=%s",
            job.job_id,
            job.job_type,
            sandbox.container_id,
            sandbox.endpoints,
        )
        return {
            "jobId": job.job_id,
            "type": job.job_type,
            "containerId": sandbox.container_id,
            **sandbox.endpoints,
        }
    except Exception as exc:
        set_job_state(redis_conn, job.job_id, "failed", type=job.job_type, error=str(exc))
        LOGGER.exception("failed job jobId=%s type=%s", job.job_id, job.job_type)
        raise


def cleanup_sandbox(job_id: str, container_id: str) -> None:
    settings = Settings.from_env()
    redis_conn = redis_connection(settings)

    DockerSandboxManager(settings).cleanup_sandbox(job_id, container_id)
    set_job_state(
        redis_conn,
        job_id,
        "completed",
        containerId=container_id,
        cleanupReason="scheduled_cleanup",
    )
    LOGGER.info("removed sandbox jobId=%s container=%s", job_id, container_id)
