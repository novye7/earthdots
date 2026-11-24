"""Shared builders for the test suite. Every HTTP client built here talks to httpx.MockTransport only."""
import re
import time

import httpx
import pytest

from earthdots.app import create_app
from earthdots.config import Settings
from earthdots.runner import Client

BASE_URL = "https://provider.example/v1"
KEY = "sk-test-only-0123456789"


def forbidden(request):
    raise AssertionError(f"Unexpected network request to {request.url}")


def mock_client(handler=forbidden, **settings) -> Client:
    """A runner client whose requests are answered by `handler`; by default any request fails the test."""
    return Client(Settings(**settings), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def make_app(tmp_path, handler=forbidden, **settings):
    """The web app on a throwaway database, with all provider traffic routed to `handler`."""
    # Starlette's TestClient calls the app as "testserver"; the real server never answers to that name.
    settings.setdefault("allowed_hosts", (*Settings.allowed_hosts, "testserver"))
    settings = Settings(database=tmp_path / "db.sqlite3", **settings)
    return create_app(settings, Client(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler))))


def add_provider(store, **overrides) -> str:
    """Save a provider record directly in the store and return its ID."""
    data = {"name": "Test", "kind": "openai", "base_url": BASE_URL, "api_key": KEY, **overrides}
    return store.save_provider(data)["id"]


def api_provider(client, **overrides) -> str:
    """Create a provider through the HTTP API and return its ID."""
    response = client.post("/api/providers", json={"name": "Test", "base_url": BASE_URL, "api_key": KEY,
                                                   **overrides})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def chat_reply(answer="Water", finish="stop", status=200, **extra) -> httpx.Response:
    return httpx.Response(status, json={
        "choices": [{"message": {"content": answer}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 51, "completion_tokens": 1}, **extra})


def wait_for(client, run_id, done, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = client.get(f"/api/runs/{run_id}").json()
        if done(result["run"]):
            return result
        time.sleep(.005)
    pytest.fail(f"Run {run_id} did not reach the expected state: {result['run']['state']}")


def completed(client, run_id):
    return wait_for(client, run_id, lambda run: run["state"] in ("completed", "needs_attention"))


def settled(client, run_id):
    return wait_for(client, run_id, lambda run: run["state"] not in ("running", "pausing"))


def problem(response, status: int, code: str) -> dict:
    """Assert the error contract: a stable code for the UI, an English message, and parameters."""
    assert response.status_code == status, response.text
    payload = response.json()
    assert set(payload) == {"detail", "code", "params"}, payload
    assert payload["code"] == code, payload
    assert isinstance(payload["detail"], str) and payload["detail"].strip()
    assert not re.search(r"[　-鿿]", payload["detail"]), payload["detail"]
    assert isinstance(payload["params"], dict)
    return payload
