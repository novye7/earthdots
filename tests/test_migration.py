"""Databases written before providers became records are rewritten in place when the store opens."""
import hashlib
import json

import httpx
import pytest
from helpers import mock_client

from earthdots.config import DEMO_PROVIDER, PROMPT, SYSTEMONE_INSTRUCTIONS, SYSTEMONE_STATE, coordinate
from earthdots.runner import Runner
from earthdots.store import Store

DASHSCOPE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
CUSTOM_URL = "https://saved.example/gateway/v1"
CUSTOM_ID = "custom-" + hashlib.sha256(CUSTOM_URL.encode()).hexdigest()[:8]
SHARED = {"purpose": "evaluation", "samples_per_point": 1, "concurrency": 2, "auto_retries": 1,
          "grid_sha256": "0" * 64, "truth_source": {"name": "Natural Earth", "lakes": "water"}, "seed": 1234}
# Run configurations exactly as the previous release saved them.
LEGACY = {
    "chat": ("api", {"model": "qwen3.7-flash", "provider": "chat", **SHARED,
                     "temperature": 1.0, "enable_thinking": False, "prompt": PROMPT}),
    "typesafe": ("api", {"model": "jev-latest", "provider": "typesafe", **SHARED,
                         "state": SYSTEMONE_STATE, "instructions": SYSTEMONE_INSTRUCTIONS}),
    "custom": ("api", {"model": "vendor/custom-model", "provider": "custom", **SHARED,
                       "base_url": CUSTOM_URL, "temperature": 1.0, "prompt": PROMPT}),
    "demo": ("demo", {"model": "qwen3.7-flash", "provider": "chat", **SHARED,
                      "temperature": 1.0, "enable_thinking": False, "prompt": PROMPT}),
    # The oldest runs predate the provider, purpose, concurrency and retry settings altogether.
    "oldest": ("api", {"model": "qwen3.7-flash", "temperature": 1.0, "enable_thinking": False,
                       "samples_per_point": 1, "prompt": PROMPT, "grid_sha256": "0" * 64,
                       "truth_source": {"name": "Natural Earth", "lakes": "water"}}),
}


def legacy_database(path, grid, cases=LEGACY, limit=2) -> dict:
    """Write old-shape run rows straight into a database and return their run IDs by case name."""
    store = Store(path)
    ids = {}
    for name, (mode, config) in cases.items():
        ids[name] = store.create(grid, "demo", 2, limit)
        with store.db:
            store.db.execute("UPDATE runs SET mode=?, config=? WHERE id=?", (mode, json.dumps(config), ids[name]))
    assert store.db.execute("SELECT COUNT(*) FROM providers").fetchone()[0] == 0
    store.close()
    return ids


def snapshot(store) -> dict:
    return {table: [tuple(row) for row in store.db.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]
            for table in ("runs", "providers", "points", "requests")}


