"""Providers are database records: CRUD, key handling, request parameters and their lifecycle with runs."""
import asyncio
import json
import os
import stat
import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import (
    BASE_URL,
    add_provider,
    api_provider,
    chat_reply,
    completed,
    make_app,
    mock_client,
    problem,
    settled,
)

from earthdots.config import RESERVED_BODY_KEYS, request_body
from earthdots.errors import Problem
from earthdots.runner import Runner
from earthdots.store import Store

SECRET = "sk-live-AbCdEf0123456789-WXYZ"
PUBLIC_FIELDS = {"id", "name", "kind", "base_url", "key_env", "extra_body", "created", "key_source", "key_hint"}


def recorder(sent, answer="Water"):
    def handler(request):
        sent.append({"url": str(request.url), "authorization": request.headers.get("Authorization"),
                     "body": json.loads(request.content)})
        return chat_reply(answer)
    return handler


def test_provider_crud_never_returns_the_key(tmp_path):
    sent = []
    with TestClient(make_app(tmp_path, recorder(sent))) as client:
        assert client.get("/api/providers").json() == []
        created = client.post("/api/providers", json={
            "name": "  Example  ", "base_url": " https://api.example.com/v1/ ", "api_key": f"  {SECRET}  ",
            "extra_body": {"reasoning_effort": "none"}})
        assert created.status_code == 201
        provider = created.json()
        assert set(provider) == PUBLIC_FIELDS
        assert provider["name"] == "Example" and provider["kind"] == "openai"
        assert provider["base_url"] == "https://api.example.com/v1" and provider["key_env"] == ""
        assert provider["extra_body"] == {"reasoning_effort": "none"}
        assert provider["key_source"] == "stored" and provider["key_hint"] == SECRET[-4:]
        assert client.get("/api/providers").json() == [provider]

        updated = client.patch(f"/api/providers/{provider['id']}", json={"name": "Renamed", "kind": "openai"})
        assert updated.status_code == 200
        assert updated.json() == {**provider, "name": "Renamed"}

        run = client.post("/api/runs", json={"mode": "api", "provider_id": provider["id"], "model": "some-model",
                                             "limit": 2})
        assert run.status_code == 201
        result = completed(client, run.json()["id"])
        assert [item["authorization"] for item in sent] == ["Bearer " + SECRET] * 2
        assert result["run"]["config"]["provider"] == {"id": provider["id"], "name": "Renamed", "kind": "openai",
                                                       "base_url": "https://api.example.com/v1"}
        export = client.get(f"/api/runs/{run.json()['id']}/export").text
        attempts = client.get(f"/api/runs/{run.json()['id']}/points/{result['points'][0]['idx']}/attempts").text
        events = client.get(f"/api/runs/{run.json()['id']}/events").text
        request = client.get(f"/api/requests/{result['points'][0]['request_id']}").text
        everything = "".join([created.text, updated.text, client.get("/api/providers").text, run.text,
                              json.dumps(result), client.get("/api/runs").text, client.get("/api/config").text,
                              export, attempts, events, request])
        assert len(export.splitlines()) == 3 and "reasoning_effort" in export
        assert SECRET not in everything and SECRET[:12] not in everything
        assert "api_key" not in everything and "Authorization" not in everything and "Bearer" not in everything

        deleted = client.delete(f"/api/providers/{provider['id']}")
        assert deleted.status_code == 200 and deleted.json() == {"id": provider["id"]}
        assert client.get("/api/providers").json() == []
        problem(client.delete(f"/api/providers/{provider['id']}"), 404, "provider_missing")
        problem(client.patch(f"/api/providers/{provider['id']}", json={"name": "Gone"}), 404, "provider_missing")
        problem(client.get(f"/api/providers/{provider['id']}/models"), 404, "provider_missing")
        # History survives its provider.
        assert client.get(f"/api/runs/{run.json()['id']}").json()["run"]["state"] == "completed"


