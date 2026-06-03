from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass

import docker
from docker.errors import ImageNotFound, NotFound
from docker.models.containers import Container

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.sandbox_types import SandboxTypeSpec


LOGGER = logging.getLogger(__name__)

MANAGED_BY_LABEL = "sandbox.managedBy"
MANAGED_BY_VALUE = "sandbox-orchestrator"
JOB_ID_LABEL = "sandbox.jobId"
JOB_TYPE_LABEL = "sandbox.type"

ACTIVE_STATUSES = {"created", "running", "restarting"}


@dataclass(frozen=True)
class Sandbox:
    job_id: str
    job_type: str
    container_id: str
    endpoints: dict[str, str]


class DockerSandboxManager:
    def __init__(self, settings: Settings, docker_client=None) -> None:
        self.settings = settings
        self.client = docker_client or docker.from_env()

    def start_sandbox(self, job_id: str, spec: SandboxTypeSpec) -> Sandbox:
        existing = self.find_active_container(job_id)
        if existing is not None:
            return Sandbox(
                job_id=job_id,
                job_type=spec.job_type,
                container_id=existing.id,
                endpoints=self.endpoints_for_container(existing, spec),
            )

        container = self._run_container(job_id, spec)
        try:
            endpoints = self.endpoints_for_container(container, spec)
        except Exception:
            self._remove_container(container)
            raise

        return Sandbox(
            job_id=job_id,
            job_type=spec.job_type,
            container_id=container.id,
            endpoints=endpoints,
        )

    def cleanup_sandbox(self, job_id: str, container_id: str) -> None:
        try:
            container = self.client.containers.get(container_id)
        except NotFound:
            LOGGER.info("sandbox already removed jobId=%s container=%s", job_id, container_id)
            return

        container.reload()
        if container.status in ACTIVE_STATUSES:
            container.stop(timeout=self.settings.docker_stop_timeout_seconds)
        self._remove_container(container)

    def find_active_container(self, job_id: str) -> Container | None:
        containers = self.client.containers.list(
            all=True,
            filters={
                "label": [
                    f"{MANAGED_BY_LABEL}={MANAGED_BY_VALUE}",
                    f"{JOB_ID_LABEL}={job_id}",
                ]
            },
        )
        for container in containers:
            if container.status in ACTIVE_STATUSES:
                return container
            self._remove_container(container)
        return None

    def list_managed_containers(self) -> list[Container]:
        return self.client.containers.list(
            all=True, filters={"label": f"{MANAGED_BY_LABEL}={MANAGED_BY_VALUE}"}
        )

    def get_container(self, container_id: str) -> Container | None:
        try:
            return self.client.containers.get(container_id)
        except NotFound:
            return None

    def endpoints_for_container(
        self, container: Container, spec: SandboxTypeSpec
    ) -> dict[str, str]:
        port = self._published_host_port(container, spec.container_port)
        return {spec.endpoint_field: f"http://{self.settings.sandbox_public_host}:{port}"}

    def url_for_container(self, container: Container) -> str:
        port = self._published_host_port(container, self.settings.sandbox_http_port)
        return f"http://{self.settings.sandbox_public_host}:{port}"

    def _run_container(self, job_id: str, spec: SandboxTypeSpec) -> Container:
        kwargs = {
            "image": spec.image,
            "command": spec.command,
            "detach": True,
            "labels": {
                MANAGED_BY_LABEL: MANAGED_BY_VALUE,
                JOB_ID_LABEL: job_id,
                JOB_TYPE_LABEL: spec.job_type,
            },
            "name": self._container_name(job_id),
            "ports": {f"{spec.container_port}/tcp": None},
            "environment": {"JOB_ID": job_id, "JOB_TYPE": spec.job_type},
        }
        if self.settings.sandbox_network:
            kwargs["network"] = self.settings.sandbox_network

        try:
            return self.client.containers.run(**kwargs)
        except ImageNotFound:
            LOGGER.info("pulling sandbox image image=%s", spec.image)
            self.client.images.pull(spec.image)
            return self.client.containers.run(**kwargs)

    def _published_host_port(self, container: Container, container_port: int) -> str:
        port_key = f"{container_port}/tcp"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            container.reload()
            ports = container.attrs.get("NetworkSettings", {}).get("Ports", {})
            bindings = ports.get(port_key)
            if bindings:
                return bindings[0]["HostPort"]
            time.sleep(0.2)
        raise RuntimeError(
            f"container {container.id} has no published port for {port_key}"
        )

    def _remove_container(self, container: Container) -> None:
        try:
            container.remove(force=True)
        except NotFound:
            return

    def _container_name(self, job_id: str) -> str:
        safe_job_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", job_id).strip("-")
        safe_job_id = safe_job_id[:48] or "job"
        return f"sandbox-{safe_job_id}-{uuid.uuid4().hex[:8]}"
