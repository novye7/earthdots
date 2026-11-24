import json

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import KEY, add_provider, api_provider, completed, make_app, mock_client, problem

from earthdots.errors import Problem
from earthdots.runner import Runner
from earthdots.store import Store


@pytest.mark.parametrize("outcome", ["ok", "invalid", "error", "timeout"])
def test_model_probe_uses_one_request_and_preserves_reply(tmp_path, outcome):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        if outcome == "timeout":
            raise httpx.ReadTimeout("private transport details", request=request)
        if outcome == "error":
            return httpx.Response(404, text='{"error":{"message":"Unknown model"}}')
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "Water" if outcome == "ok" else "Water."},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 51, "completion_tokens": 1}, "extra": "saved",
        }, headers={"x-request-id": "probe-id"})

    with TestClient(make_app(tmp_path, handler, live_point_limit=1)) as client:
        provider = api_provider(client, extra_body={"enable_thinking": False})
        created = client.post("/api/model-tests", json={"provider_id": provider, "model": " custom/model-v2 "})
        assert created.status_code == 201
        snapshot = completed(client, created.json()["id"])
        run, point = snapshot["run"], snapshot["points"][0]
        assert run["config"]["purpose"] == "model_test"
        assert run["config"]["model"] == "custom/model-v2"
        assert run["total"] == run["processed"] == len(sent) == 1
        assert run["config"]["concurrency"] == 1 and run["config"]["auto_retries"] == 0
        assert sent[0]["model"] == "custom/model-v2"
        assert sent[0]["temperature"] == 1 and sent[0]["enable_thinking"] is False
        assert set(sent[0]) == {"model", "messages", "temperature", "enable_thinking"}
        record = client.get(f"/api/requests/{point['request_id']}").json()
        assert record["request"] == sent[0]
        assert record["status"] == ("error" if outcome == "timeout" else outcome)
        if outcome in ("ok", "invalid"):
            assert record["response"]["extra"] == "saved"
            assert record["response_headers"]["x-request-id"] == "probe-id"
            assert run["tokens"] == 52
            assert client.get("/api/config").json()["total_live_tokens"] == 52
        elif outcome == "error":
            assert record["http_status"] == 404 and "Unknown model" in record["response_text"]
            assert record["error"] == point["error"] == "HTTP 404 · Unknown model"
        else:
            assert record["response_text"] is None and "ReadTimeout" in record["error"]
            assert record["error"] == point["error"] == "ReadTimeout · outcome unknown"
        export = client.get(f"/api/runs/{run['id']}/export").text
        assert len(export.splitlines()) == 2
        assert KEY not in export and "private transport details" not in export
        assert all(item["id"] != run["id"] for item in client.get("/api/runs").json())


def test_model_input_and_probe_guards(tmp_path):
    with TestClient(make_app(tmp_path, demo_delay=.1)) as client:
        provider = api_provider(client)
        for path in ("/api/model-tests", "/api/runs"):
            for model in ("", " ", "a b", "a\nb", "x" * 201, 123):
                problem(client.post(path, json={"provider_id": provider, "model": model}), 422, "invalid_request")
        # A real request needs both a provider and a model; nothing is guessed.
        problem(client.post("/api/model-tests", json={"model": "custom-v1"}), 400, "provider_required")
        problem(client.post("/api/model-tests", json={"provider_id": provider}), 400, "model_required")
        problem(client.post("/api/model-tests", json={}), 400, "provider_required")
        problem(client.post("/api/model-tests", json={"provider_id": "missing", "model": "custom-v1"}),
                404, "provider_missing")
        assert client.post("/api/model-tests", json={"limit": 2}).status_code == 422
        problem(client.post("/api/model-tests", json={}, headers={"Origin": "https://example.com"}),
                403, "cross_site")
        assert client.get("/api/runs").json() == []
        # The simulation ignores the model it is given.
        response = client.post("/api/runs", json={"limit": 10, "model": "custom-v1"})
        assert response.json()["config"]["model"] == "simulation"
        problem(client.post("/api/model-tests", json={}), 409, "busy")
        problem(client.post("/api/model-tests", json={"provider_id": provider, "model": "custom-v1"}), 409, "busy")


async def test_custom_model_persists_across_restart(tmp_path, grid):
    path = tmp_path / "db.sqlite3"
    store = Store(path)
    provider = add_provider(store)
    custom = store.create(grid, "api", 2, 2, model="custom-version", provider=provider)
    other = store.create(grid, "api", 2, 1, model=" vendor/other-model:v2+fast ", provider=provider)
    # There is no built-in default any more: an API run names its model and its provider.
    with pytest.raises(ValueError, match="Model ID"):
        store.create(grid, "api", 2, 1, provider=provider)
    with pytest.raises(Problem) as missing:
        store.create(grid, "api", 2, 1, model="custom-version")
    assert missing.value.code == "provider_missing" and missing.value.status == 404
    assert len(store.list_runs()) == 2
    store.close()
    store = Store(path)
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "Land"}, "finish_reason": "stop"}]})

    runner = Runner(store, mock_client(handler))
    for run_id in (custom, other):
        runner.start(run_id)
        await runner.task
    assert sent == ["custom-version", "custom-version", "vendor/other-model:v2+fast"]
    await runner.close()
    store.close()