def test_providers_are_listed_in_creation_order_and_ids_are_unique(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        ids = [api_provider(client, name=name) for name in ("Zulu", "Alpha", "Mike")]
        assert len(set(ids)) == 3
        assert [(item["id"], item["name"]) for item in client.get("/api/providers").json()] == list(
            zip(ids, ("Zulu", "Alpha", "Mike")))


@pytest.mark.parametrize("key,hint", [("short-key", None), ("12345678901", None), ("123456789012", "9012"),
                                      (SECRET, "WXYZ")])
def test_key_hint_only_for_keys_long_enough_to_stay_secret(store, key, hint):
    provider = store.save_provider({"name": "Test", "base_url": BASE_URL, "api_key": key})
    assert provider["key_source"] == "stored" and provider["key_hint"] == hint
    assert key not in json.dumps(provider)


def test_patch_keeps_or_clears_the_stored_key(tmp_path):
    sent = []
    with TestClient(make_app(tmp_path, recorder(sent))) as client:
        provider = api_provider(client, api_key=SECRET)
        live = {"provider_id": provider, "model": "some-model"}

        def probe():
            completed(client, client.post("/api/model-tests", json=live).json()["id"])
            return sent[-1]["authorization"]

        assert probe() == "Bearer " + SECRET
        # Omitting api_key keeps the stored key, whatever else changes.
        kept = client.patch(f"/api/providers/{provider}", json={"name": "Renamed", "extra_body": {"seed": 7}})
        assert kept.status_code == 200
        assert kept.json()["key_source"] == "stored" and kept.json()["key_hint"] == SECRET[-4:]
        assert probe() == "Bearer " + SECRET
        # null is treated like an omitted key.
        kept = client.patch(f"/api/providers/{provider}", json={"api_key": None})
        assert kept.status_code == 200 and kept.json()["key_source"] == "stored"
        assert probe() == "Bearer " + SECRET
        # A new value replaces it.
        replaced = client.patch(f"/api/providers/{provider}", json={"api_key": "sk-replacement-9876543210"})
        assert replaced.json()["key_source"] == "stored" and replaced.json()["key_hint"] == "3210"
        assert probe() == "Bearer sk-replacement-9876543210"
        # An empty string clears it, and requests go out without credentials.
        cleared = client.patch(f"/api/providers/{provider}", json={"api_key": ""})
        assert cleared.status_code == 200
        assert cleared.json()["key_source"] is None and cleared.json()["key_hint"] is None
        assert probe() is None
        assert len(sent) == 5
        row = client.app.state.store.provider_row(provider)
        assert row["api_key"] == "" and row["name"] == "Renamed"


def test_key_env_is_a_fallback_for_the_stored_key(tmp_path, monkeypatch):
    sent = []
    with TestClient(make_app(tmp_path, recorder(sent))) as client:
        created = client.post("/api/providers", json={"name": "Env", "base_url": BASE_URL,
                                                      "key_env": " EXAMPLE_PROVIDER_KEY "})
        assert created.status_code == 201
        provider = created.json()
        assert provider["key_env"] == "EXAMPLE_PROVIDER_KEY"
        assert provider["key_source"] is None and provider["key_hint"] is None
        live = {"provider_id": provider["id"], "model": "some-model"}

        def probe():
            completed(client, client.post("/api/model-tests", json=live).json()["id"])
            return sent[-1]["authorization"]

        def listed():
            return client.get("/api/providers").json()[0]

        # Variable unset: allowed, and sent without credentials.
        assert probe() is None
        # A blank variable counts as unset.
        monkeypatch.setenv("EXAMPLE_PROVIDER_KEY", "   ")
        assert listed()["key_source"] is None and probe() is None
        # The variable is read at each start, so no restart is needed.
        monkeypatch.setenv("EXAMPLE_PROVIDER_KEY", "  env-secret-value-1234  ")
        assert listed()["key_source"] == "env" and listed()["key_hint"] is None
        assert probe() == "Bearer env-secret-value-1234"
        assert "env-secret-value" not in client.get("/api/providers").text
        # A stored key takes precedence over the environment.
        stored = client.patch(f"/api/providers/{provider['id']}", json={"api_key": SECRET})
        assert stored.json()["key_source"] == "stored" and probe() == "Bearer " + SECRET
        # Clearing the stored key falls back to the environment again.
        cleared = client.patch(f"/api/providers/{provider['id']}", json={"api_key": ""})
        assert cleared.json()["key_source"] == "env" and probe() == "Bearer env-secret-value-1234"
        # Removing the variable name removes the fallback.
        removed = client.patch(f"/api/providers/{provider['id']}", json={"key_env": ""})
        assert removed.json()["key_env"] == "" and removed.json()["key_source"] is None
        assert probe() is None
        monkeypatch.delenv("EXAMPLE_PROVIDER_KEY")
        assert listed()["key_source"] is None


@pytest.mark.parametrize("url", [
    "", "   ", "example.com/v1", "ftp://example.com/v1", "file:///tmp/test", "https://", "https:///v1",
    "https://user:pass@example.com/v1", "https://user@example.com/v1", "https://example.com/v1?api_key=secret",
    "https://example.com/v1#fragment", "https://exa mple.com/v1", "https://example.com:invalid",
    "https://example.com:0", "https://example.com:99999", "javascript:alert(1)",
])
def test_invalid_base_urls_are_rejected(tmp_path, url):
    with TestClient(make_app(tmp_path)) as client:
        rejected = problem(client.post("/api/providers", json={"name": "Bad", "base_url": url}), 422,
                           "invalid_request")
        assert rejected["params"] == {"field": "base_url"}
        assert client.get("/api/providers").json() == []
        provider = api_provider(client)
        problem(client.patch(f"/api/providers/{provider}", json={"base_url": url}), 422, "invalid_request")
        assert client.get("/api/providers").json()[0]["base_url"] == BASE_URL


@pytest.mark.parametrize("url,saved", [
    ("https://api.example.com/v1", "https://api.example.com/v1"),
    ("  https://api.example.com/v1///  ", "https://api.example.com/v1"),
    ("http://localhost:11434/v1", "http://localhost:11434/v1"),
    ("http://127.0.0.1:1234", "http://127.0.0.1:1234"),
    ("http://[::1]:8080/v1", "http://[::1]:8080/v1"),
    ("https://gateway.example/openai/deployments/x", "https://gateway.example/openai/deployments/x"),
])
def test_valid_base_urls_are_normalized(tmp_path, url, saved):
    with TestClient(make_app(tmp_path)) as client:
        created = client.post("/api/providers", json={"name": "Good", "base_url": url})
        assert created.status_code == 201 and created.json()["base_url"] == saved


@pytest.mark.parametrize("key", RESERVED_BODY_KEYS)
def test_reserved_extra_body_keys_are_rejected_everywhere(tmp_path, store, grid, key):
    assert RESERVED_BODY_KEYS == ("model", "messages", "temperature", "stream", "n")
    extra = {"top_p": .5, key: "override"}
    with TestClient(make_app(tmp_path)) as client:
        rejected = problem(client.post("/api/providers", json={"name": "Bad", "base_url": BASE_URL,
                                                               "extra_body": extra}), 422, "invalid_request")
        assert rejected["params"] == {"field": "extra_body"} and key in rejected["detail"]
        assert client.get("/api/providers").json() == []
        provider = api_provider(client, extra_body={"top_p": .5})
        problem(client.patch(f"/api/providers/{provider}", json={"extra_body": extra}), 422, "invalid_request")
        assert client.get("/api/providers").json()[0]["extra_body"] == {"top_p": .5}
        for path in ("/api/runs", "/api/model-tests"):
            problem(client.post(path, json={"mode": "api", "provider_id": provider, "model": "some-model",
                                            "limit": 1, "extra_body": extra} if path == "/api/runs" else
                                {"provider_id": provider, "model": "some-model", "extra_body": extra}),
                    422, "invalid_request")
        assert client.get("/api/runs").json() == []
    # The store enforces the same rule for callers that bypass the HTTP layer.
    with pytest.raises(ValueError, match=key):
        add_provider(store, extra_body=extra)
    saved = add_provider(store)
    with pytest.raises(ValueError, match=key):
        store.create(grid, "api", 2, 1, model="some-model", provider=saved, extra_body=extra)
    assert store.list_runs() == []


def test_provider_field_validation(tmp_path):
    with TestClient(make_app(tmp_path)) as client:
        valid = {"name": "Test", "base_url": BASE_URL}
        for body in (
            {"base_url": BASE_URL}, {"name": "Test"}, {**valid, "name": ""}, {**valid, "name": "   "},
            {**valid, "name": "x" * 61}, {**valid, "kind": "anthropic"}, {**valid, "kind": "demo"},
            {**valid, "key_env": "NOT-VALID"}, {**valid, "key_env": "1LEADING_DIGIT"},
            {**valid, "key_env": "HAS SPACE"}, {**valid, "key_env": "X" * 101},
            {**valid, "extra_body": ["not", "an", "object"]}, {**valid, "extra_body": "{}"},
            {**valid, "extra_body": {"padding": "x" * 4096}}, {**valid, "api_key": "k" * 501},
            {**valid, "api_key": 12345}, {**valid, "id": "chosen-by-client"}, {**valid, "unknown": 1},
        ):
            problem(client.post("/api/providers", json=body), 422, "invalid_request")
        assert client.get("/api/providers").json() == []
        accepted = client.post("/api/providers", json={**valid, "name": "x" * 60, "kind": "systemone",
                                                       "key_env": "_OK_1", "extra_body": {"padding": "x" * 4000}})
        assert accepted.status_code == 201 and accepted.json()["kind"] == "systemone"
        provider = accepted.json()["id"]
        for body in ({"name": ""}, {"name": "x" * 61}, {"kind": "demo"}, {"key_env": "NOT-VALID"},
                     {"extra_body": {"n": 2}}, {"id": "other"}, {"created": 0}):
            problem(client.patch(f"/api/providers/{provider}", json=body), 422, "invalid_request")
        assert client.get("/api/providers").json() == [accepted.json()]
        problem(client.post("/api/providers", json=valid, headers={"Origin": "https://example.com"}),
                403, "cross_site")
        problem(client.patch(f"/api/providers/{provider}", json={"name": "Hijacked"},
                             headers={"Origin": "https://example.com"}), 403, "cross_site")
        problem(client.delete(f"/api/providers/{provider}", headers={"Origin": "https://example.com"}),
                403, "cross_site")
        assert client.get("/api/providers").json() == [accepted.json()]


@pytest.mark.parametrize("field", ["name", "base_url", "kind"])
def test_patch_with_null_required_field_is_a_controlled_error(tmp_path, field):
    # Regression: an explicit null for a required field is rejected instead of reaching the store.
    with TestClient(make_app(tmp_path), raise_server_exceptions=False) as client:
        provider = api_provider(client)
        before = client.get("/api/providers").json()
        problem(client.patch(f"/api/providers/{provider}", json={field: None}), 422, "invalid_request")
        assert client.get("/api/providers").json() == before


def test_temperature_must_be_a_number_between_0_and_2(tmp_path, store, grid):
    with TestClient(make_app(tmp_path, demo_delay=0)) as client:
        provider = api_provider(client)
        for value in (-0.1, 2.1, "hot", [1], {"value": 1}):
            for path in ("/api/runs", "/api/model-tests"):
                problem(client.post(path, json={"provider_id": provider, "model": "some-model",
                                                "temperature": value}), 422, "invalid_request")
        assert client.get("/api/runs").json() == []
    saved = add_provider(store)
    for value in (-0.1, 2.1, "1", True, False):
        with pytest.raises(ValueError, match="Temperature"):
            store.create(grid, "api", 2, 1, model="some-model", provider=saved, temperature=value)
    assert store.list_runs() == []


async def test_extra_body_merge_override_and_temperature(store, grid):
    sent = []
    runner = Runner(store, mock_client(recorder(sent)))
    provider = add_provider(store, extra_body={"enable_thinking": False, "top_p": .9,
                                               "nested": {"reasoning": {"effort": "low"}}})

    async def run(**options):
        run_id = store.create(grid, "api", 2, 1, model="some-model", provider=provider, **options)
        runner.start(run_id)
        await runner.task
        config = store.summary(run_id)["config"]
        point = store.points(run_id)[0]
        body = sent[-1]["body"]
        assert store.request(point["request_id"])["request"] == body
        assert body == request_body(point["lat"], point["lon"], config)
        assert body["model"] == "some-model" and len(body["messages"]) == 1
        assert {"temperature", "enable_thinking", "base_url"}.isdisjoint(config)
        return body, config["params"]

    # Provider defaults are merged next to the fields the workbench owns.
    body, params = await run()
    assert set(body) == {"model", "messages", "temperature", "enable_thinking", "top_p", "nested"}
    assert body["temperature"] == 1.0 and body["enable_thinking"] is False and body["top_p"] == .9
    assert body["nested"] == {"reasoning": {"effort": "low"}}
    assert params == {"temperature": 1.0, "extra_body": {"enable_thinking": False, "top_p": .9,
                                                         "nested": {"reasoning": {"effort": "low"}}}}

    # A per-run object replaces the provider default as a whole; it is not merged key by key.
    body, params = await run(extra_body={"top_p": .1, "seed": 7})
    assert set(body) == {"model", "messages", "temperature", "top_p", "seed"}
    assert body["top_p"] == .1 and body["seed"] == 7
    assert params == {"temperature": 1.0, "extra_body": {"top_p": .1, "seed": 7}}

    # An explicit empty object switches the defaults off for this run.
    body, params = await run(extra_body={})
    assert set(body) == {"model", "messages", "temperature"}
    assert params == {"temperature": 1.0, "extra_body": {}}

    # temperature=None omits the field entirely, for models that reject it.
    body, params = await run(temperature=None)
    assert set(body) == {"model", "messages", "enable_thinking", "top_p", "nested"}
    assert params["temperature"] is None

    body, params = await run(temperature=0)
    assert body["temperature"] == 0 and isinstance(params["temperature"], float)
    body, params = await run(temperature=2, extra_body={})
    assert body == {"model": "some-model", "messages": body["messages"], "temperature": 2.0}

    # The parameters are frozen with the run: editing the provider afterwards changes later runs only.
    paused = store.create(grid, "api", 2, 1, model="some-model", provider=provider)
    store.save_provider({"extra_body": {"changed": True}}, provider)
    runner.start(paused)
    await runner.task
    assert set(sent[-1]["body"]) == {"model", "messages", "temperature", "enable_thinking", "top_p", "nested"}
    body, params = await run()
    assert set(body) == {"model", "messages", "temperature", "changed"}
    await runner.close()


def test_run_parameters_through_the_api(tmp_path):
    sent = []
    with TestClient(make_app(tmp_path, recorder(sent))) as client:
        provider = api_provider(client, extra_body={"enable_thinking": False})
        live = {"mode": "api", "provider_id": provider, "model": "some-model", "limit": 1}

        def run(path="/api/runs", **options):
            body = {**live, **options} if path == "/api/runs" else {
                "provider_id": provider, "model": "some-model", **options}
            created = client.post(path, json=body)
            assert created.status_code == 201, created.text
            completed(client, created.json()["id"])
            return sent[-1]["body"], created.json()["config"]["params"]

        for path in ("/api/runs", "/api/model-tests"):
            body, params = run(path)
            assert set(body) == {"model", "messages", "temperature", "enable_thinking"}
            assert params == {"temperature": 1.0, "extra_body": {"enable_thinking": False}}
            body, params = run(path, temperature=None)
            assert set(body) == {"model", "messages", "enable_thinking"} and params["temperature"] is None
            body, params = run(path, temperature=0.3, extra_body={"seed": 11})
            assert set(body) == {"model", "messages", "temperature", "seed"}
            assert body["temperature"] == .3 and body["seed"] == 11
            assert params == {"temperature": .3, "extra_body": {"seed": 11}}
            # null means "use the provider's defaults", exactly like leaving the field out.
            body, params = run(path, extra_body=None)
            assert params["extra_body"] == {"enable_thinking": False}
            body, params = run(path, extra_body={})
            assert set(body) == {"model", "messages", "temperature"} and params["extra_body"] == {}
        assert len(sent) == 10


def test_deleting_a_provider_in_use_requires_a_pause(tmp_path):
    entered, release = threading.Event(), threading.Event()

    async def handler(request):
        entered.set()
        while not release.is_set():
            await asyncio.sleep(.005)
        return chat_reply()

    with TestClient(make_app(tmp_path, handler)) as client:
        try:
            provider = api_provider(client)
            other = api_provider(client, name="Idle")
            run_id = client.post("/api/runs", json={"mode": "api", "provider_id": provider, "model": "some-model",
                                                    "limit": 3}).json()["id"]
            assert entered.wait(3)
            assert client.get(f"/api/runs/{run_id}").json()["run"]["state"] == "running"
            problem(client.delete(f"/api/providers/{provider}"), 409, "pause_first")
            # Other providers are unaffected by the active run.
            assert client.delete(f"/api/providers/{other}").status_code == 200
            assert client.post(f"/api/runs/{run_id}/pause").json()["state"] == "pausing"
            problem(client.delete(f"/api/providers/{provider}"), 409, "pause_first")
            assert [item["id"] for item in client.get("/api/providers").json()] == [provider]
        finally:
            release.set()
        paused = settled(client, run_id)
        assert paused["run"]["state"] == "paused" and paused["run"]["processed"] == 1
        assert client.delete(f"/api/providers/{provider}").status_code == 200
        assert client.get("/api/providers").json() == []


def test_resuming_a_run_whose_provider_was_deleted(tmp_path):
    calls = []
    failing = True

    def handler(request):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "Invalid key"}}) if failing else chat_reply()

    with TestClient(make_app(tmp_path, handler, demo_delay=0)) as client:
        provider = api_provider(client)
        run_id = client.post("/api/runs", json={"mode": "api", "provider_id": provider, "model": "some-model",
                                                "limit": 3}).json()["id"]
        paused = settled(client, run_id)
        assert paused["run"]["state"] == "paused" and paused["run"]["errors"] == 1 and len(calls) == 1
        assert client.delete(f"/api/providers/{provider}").status_code == 200
        failing = False
        problem(client.post(f"/api/runs/{run_id}/resume"), 404, "provider_missing")
        problem(client.post(f"/api/runs/{run_id}/retry"), 404, "provider_missing")
        # Neither attempt touched the run or the network.
        after = client.get(f"/api/runs/{run_id}").json()
        assert after["run"]["state"] == "paused" and after["run"]["revision"] == paused["run"]["revision"]
        assert after["run"]["errors"] == 1 and after["points"] == paused["points"] and len(calls) == 1
        assert client.app.state.runner.busy is False
        # The rest of the workbench keeps working, and the orphaned run can still be read, exported, deleted.
        demo = client.post("/api/runs", json={"mode": "demo", "limit": 2})
        assert demo.status_code == 201
        completed(client, demo.json()["id"])
        assert len(client.get(f"/api/runs/{run_id}/export").text.splitlines()) == 2
        assert client.delete(f"/api/runs/{run_id}").status_code == 200


