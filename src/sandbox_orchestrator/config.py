from __future__ import annotations

import os
from dataclasses import dataclass


def _int_from_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < 0:
        raise ValueError(f"{name} must be non-negative")
    return value


@dataclass(frozen=True)
class Settings:
    redis_url: str
    queue_name: str
    sandbox_http_image: str
    sandbox_browser_image: str
    sandbox_http_port: int
    sandbox_browser_cdp_port: int
    sandbox_public_host: str
    sandbox_idle_timeout_seconds: int
    sandbox_max_ttl_seconds: int
    sandbox_network: str | None
    docker_stop_timeout_seconds: int
    dashboard_host: str
    dashboard_port: int
    sweeper_interval_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        network = os.getenv("SANDBOX_NETWORK")
        legacy_sandbox_image = os.getenv("SANDBOX_IMAGE", "python:3.14-alpine")
        return cls(
            redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            queue_name=os.getenv("QUEUE_NAME", "sandbox-jobs"),
            sandbox_http_image=os.getenv("SANDBOX_HTTP_IMAGE", legacy_sandbox_image),
            sandbox_browser_image=os.getenv(
                "SANDBOX_BROWSER_IMAGE", "sandbox-browser:local"
            ),
            sandbox_http_port=_int_from_env("SANDBOX_HTTP_PORT", 8000),
            sandbox_browser_cdp_port=_int_from_env("SANDBOX_BROWSER_CDP_PORT", 9222),
            sandbox_public_host=os.getenv("SANDBOX_PUBLIC_HOST", "localhost"),
            sandbox_idle_timeout_seconds=_int_from_env(
                "SANDBOX_IDLE_TIMEOUT_SECONDS",
                _int_from_env("SANDBOX_TTL_SECONDS", 300),
            ),
            sandbox_max_ttl_seconds=_int_from_env("SANDBOX_MAX_TTL_SECONDS", 3600),
            sandbox_network=network or None,
            docker_stop_timeout_seconds=_int_from_env(
                "DOCKER_STOP_TIMEOUT_SECONDS", 10
            ),
            dashboard_host=os.getenv("DASHBOARD_HOST", "0.0.0.0"),
            dashboard_port=_int_from_env("DASHBOARD_PORT", 8080),
            sweeper_interval_seconds=_int_from_env("SWEEPER_INTERVAL_SECONDS", 15),
        )
