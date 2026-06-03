# Agent Sandbox Orchestrator

`agent-sandbox-orchestrator` is a lightweight sandbox lifecycle platform for AI-agent jobs. It accepts queued jobs, starts isolated Docker sandboxes on demand, exposes their endpoints, tracks system state in Redis, and cleans up sandboxes when they fail or become idle.

## What It Does

- Enqueues jobs such as `{"jobId":"abc123","type":"http"}` through a Python producer.
- Runs a Redis/RQ consumer that starts one Docker container per job.
- Supports typed sandboxes:
  - `http`: starts a simple Python HTTP server and exposes a browser URL.
  - `browser`: starts headless Chrome and exposes a Chrome DevTools Protocol endpoint.
- Provides a dashboard at `http://localhost:8080` to observe active and recent sandboxes.
- Reconciles failures and cleanup through a sweeper process.

## Architecture

```text
producer -> Redis/RQ queue -> consumer -> Docker sandbox containers
                                 |
                                 v
                           Redis state store
                                 |
                 dashboard <----+----> sweeper cleanup
```

Key services:

| Service | Purpose |
| --- | --- |
| `redis` | Queue backend and sandbox state store. |
| `producer` | CLI tool that enqueues sandbox jobs. |
| `consumer` | Worker that starts sandbox containers. |
| `dashboard` | Browser UI and JSON API for observing sandbox state. |
| `sweeper` | Cleanup/reconciliation loop for idle, failed, and orphaned sandboxes. |
| `browser-image` | Local Chrome/CDP sandbox image build helper. |

## Quick Start

Build the application images and the Chrome sandbox image:

```bash
docker compose build
docker compose --profile images build browser-image
```

Start the platform:

```bash
docker compose up redis consumer sweeper dashboard
```

Open the dashboard:

```text
http://localhost:8080
```

Create an HTTP sandbox:

```bash
docker compose run --rm producer --job-id demo-http --type http
```

Create a browser/CDP sandbox:

```bash
docker compose run --rm producer --job-id demo-browser --type browser
```

The dashboard will show each sandbox's job ID, type, status, container ID, endpoint, idle expiry, and failure details.

## Sandbox URLs

HTTP jobs expose a normal URL:

```text
http://localhost:<published-http-port>
```

Browser jobs expose Chrome DevTools Protocol metadata endpoints:

```text
http://localhost:<published-cdp-port>/json/version
http://localhost:<published-cdp-port>/json/list
```

The dashboard displays the current published ports. Ports are assigned dynamically by Docker, so do not hard-code old sandbox URLs.

## Cleanup Model

Sandboxes are cleaned up by the `sweeper` service.

- Idle cleanup is based on `lastSeenAt + SANDBOX_IDLE_TIMEOUT_SECONDS`.
- The dashboard `Observe` action sends heartbeats for a selected sandbox.
- The dashboard `Release` action removes a sandbox immediately.
- `SANDBOX_MAX_TTL_SECONDS` enforces a hard maximum lifetime.
- The sweeper marks missing or unexpectedly exited containers as failed.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string. |
| `QUEUE_NAME` | `sandbox-jobs` | RQ queue name. |
| `SANDBOX_HTTP_IMAGE` | `python:3.14-alpine` | Image used for HTTP sandboxes. |
| `SANDBOX_HTTP_PORT` | `8000` | Container port served by HTTP sandboxes. |
| `SANDBOX_BROWSER_IMAGE` | `sandbox-browser:local` | Image used for browser/CDP sandboxes. |
| `SANDBOX_BROWSER_CDP_PORT` | `9222` | Container port used for Chrome DevTools Protocol. |
| `SANDBOX_PUBLIC_HOST` | `localhost` | Hostname displayed in sandbox endpoints. |
| `SANDBOX_IDLE_TIMEOUT_SECONDS` | `300` | Time after last heartbeat before cleanup. |
| `SANDBOX_MAX_TTL_SECONDS` | `3600` | Hard maximum sandbox lifetime. |
| `SANDBOX_NETWORK` | unset | Optional Docker network for sandbox containers. |
| `SWEEPER_INTERVAL_SECONDS` | `15` | Time between sweeper reconciliation passes. |
| `DASHBOARD_PORT` | `8080` | Dashboard port. |

`SANDBOX_IMAGE` remains supported as a legacy alias for `SANDBOX_HTTP_IMAGE`.

## Development

Install dependencies:

```bash
python3 -m pip install -e ".[dev]"
```

Run tests:

```bash
python3 -m pytest
```

Run one sweeper pass:

```bash
REDIS_URL=redis://localhost:6379/0 python3 -m sandbox_orchestrator.sweeper --once
```

Inspect managed sandbox containers:

```bash
docker ps --filter label=sandbox.managedBy=sandbox-orchestrator
```

Stop the platform:

```bash
docker compose down
```

