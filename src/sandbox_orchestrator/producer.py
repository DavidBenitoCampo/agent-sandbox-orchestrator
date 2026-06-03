from __future__ import annotations

import argparse
import json
import logging
import uuid

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.jobs import validate_job_payload
from sandbox_orchestrator.logging import configure_logging
from sandbox_orchestrator.queueing import job_queue, redis_connection
from sandbox_orchestrator.state import set_job_state


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enqueue sandbox jobs")
    parser.add_argument("--job-id", help="Job identifier. Generated when omitted.")
    parser.add_argument("--type", default="http", help="Job type to enqueue.")
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of jobs to enqueue. Generated IDs are used for count > 1.",
    )
    return parser


def make_payload(job_id: str | None, job_type: str, index: int, count: int) -> dict[str, str]:
    if job_id and count == 1:
        effective_job_id = job_id
    elif job_id:
        effective_job_id = f"{job_id}-{index + 1}"
    else:
        effective_job_id = uuid.uuid4().hex[:12]
    return {"jobId": effective_job_id, "type": job_type}


def main() -> None:
    configure_logging()
    args = build_parser().parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    settings = Settings.from_env()
    redis_conn = redis_connection(settings)
    queue = job_queue(settings, redis_conn)

    for index in range(args.count):
        payload = make_payload(args.job_id, args.type, index, args.count)
        job = validate_job_payload(payload)
        rq_job = queue.enqueue(
            "sandbox_orchestrator.tasks.process_job",
            job.payload,
            failure_ttl=86400,
            result_ttl=86400,
        )
        set_job_state(
            redis_conn,
            job.job_id,
            "queued",
            clear_fields=[
                "containerId",
                "url",
                "cdpUrl",
                "lastSeenAt",
                "idleExpiresAt",
                "maxExpiresAt",
                "expiresAt",
                "error",
                "cleanupReason",
            ],
            type=job.job_type,
            rqJobId=rq_job.id,
        )
        LOGGER.info("enqueued job payload=%s rqJobId=%s", json.dumps(job.payload), rq_job.id)


if __name__ == "__main__":
    main()
