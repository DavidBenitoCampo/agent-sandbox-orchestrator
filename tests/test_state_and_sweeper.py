from datetime import UTC, datetime, timedelta

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.docker_sandbox import JOB_ID_LABEL, MANAGED_BY_LABEL, MANAGED_BY_VALUE
from sandbox_orchestrator.state import get_job_state, list_job_states, set_job_state, touch_job
from sandbox_orchestrator.sweeper import sweep_once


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


class FakeRedis:
    def __init__(self):
        self.hashes = {}
        self.sets = {}

    def pipeline(self):
        return self

    def execute(self):
        return None

    def sadd(self, key, value):
        self.sets.setdefault(key, set()).add(value)

    def smembers(self, key):
        return self.sets.get(key, set())

    def hset(self, key, mapping=None):
        self.hashes.setdefault(key, {}).update(mapping)

    def hdel(self, key, *fields):
        for field in fields:
            self.hashes.setdefault(key, {}).pop(field, None)

    def hgetall(self, key):
        return self.hashes.get(key, {})

    def hexists(self, key, field):
        return field in self.hashes.get(key, {})


class FakeContainer:
    def __init__(self, container_id, job_id, status="running"):
        self.id = container_id
        self.status = status
        self.attrs = {
            "Config": {
                "Labels": {
                    MANAGED_BY_LABEL: MANAGED_BY_VALUE,
                    JOB_ID_LABEL: job_id,
                }
            }
        }
        self.reloaded = False

    def reload(self):
        self.reloaded = True


class FakeManager:
    def __init__(self, containers):
        self.containers = {container.id: container for container in containers}
        self.cleaned = []

    def list_managed_containers(self):
        return list(self.containers.values())

    def get_container(self, container_id):
        return self.containers.get(container_id)

    def cleanup_sandbox(self, job_id, container_id):
        self.cleaned.append((job_id, container_id))
        self.containers.pop(container_id, None)


def test_state_index_and_touch_job():
    redis_conn = FakeRedis()
    set_job_state(redis_conn, "abc123", "running", type="http", containerId="c1")

    state = touch_job(redis_conn, "abc123", idle_timeout_seconds=60)

    assert get_job_state(redis_conn, "abc123")["status"] == "running"
    assert state["lastSeenAt"]
    assert state["idleExpiresAt"]
    assert [item["jobId"] for item in list_job_states(redis_conn)] == ["abc123"]


def test_sweeper_removes_idle_sandbox():
    redis_conn = FakeRedis()
    now = datetime.now(UTC)
    set_job_state(
        redis_conn,
        "abc123",
        "running",
        type="http",
        containerId="c1",
        idleExpiresAt=(now - timedelta(seconds=1)).isoformat(),
        maxExpiresAt=(now + timedelta(minutes=10)).isoformat(),
    )
    manager = FakeManager([FakeContainer("c1", "abc123")])

    stats = sweep_once(settings(), redis_conn=redis_conn, manager=manager)

    assert stats["expired"] == 1
    assert manager.cleaned == [("abc123", "c1")]
    state = get_job_state(redis_conn, "abc123")
    assert state["status"] == "completed"
    assert state["cleanupReason"] == "idle_timeout"


def test_sweeper_marks_missing_container_failed():
    redis_conn = FakeRedis()
    set_job_state(
        redis_conn,
        "abc123",
        "running",
        type="http",
        containerId="missing",
    )

    stats = sweep_once(settings(), redis_conn=redis_conn, manager=FakeManager([]))

    assert stats["failed"] == 1
    state = get_job_state(redis_conn, "abc123")
    assert state["status"] == "failed"
    assert state["error"] == "container missing"
