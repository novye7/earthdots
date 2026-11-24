import json
import time

from fastapi.testclient import TestClient
from helpers import api_provider, chat_reply, completed, make_app, problem

from earthdots import config as defaults
from earthdots.config import DEMO_PROVIDER


def test_web_lifecycle_and_live_request_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "env-secret-value")
    # The default transport fails the test on any request: nothing here may contact a provider.
    with TestClient(make_app(tmp_path, demo_delay=.02, live_point_limit=10)) as client:
        provider = api_provider(client, api_key="test-secret-0123456789", key_env="OPENAI_API_KEY")
        config = client.get("/api/config").json()
        assert set(config) == {"version", "prompt", "presets", "steps", "defaults", "max_concurrency",
                               "max_auto_retries", "live_point_limit", "total_live_tokens"}
        assert config["live_point_limit"] == 10 and config["total_live_tokens"] == 0
        assert config["steps"] == [1, 2, 5, 10] and config["prompt"] == defaults.PROMPT
        assert config["defaults"] == {"temperature": 1.0, "auto_retries": 2}
        assert config["max_concurrency"] == 100 and config["max_auto_retries"] == 3
        assert config["version"] == defaults.version() and config["presets"] == defaults.PRESETS
        assert "test-secret" not in json.dumps(config) and "env-secret-value" not in json.dumps(config)
        live = {"mode": "api", "provider_id": provider, "model": "some-model"}
        problem(client.post("/api/runs", json={"mode": "api"}), 400, "provider_required")
        problem(client.post("/api/runs", json={"mode": "api", "limit": 11}), 400, "provider_required")
        problem(client.post("/api/runs", json={"mode": "api", "provider_id": provider}), 400, "model_required")
        # With a cap configured, an omitted limit means the full grid and is refused like any other excess.
        assert problem(client.post("/api/runs", json=live), 400, "live_limit")["params"] == {"limit": 10}
        assert problem(client.post("/api/runs", json={**live, "limit": 11}), 400, "live_limit")["params"] == {"limit": 10}
        assert problem(client.post("/api/runs", json={"mode": "demo", "limit": 16201}), 400,
                       "limit_exceeds_grid")["params"] == {"total": 16200}
        assert client.post("/api/runs", json={"mode": "demo", "enable_thinking": False}).status_code == 422
        assert client.post("/api/runs", json={"mode": "demo", "temperature": 2.5}).status_code == 422
        assert client.post("/api/runs", json={"step": 3}).status_code == 422
        invalid = problem(client.post("/api/runs", json={"limit": 0}), 422, "invalid_request")
        assert invalid["params"] == {"field": "limit"} and invalid["detail"].startswith("limit: ")
        problem(client.post("/api/runs", json={"limit": 1}, headers={"Origin": "https://example.com"}),
                403, "cross_site")
        assert client.get("/api/runs").json() == []
        created = client.post("/api/runs", json={"mode": "demo", "step": 2, "limit": 10})
        assert created.status_code == 201
        assert created.json()["config"]["provider"] == DEMO_PROVIDER
        assert created.json()["config"]["model"] == "simulation"
        run_id = created.json()["id"]
        problem(client.post("/api/runs", json={"limit": 1}), 409, "busy")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            snapshot = client.get(f"/api/runs/{run_id}").json()
            if snapshot["run"]["state"] == "completed":
                break
            time.sleep(.02)
        assert snapshot["run"]["state"] == "completed"
        assert len(snapshot["points"]) == 10
        assert snapshot["run"]["tokens"] == 0
        events = client.get(f"/api/runs/{run_id}/events")
        event = next(line[6:] for line in events.text.splitlines() if line.startswith("data: "))
        update = json.loads(event)
        assert update["run"]["state"] == "completed" and len(update["points"]) == 10
        # Completed event streams terminate, and a reconnect cursor does not replay old points.
        replay = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(update['run']['revision'])})
        assert "data:" not in replay.text
        problem(client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "abc"}), 400, "invalid_cursor")
        exported = client.get(f"/api/runs/{run_id}/export")
        assert len(exported.text.splitlines()) == 11
        assert "test-secret" not in exported.text
        problem(client.get("/api/runs/missing"), 404, "not_found")
        problem(client.get("/api/requests/999999"), 404, "not_found")
        problem(client.get("/api/grid/3"), 400, "invalid_step")
        problem(client.post(f"/api/runs/{run_id}/resume"), 409, "not_resumable")
        assert client.get("/api/config").headers["cache-control"] == "no-store"