async def test_runner_start_without_provider_leaves_the_run_paused(store, grid):
    runner = Runner(store, mock_client())
    provider = add_provider(store)
    run_id = store.create(grid, "api", 2, 2, model="some-model", provider=provider)
    store.delete_provider(provider)
    before = store.summary(run_id)
    with pytest.raises(Problem) as missing:
        runner.start(run_id)
    assert missing.value.code == "provider_missing" and missing.value.status == 404
    assert not runner.busy and store.summary(run_id) == before
    await runner.close()


def test_store_delete_provider_guards(store, grid):
    with pytest.raises(Problem) as missing:
        store.delete_provider("missing")
    assert missing.value.code == "provider_missing" and missing.value.status == 404
    provider = add_provider(store)
    run_id = store.create(grid, "api", 2, 2, model="some-model", provider=provider)
    for state in ("running", "pausing"):
        store.set_state(run_id, state)
        with pytest.raises(Problem) as active:
            store.delete_provider(provider)
        assert active.value.code == "pause_first" and active.value.status == 409
    store.set_state(run_id, "paused")
    store.delete_provider(provider)
    assert store.providers() == []


def test_database_file_is_private_to_the_user(tmp_path):
    store = Store(tmp_path / "nested" / "dir" / "db.sqlite3")
    add_provider(store, api_key=SECRET)
    assert stat.S_IMODE(os.stat(tmp_path / "nested" / "dir" / "db.sqlite3").st_mode) == 0o600
    store.close()