def test_legacy_run_configs_are_rewritten_and_providers_created(tmp_path, grid, monkeypatch):
    monkeypatch.setenv("TYPESAFE_BASE_URL", " https://typesafe.example/v1/ ")
    path = tmp_path / "legacy.sqlite3"
    ids = legacy_database(path, grid)
    store = Store(path)
    config = {name: store.summary(run_id)["config"] for name, run_id in ids.items()}

    for name, (_, before) in LEGACY.items():
        # Nothing of the old flat shape is left behind, and unrelated settings are untouched.
        assert {"temperature", "enable_thinking", "base_url"}.isdisjoint(config[name]), name
        assert isinstance(config[name]["provider"], dict) and set(config[name]["provider"]) == {
            "id", "name", "kind", "base_url"}, name
        for key in ("model", "samples_per_point", "grid_sha256", "truth_source", "prompt", "state",
                    "instructions", "concurrency", "auto_retries", "seed"):
            assert config[name].get(key) == before.get(key), (name, key)
        assert config[name]["purpose"] == "evaluation"

    chat = {"id": "chat", "name": "DashScope", "kind": "openai", "base_url": DASHSCOPE_URL}
    assert config["chat"]["provider"] == chat and config["oldest"]["provider"] == chat
    for name in ("chat", "oldest"):
        assert config[name]["params"] == {"temperature": 1.0, "extra_body": {"enable_thinking": False}}
    assert config["typesafe"]["provider"] == {"id": "typesafe", "name": "Jev", "kind": "systemone",
                                              "base_url": "https://typesafe.example/v1"}
    assert "params" not in config["typesafe"]
    assert config["custom"]["provider"] == {"id": CUSTOM_ID, "name": "saved.example", "kind": "openai",
                                            "base_url": CUSTOM_URL}
    assert config["custom"]["params"] == {"temperature": 1.0, "extra_body": {}}
    assert config["demo"]["provider"] == DEMO_PROVIDER and "params" not in config["demo"]

    providers = {item["id"]: item for item in store.providers()}
    assert set(providers) == {"chat", "typesafe", CUSTOM_ID}
    assert {key: providers["chat"][key] for key in ("name", "kind", "base_url", "key_env", "extra_body")} == {
        "name": "DashScope", "kind": "openai", "base_url": DASHSCOPE_URL, "key_env": "DASHSCOPE_API_KEY",
        "extra_body": {"enable_thinking": False}}
    assert {key: providers["typesafe"][key] for key in ("name", "kind", "base_url", "key_env", "extra_body")} == {
        "name": "Jev", "kind": "systemone", "base_url": "https://typesafe.example/v1",
        "key_env": "TYPESAFE_API_KEY", "extra_body": {}}
    assert {key: providers[CUSTOM_ID][key] for key in ("name", "kind", "base_url", "key_env", "extra_body")} == {
        "name": "saved.example", "kind": "openai", "base_url": CUSTOM_URL, "key_env": "CUSTOM_API_KEY",
        "extra_body": {}}
    # Migrated providers carry no stored key; they keep reading the variables the old release used.
    assert all(store.provider_row(item)["api_key"] == "" for item in providers)
    assert all(item["key_source"] is None and item["key_hint"] is None for item in providers.values())
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-dashscope-key")
    assert {item["id"]: item["key_source"] for item in store.providers()} == {
        "chat": "env", "typesafe": None, CUSTOM_ID: None}
    # Every run is still listed with its points.
    assert {run["id"] for run in store.list_runs()} == set(ids.values())
    assert all(store.summary(run_id)["total"] == 2 for run_id in ids.values())
    store.close()


def test_migration_is_idempotent_and_keeps_later_edits(tmp_path, grid, monkeypatch):
    monkeypatch.setenv("TYPESAFE_BASE_URL", "https://typesafe.example/v1")
    path = tmp_path / "legacy.sqlite3"
    ids = legacy_database(path, grid)
    store = Store(path)
    first = snapshot(store)
    store.close()
    # A second open, even under a different environment, changes nothing.
    monkeypatch.setenv("TYPESAFE_BASE_URL", "https://moved.example/v1")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://moved.example/v1")
    store = Store(path)
    assert snapshot(store) == first
    # Edits to a migrated provider survive later opens, and new-shape runs are left alone.
    store.save_provider({"api_key": "stored-after-migration", "name": "My DashScope"}, "chat")
    fresh = store.create(grid, "api", 2, 1, model="qwen3.8-flash", provider="chat", temperature=None,
                         extra_body={"seed": 3})
    second = snapshot(store)
    store.close()
    store = Store(path)
    assert snapshot(store) == second
    assert store.provider_row("chat")["api_key"] == "stored-after-migration"
    assert store.summary(fresh)["config"]["params"] == {"temperature": None, "extra_body": {"seed": 3}}
    assert store.summary(fresh)["config"]["provider"]["name"] == "My DashScope"
    assert store.summary(ids["chat"])["config"]["provider"]["name"] == "DashScope"
    assert len(store.providers()) == 3
    store.close()


