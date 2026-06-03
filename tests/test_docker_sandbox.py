from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.docker_sandbox import DockerSandboxManager
from sandbox_orchestrator.sandbox_types import sandbox_type_specs


def settings():
    return Settings(
        redis_url="redis://localhost:6379/0",
        queue_name="sandbox-jobs",
        sandbox_http_image="python:3.14-alpine",
        sandbox_browser_image="sandbox-browser:local",
        sandbox_http_port=8000,
        sandbox_browser_cdp_port=9222,
        sandbox_public_host="localhost",
        sandbox_idle_timeout_seconds=300,
        sandbox_max_ttl_seconds=3600,
        sandbox_network=None,
        docker_stop_timeout_seconds=10,
        dashboard_host="0.0.0.0",
        dashboard_port=8080,
        sweeper_interval_seconds=15,
    )


class FakeContainer:
    id = "container-1"

    def __init__(self, status="running"):
        self.status = status
        self.removed = False
        self.attrs = {
            "NetworkSettings": {
                "Ports": {"8000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "49153"}]}
            }
        }

    def reload(self):
        return None

    def remove(self, force=False):
        self.removed = True


class FakeContainers:
    def __init__(self, containers):
        self._containers = containers
        self.filters = None

    def list(self, all=False, filters=None):
        self.filters = filters
        return self._containers


class FakeDockerClient:
    def __init__(self, containers):
        self.containers = FakeContainers(containers)


def test_find_active_container_returns_running_container():
    container = FakeContainer(status="running")
    client = FakeDockerClient([container])
    manager = DockerSandboxManager(settings(), docker_client=client)

    assert manager.find_active_container("abc123") is container
    assert client.containers.filters["label"] == [
        "sandbox.managedBy=sandbox-orchestrator",
        "sandbox.jobId=abc123",
    ]


def test_find_active_container_removes_stopped_container():
    container = FakeContainer(status="exited")
    client = FakeDockerClient([container])
    manager = DockerSandboxManager(settings(), docker_client=client)

    assert manager.find_active_container("abc123") is None
    assert container.removed is True


def test_url_for_container_uses_published_port():
    manager = DockerSandboxManager(settings(), docker_client=FakeDockerClient([]))

    assert manager.url_for_container(FakeContainer()) == "http://localhost:49153"


def test_browser_spec_exposes_cdp_endpoint():
    spec = sandbox_type_specs(settings())["browser"]
    container = FakeContainer()
    container.attrs["NetworkSettings"]["Ports"] = {
        "9222/tcp": [{"HostIp": "0.0.0.0", "HostPort": "49154"}]
    }
    manager = DockerSandboxManager(settings(), docker_client=FakeDockerClient([]))

    assert spec.endpoint_field == "cdpUrl"
    assert spec.command == ["/usr/local/bin/browser-entrypoint"]
    assert manager.endpoints_for_container(container, spec) == {
        "cdpUrl": "http://localhost:49154"
    }
