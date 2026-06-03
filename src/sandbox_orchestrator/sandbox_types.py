from __future__ import annotations

from dataclasses import dataclass

from sandbox_orchestrator.config import Settings


@dataclass(frozen=True)
class SandboxTypeSpec:
    job_type: str
    image: str
    command: list[str]
    container_port: int
    endpoint_field: str


def sandbox_type_specs(settings: Settings) -> dict[str, SandboxTypeSpec]:
    return {
        "http": SandboxTypeSpec(
            job_type="http",
            image=settings.sandbox_http_image,
            command=[
                "python",
                "-m",
                "http.server",
                str(settings.sandbox_http_port),
                "--bind",
                "0.0.0.0",
            ],
            container_port=settings.sandbox_http_port,
            endpoint_field="url",
        ),
        "browser": SandboxTypeSpec(
            job_type="browser",
            image=settings.sandbox_browser_image,
            command=["/usr/local/bin/browser-entrypoint"],
            container_port=settings.sandbox_browser_cdp_port,
            endpoint_field="cdpUrl",
        ),
    }


def get_sandbox_type_spec(job_type: str, settings: Settings) -> SandboxTypeSpec:
    specs = sandbox_type_specs(settings)
    try:
        return specs[job_type]
    except KeyError as exc:
        supported = ", ".join(sorted(specs))
        raise ValueError(
            f"unsupported job type {job_type!r}; supported types: {supported}"
        ) from exc
