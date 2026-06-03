from __future__ import annotations

import argparse
import logging

from rq import Worker

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.logging import configure_logging
from sandbox_orchestrator.queueing import job_queue, redis_connection


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(description="Consume sandbox jobs")


def main() -> None:
    configure_logging()
    build_parser().parse_args()

    settings = Settings.from_env()
    redis_conn = redis_connection(settings)
    queue = job_queue(settings, redis_conn)
    worker = Worker([queue], connection=redis_conn)

    LOGGER.info("consumer started queue=%s redis=%s", settings.queue_name, settings.redis_url)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