def test_live_runs_are_uncapped_by_default(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        return chat_reply()

    with TestClient(make_app(tmp_path, handler)) as client:
        assert client.get("/api/config").json()["live_point_limit"] is None
        provider = api_provider(client)
        # Without a configured cap, an API run may omit the limit and cover the whole grid.
        created = client.post("/api/runs", json={"mode": "api", "provider_id": provider, "model": "some-model",
                                                 "step": 10, "concurrency": 50})
        assert created.status_code == 201 and created.json()["total"] == 648
        result = completed(client, created.json()["id"])
        assert result["run"]["processed"] == result["run"]["valid"] == len(calls) == 648
        assert problem(client.post("/api/runs", json={"mode": "api", "provider_id": provider, "model": "some-model",
                                                      "step": 10, "limit": 649}), 400,
                       "limit_exceeds_grid")["params"] == {"total": 648}


def test_delete_completed_run(tmp_path):
    with TestClient(make_app(tmp_path, demo_delay=0)) as client:
        first = client.post("/api/runs", json={"mode": "demo", "step": 10, "limit": 4}).json()["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            snapshot = client.get(f"/api/runs/{first}").json()
            if snapshot["run"]["state"] == "completed":
                break
            time.sleep(.02)
        assert snapshot["run"]["state"] == "completed"
        request_id = snapshot["points"][0]["request_id"]
        second = client.post("/api/runs", json={"mode": "demo", "step": 10, "limit": 2}).json()["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if client.get(f"/api/runs/{second}").json()["run"]["state"] == "completed":
                break
            time.sleep(.02)
        else:
            raise AssertionError("second run did not complete")
        deleted = client.delete(f"/api/runs/{first}")
        assert deleted.status_code == 200 and deleted.json()["id"] == first
        assert [run["id"] for run in client.get("/api/runs").json()] == [second]
        assert client.get(f"/api/runs/{first}").status_code == 404
        assert client.get(f"/api/runs/{first}/export").status_code == 404
        assert client.get(f"/api/requests/{request_id}").status_code == 404
        assert client.delete("/api/runs/missing").status_code == 404


def test_delete_rejects_active_run(tmp_path):
    with TestClient(make_app(tmp_path, demo_delay=.3)) as client:
        run_id = client.post("/api/runs", json={"mode": "demo", "limit": 30}).json()["id"]
        denied = client.delete(f"/api/runs/{run_id}")
        problem(denied, 409, "pause_first")
        assert client.get(f"/api/runs/{run_id}").status_code == 200


def test_missing_key_prevents_paid_run(tmp_path):
    # Formerly "no key configured -> 400". A fresh install has no providers at all, so the guard is now
    # that a real run must name a saved provider and a model; nothing is ever sent on a guess.
    with TestClient(make_app(tmp_path)) as client:
        assert client.get("/api/providers").json() == []
        assert "api_configured" not in client.get("/api/config").json()
        problem(client.post("/api/runs", json={"mode": "api", "limit": 1}), 400, "provider_required")
        problem(client.post("/api/runs", json={"mode": "api", "limit": 1, "model": "some-model"}),
                400, "provider_required")
        problem(client.post("/api/runs", json={"mode": "api", "limit": 1, "provider_id": "chat",
                                               "model": "some-model"}), 404, "provider_missing")
        assert client.get("/api/runs").json() == []


def test_only_loopback_host_names_are_answered(tmp_path):
    # A page on another domain whose DNS is rebound to 127.0.0.1 still sends its own name as Host.
    app = make_app(tmp_path, allowed_hosts=defaults.Settings.allowed_hosts)
    for host in ("127.0.0.1:8765", "localhost:8765", "[::1]:8765", "localhost"):
        with TestClient(app, base_url=f"http://{host}") as client:
            assert client.get("/api/config").status_code == 200, host
            created = client.post("/api/runs", json={"limit": 1}, headers={"Origin": f"http://{host}"})
            assert created.status_code == 201, host
    for host in ("testserver", "evil.example", "evil.example:8765", "127.0.0.1.evil.example", "192.168.1.20:8765"):
        with TestClient(app, base_url=f"http://{host}") as client:
            assert client.get("/api/config").status_code == 400, host
            assert client.post("/api/runs", json={"limit": 1}).status_code == 400, host
            assert client.get("/").status_code == 400, host


def test_unbuilt_web_interface_is_reported(tmp_path):
    with TestClient(make_app(tmp_path, web_dir=tmp_path / "no-web")) as client:
        problem(client.get("/"), 503, "unbuilt")
