from __future__ import annotations

import argparse
import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from sandbox_orchestrator.config import Settings
from sandbox_orchestrator.logging import configure_logging
from sandbox_orchestrator.queueing import redis_connection
from sandbox_orchestrator.state import get_job_state, list_job_states, touch_job
from sandbox_orchestrator.sweeper import release_sandbox


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve sandbox dashboard")
    parser.add_argument("--host", help="Bind host. Defaults to DASHBOARD_HOST.")
    parser.add_argument("--port", type=int, help="Bind port. Defaults to DASHBOARD_PORT.")
    return parser


class DashboardHandler(BaseHTTPRequestHandler):
    settings: Settings

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/":
            self._send_html(DASHBOARD_HTML)
            return
        if path == "/api/sandboxes":
            self._send_json(self._states())
            return
        if path.startswith("/api/sandboxes/"):
            job_id = unquote(path.split("/", 3)[3])
            state = get_job_state(redis_connection(self.settings), job_id)
            if state is None:
                self._send_json({"error": "sandbox not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(state)
            return
        self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if path.startswith("/api/sandboxes/") and path.endswith("/touch"):
            job_id = unquote(path.split("/", 3)[3].removesuffix("/touch"))
            redis_conn = redis_connection(self.settings)
            state = touch_job(
                redis_conn,
                job_id,
                self.settings.sandbox_idle_timeout_seconds,
            )
            if state is None:
                self._send_json({"error": "sandbox not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(state)
            return
        if path.startswith("/api/sandboxes/") and path.endswith("/release"):
            job_id = unquote(path.split("/", 3)[3].removesuffix("/release"))
            state = release_sandbox(job_id, settings=self.settings)
            if state is None:
                self._send_json({"error": "sandbox not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(state)
            return
        self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def log_message(self, format: str, *args) -> None:
        LOGGER.info("dashboard %s", format % args)

    def _states(self) -> list[dict[str, str]]:
        return list_job_states(redis_connection(self.settings))

    def _send_html(self, html: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sandbox Orchestrator</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f6f7f8;
      --panel: #ffffff;
      --text: #172026;
      --muted: #66737f;
      --border: #d8dee4;
      --accent: #0f766e;
      --danger: #b42318;
      --ok: #087443;
      --warn: #9a6700;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: 14px;
    }
    header {
      height: 64px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 24px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
    }
    h1 {
      margin: 0;
      font-size: 18px;
      font-weight: 650;
    }
    main { padding: 20px 24px; }
    .toolbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 14px;
    }
    .counts {
      display: flex;
      gap: 10px;
      color: var(--muted);
    }
    .pill {
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 5px 10px;
      background: var(--panel);
      white-space: nowrap;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      background: var(--panel);
      border: 1px solid var(--border);
    }
    th, td {
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: middle;
      white-space: nowrap;
    }
    th {
      color: var(--muted);
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
    }
    tr:last-child td { border-bottom: 0; }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
    }
    a { color: var(--accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    button {
      height: 30px;
      border: 1px solid var(--border);
      border-radius: 6px;
      background: #fff;
      color: var(--text);
      cursor: pointer;
      font: inherit;
      padding: 0 10px;
    }
    button:hover { border-color: var(--accent); }
    .actions {
      display: flex;
      gap: 8px;
    }
    .status {
      font-weight: 650;
      text-transform: capitalize;
    }
    .status.running { color: var(--ok); }
    .status.failed { color: var(--danger); }
    .status.completed, .status.released { color: var(--muted); }
    .empty {
      padding: 48px 16px;
      text-align: center;
      color: var(--muted);
      background: var(--panel);
      border: 1px solid var(--border);
    }
    @media (max-width: 860px) {
      header, main { padding-left: 14px; padding-right: 14px; }
      .table-wrap { overflow-x: auto; }
      .toolbar { align-items: flex-start; flex-direction: column; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Sandbox Orchestrator</h1>
    <span id="updated" class="pill">Loading</span>
  </header>
  <main>
    <div class="toolbar">
      <div class="counts">
        <span id="total" class="pill">0 total</span>
        <span id="running" class="pill">0 running</span>
        <span id="failed" class="pill">0 failed</span>
      </div>
    </div>
    <div id="content"></div>
  </main>
  <script>
    const content = document.querySelector("#content");
    const updated = document.querySelector("#updated");
    const total = document.querySelector("#total");
    const running = document.querySelector("#running");
    const failed = document.querySelector("#failed");
    let observedJobId = new URLSearchParams(window.location.search).get("job");

    function endpointFor(item) {
      const value = item.url || item.cdpUrl || "";
      if (!value) return "";
      return `<a href="${value}" target="_blank" rel="noreferrer">${value}</a>`;
    }

    function short(value) {
      if (!value) return "";
      return value.length > 14 ? `${value.slice(0, 14)}` : value;
    }

    function render(items) {
      total.textContent = `${items.length} total`;
      running.textContent = `${items.filter(item => item.status === "running").length} running`;
      failed.textContent = `${items.filter(item => item.status === "failed").length} failed`;
      updated.textContent = new Date().toLocaleTimeString();
      if (!items.length) {
        content.innerHTML = `<div class="empty">No sandboxes</div>`;
        return;
      }
      content.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Job</th>
                <th>Type</th>
                <th>Status</th>
                <th>Endpoint</th>
                <th>Container</th>
                <th>Idle Expires</th>
                <th>Error</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${items.map(item => `
                <tr>
                  <td><code>${item.jobId || ""}</code></td>
                  <td>${item.type || ""}</td>
                  <td><span class="status ${item.status || ""}">${item.status || ""}</span></td>
                  <td>${endpointFor(item)}</td>
                  <td><code>${short(item.containerId)}</code></td>
                  <td>${item.idleExpiresAt ? new Date(item.idleExpiresAt).toLocaleTimeString() : ""}</td>
                  <td>${item.error || ""}</td>
                  <td>
                    <div class="actions">
                      <button data-action="observe" data-job="${item.jobId}">${observedJobId === item.jobId ? "Observing" : "Observe"}</button>
                      <button data-action="release" data-job="${item.jobId}">Release</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>`;
    }

    async function refresh() {
      const response = await fetch("/api/sandboxes");
      render(await response.json());
    }

    content.addEventListener("click", async event => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
      if (button.dataset.action === "observe") {
        observedJobId = button.dataset.job;
        window.history.replaceState(null, "", `/?job=${encodeURIComponent(observedJobId)}`);
        await fetch(`/api/sandboxes/${encodeURIComponent(observedJobId)}/touch`, { method: "POST" });
        await refresh();
        return;
      }
      await fetch(`/api/sandboxes/${encodeURIComponent(button.dataset.job)}/${button.dataset.action}`, {
        method: "POST"
      });
      await refresh();
    });

    refresh();
    setInterval(refresh, 5000);
    setInterval(async () => {
      if (!observedJobId) return;
      await fetch(`/api/sandboxes/${encodeURIComponent(observedJobId)}/touch`, { method: "POST" });
      await refresh();
    }, 15000);
  </script>
</body>
</html>
"""


def main() -> None:
    configure_logging()
    args = build_parser().parse_args()
    settings = Settings.from_env()
    host = args.host or settings.dashboard_host
    port = args.port or settings.dashboard_port
    DashboardHandler.settings = settings
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    LOGGER.info("dashboard listening host=%s port=%s", host, port)
    server.serve_forever()


if __name__ == "__main__":
    main()