def test_migration_shares_provider_records_and_honours_the_old_base_url_variable(tmp_path, grid, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_BASE_URL", " https://workspace.example/compatible-mode/v1/ ")
    other_url = "https://other.example/v1"
    cases = {
        "chat-1": LEGACY["chat"], "chat-2": LEGACY["oldest"],
        "custom-1": LEGACY["custom"], "custom-2": LEGACY["custom"],
        "custom-other": ("api", {**LEGACY["custom"][1], "base_url": other_url}),
    }
    path = tmp_path / "legacy.sqlite3"
    ids = legacy_database(path, grid, cases, limit=1)
    store = Store(path)
    other_id = "custom-" + hashlib.sha256(other_url.encode()).hexdigest()[:8]
    assert sorted(item["id"] for item in store.providers()) == sorted(["chat", CUSTOM_ID, other_id])
    assert store.provider_row("chat")["base_url"] == "https://workspace.example/compatible-mode/v1"
    assert store.summary(ids["chat-2"])["config"]["provider"]["base_url"] == "https://workspace.example/compatible-mode/v1"
    assert store.summary(ids["custom-1"])["config"]["provider"] == store.summary(ids["custom-2"])["config"]["provider"]
    assert store.summary(ids["custom-other"])["config"]["provider"] == {
        "id": other_id, "name": "other.example", "kind": "openai", "base_url": other_url}
    store.close()


def test_migration_leaves_a_database_without_legacy_runs_alone(tmp_path, grid):
    path = tmp_path / "current.sqlite3"
    store = Store(path)
    provider = store.save_provider({"name": "Test", "base_url": "https://provider.example/v1"})["id"]
    store.create(grid, "api", 2, 1, model="some-model", provider=provider)
    store.create(grid, "demo", 2, 1)
    before = snapshot(store)
    store.close()
    store = Store(path)
    assert snapshot(store) == before and [item["id"] for item in store.providers()] == [provider]
    store.close()


async def test_migrated_chat_run_resumes_with_the_old_request_and_environment_key(tmp_path, grid, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", " env-dashscope-key ")
    monkeypatch.setenv("CUSTOM_API_KEY", "env-custom-key")
    monkeypatch.setenv("TYPESAFE_API_KEY", "env-typesafe-key")
    path = tmp_path / "legacy.sqlite3"
    ids = legacy_database(path, grid)
    sent = []

    def handler(request):
        sent.append((str(request.url), request.headers.get("Authorization"), json.loads(request.content)))
        if request.url.path.endswith("/systemone"):
            return httpx.Response(200, json={"answers": {"terrain": {"choice": "Land"}}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Water"}, "finish_reason": "stop"}],
                                        "usage": {"prompt_tokens": 51, "completion_tokens": 1}})

    store = Store(path)
    store.recover()
    runner = Runner(store, mock_client(handler))

    async def resume(name):
        del sent[:]
        runner.start(ids[name])
        await runner.task
        summary = store.summary(ids[name])
        assert summary["state"] == "completed" and summary["valid"] == summary["total"] == len(sent) == 2
        return {(point["lat"], point["lon"]) for point in store.points(ids[name])}

    for name in ("chat", "oldest"):
        locations = await resume(name)
        # Byte for byte the request the previous release sent, including the hardcoded thinking switch.
        expected = [{"model": "qwen3.7-flash", "temperature": 1.0, "enable_thinking": False,
                     "messages": [{"role": "user", "content": PROMPT.format(coordinate=coordinate(lat, lon))}]}
                    for lat, lon in locations]
        assert all(url == DASHSCOPE_URL + "/chat/completions" for url, _, _ in sent)
        assert all(authorization == "Bearer env-dashscope-key" for _, authorization, _ in sent)
        assert sorted((body for _, _, body in sent), key=json.dumps) == sorted(expected, key=json.dumps)
        assert all(body["enable_thinking"] is False for _, _, body in sent)

    # The custom endpoint never received the thinking switch and keeps its own key variable.
    await resume("custom")
    assert all(url == CUSTOM_URL + "/chat/completions" and authorization == "Bearer env-custom-key"
               and set(body) == {"model", "messages", "temperature"} and body["model"] == "vendor/custom-model"
               for url, authorization, body in sent)

    # Without TYPESAFE_BASE_URL the old private default is gone; the run uses whatever the user saves next.
    assert store.summary(ids["typesafe"])["config"]["provider"]["base_url"] == ""
    assert store.provider_row("typesafe")["base_url"] == ""
    store.save_provider({"base_url": "https://typesafe.example/v1"}, "typesafe")
    await resume("typesafe")
    assert all(url == "https://typesafe.example/v1/systemone" and authorization == "Bearer env-typesafe-key"
               and set(body) == {"model", "state", "questions"} for url, authorization, body in sent)

    # A migrated simulation still never touches the network.
    del sent[:]
    runner.client.settings.demo_delay = 0
    runner.start(ids["demo"])
    await runner.task
    assert sent == [] and store.summary(ids["demo"])["state"] == "completed"
    await runner.close()
    store.close()


async def test_migrated_run_keeps_finished_points_and_follows_a_stored_key(tmp_path, grid, monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-dashscope-key")
    path = tmp_path / "legacy.sqlite3"
    store = Store(path)
    run_id = store.create(grid, "demo", 2, 3)
    store.set_state(run_id, "running")
    done = store.claim(run_id)
    store.settle(done, {"status": "ok", "label": 0, "answer": "Water", "response_text": "{\"kept\": true}",
                        "input_tokens": 51, "output_tokens": 1}, .1)
    interrupted = store.claim(run_id)
    with store.db:
        # Left in the "running" state, as after a crash of the previous release.
        store.db.execute("UPDATE runs SET mode='api', config=? WHERE id=?",
                         (json.dumps(LEGACY["chat"][1]), run_id))
    store.close()

    keys = []

    def handler(request):
        keys.append(request.headers.get("Authorization"))
        return httpx.Response(200, json={"choices": [{"message": {"content": "Land"}, "finish_reason": "stop"}]})

    store = Store(path)
    store.recover()
    # A key stored on the migrated record takes precedence over the old environment variable.
    store.save_provider({"api_key": "stored-dashscope-key"}, "chat")
    runner = Runner(store, mock_client(handler))
    runner.start(run_id)
    await runner.task
    assert keys == ["Bearer stored-dashscope-key"]
    points = {point["idx"]: point for point in store.points(run_id)}
    assert points[done["idx"]]["request_id"] == done["request_id"] and points[done["idx"]]["answer"] == "Water"
    assert store.request(done["request_id"])["response"] == {"kept": True}
    assert points[interrupted["idx"]]["status"] == "interrupted"
    assert points[interrupted["idx"]]["error"] == "Service interrupted; outcome unknown; not retried"
    summary = store.summary(run_id)
    assert summary["state"] == "needs_attention" and summary["valid"] == 2 and summary["errors"] == 1
    assert summary["tokens"] == 52
    await runner.close()
    store.close()


@pytest.mark.parametrize("config", [{"provider": "chat"}, {"provider": None}, {"provider": ""}, {}])
def test_minimal_legacy_configs_become_chat_runs(tmp_path, grid, config):
    path = tmp_path / "legacy.sqlite3"
    ids = legacy_database(path, grid, {"run": ("api", {"model": "qwen3.7-flash", **config})}, limit=1)
    store = Store(path)
    migrated = store.summary(ids["run"])["config"]
    assert migrated["provider"]["id"] == "chat" and migrated["purpose"] == "evaluation"
    assert migrated["params"] == {"temperature": 1.0, "extra_body": {"enable_thinking": False}}
    store.close()
