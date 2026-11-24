import json

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import add_provider, api_provider, forbidden, make_app, mock_client, problem, settled

from earthdots.catalog import ModelCatalog
from earthdots.config import DEMO_PROVIDER, coordinate, request_body, validate_model
from earthdots.runner import Runner, parse_systemone
from earthdots.store import Store

TYPESAFE_URL = "https://typesafe.example/v1"


def systemone_reply(choice="Land", confidence=0.79, p_land=0.89, usage=True):
    body = {"model": "jev-1.13.0",
            "answers": {"terrain": {"type": "choice", "choice": choice, "confidence": confidence,
                                    "probabilities": {"Land": p_land, "Water": round(1 - p_land, 2)}}}}
    if usage:
        body["usage"] = {"input_tokens": 358, "output_tokens": 31}
    return body


def typesafe_runner(store, handler):
    """A runner plus the ID of a System One provider; a chat provider with its own key sits beside it."""
    add_provider(store, name="Chat", api_key="chat-key")
    provider = add_provider(store, name="Jev", kind="systemone", base_url=TYPESAFE_URL, api_key="ts-key")
    return Runner(store, mock_client(handler, retry_delay=.001)), provider


@pytest.mark.parametrize("choice,label", [("Land", 1), ("Water", 0)])
async def test_systemone_run_sends_frozen_body_and_persists_scores(store, grid, choice, label):
    sent = []

    async def handler(request):
        sent.append((str(request.url), request.headers.get("Authorization"), json.loads(request.content)))
        return httpx.Response(200, json=systemone_reply(choice))

    runner, provider = typesafe_runner(store, handler)
    # Sampling parameters belong to chat completions; a System One run neither sends nor records them.
    run_id = store.create(grid, "api", 2, 1, model="jev-latest", provider=provider,
                          temperature=0.2, extra_body={"enable_thinking": False})
    runner.start(run_id)
    await runner.task
    assert len(sent) == 1
    url, authorization, body = sent[0]
    assert url == "https://typesafe.example/v1/systemone" and authorization == "Bearer ts-key"
    point = store.points(run_id)[0]
    config = store.summary(run_id)["config"]
    assert body == request_body(point["lat"], point["lon"], config)
    assert set(body) == {"model", "state", "questions"} and body["model"] == "jev-latest"
    assert body["state"] == f"A location on Earth's surface: {coordinate(point['lat'], point['lon'])}"
    assert set(body["questions"]["terrain"]["criteria"]) == {"Land", "Water"}
    assert config["provider"] == {"id": provider, "name": "Jev", "kind": "systemone", "base_url": TYPESAFE_URL}
    assert config["model"] == "jev-latest"
    assert "temperature" not in config and "prompt" not in config and "enable_thinking" not in config
    assert "params" not in config
    assert config["state"] == "A location on Earth's surface: {coordinate}"
    assert config["instructions"] == "Is this location over land or over water?"
    assert point["status"] == "ok" and point["label"] == label and point["answer"] == choice
    assert point["p_land"] == pytest.approx(0.89) and point["confidence"] == pytest.approx(0.79)
    assert point["input_tokens"] == 358 and point["output_tokens"] == 31
    assert store.summary(run_id)["tokens"] == 389
    exported = json.loads("".join(store.export(run_id)).splitlines()[1])
    assert exported["response"]["answers"]["terrain"]["confidence"] == 0.79
    await runner.close()


async def test_demo_run_keeps_scores_null(store, grid):
    runner, provider = typesafe_runner(store, forbidden)
    runner.client.settings.demo_delay = 0
    # A simulation ignores the provider it is given and records itself as the demo provider.
    run_id = store.create(grid, "demo", 2, 3, provider=provider, model="jev-latest")
    runner.start(run_id)
    await runner.task
    points = store.points(run_id)
    config = store.summary(run_id)["config"]
    assert config["provider"] == DEMO_PROVIDER and config["model"] == "simulation"
    assert "state" not in config and "params" not in config
    assert len(points) == 3 and all(point["status"] == "ok" for point in points)
    assert all(point["p_land"] is None and point["confidence"] is None for point in points)
    await runner.close()


@pytest.mark.parametrize("status,payload,error", [
    (422, {"detail": "upstream_error"}, "HTTP 422 · upstream_error"),
    (401, {"error": {"message": "Invalid token", "type": "new_api_error"}}, "HTTP 401 · Invalid token"),
    (400, {"error": {"message": "field questions is required", "type": "new_api_error"}},
     "HTTP 400 · field questions is required"),
])
async def test_contract_and_key_errors_are_fatal(store, grid, status, payload, error):
    calls = []

    async def handler(request):
        calls.append(1)
        return httpx.Response(status, json=payload)

    runner, provider = typesafe_runner(store, handler)
    run_id = store.create(grid, "api", 2, 5, model="jev-latest", provider=provider, auto_retries=2)
    runner.start(run_id)
    await runner.task
    result = store.summary(run_id)
    assert len(calls) == 1 and result["state"] == "paused" and result["errors"] == 1
    assert store.points(run_id)[0]["error"] == error
    record = store.request(store.points(run_id)[0]["request_id"])
    assert record["http_status"] == status and record["response"] == payload
    await runner.close()


async def test_rate_limit_is_retried_on_systemone(store, grid):
    calls = []

    async def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"message": "rate limited", "type": "new_api_error"}})
        return httpx.Response(200, json=systemone_reply("Land"))

    runner, provider = typesafe_runner(store, handler)
    run_id = store.create(grid, "api", 2, 1, model="jev-latest", provider=provider, auto_retries=2)
    runner.start(run_id)
    await runner.task
    result = store.summary(run_id)
    assert len(calls) == 2 and result["state"] == "completed" and result["valid"] == 1
    assert result["retries"] == 1 and result["tokens"] == 389
    await runner.close()


async def test_missing_usage_stays_ok_and_counts_unknown(store, grid):
    async def handler(request):
        return httpx.Response(200, json=systemone_reply("Land", usage=False))

    runner, provider = typesafe_runner(store, handler)
    run_id = store.create(grid, "api", 2, 1, model="jev-preview", provider=provider)
    runner.start(run_id)
    await runner.task
    point = store.points(run_id)[0]
    result = store.summary(run_id)
    assert point["status"] == "ok" and point["p_land"] == pytest.approx(0.89)
    assert point["input_tokens"] is None and point["output_tokens"] is None
    assert result["unknown_usage"] == 1 and result["tokens"] == 0
    await runner.close()


@pytest.mark.parametrize("payload,error", [
    ('{"answers": {"terrain": {"choice": "Landmass"}}}', "No valid Land / Water answer"),
    ('{"answers": {"terrain": {"choice": ["Land"]}}}', "No valid Land / Water answer"),
    ('{"answers": {}}', "Malformed response"),
    ('{"answers": {"terrain": {}}}', "Malformed response"),
    ('{broken', "Malformed response"),
])
def test_malformed_systemone_replies_are_invalid(payload, error):
    result = parse_systemone(payload, 200, {})
    assert result["status"] == "invalid" and result["retryable"] is True
    assert result["error"] == error and result["p_land"] is None and result["confidence"] is None


def test_scores_are_optional_and_type_checked():
    body = {"answers": {"terrain": {"choice": "water", "confidence": "high", "probabilities": ["Land"]}}}
    result = parse_systemone(json.dumps(body), 200, {})
    assert result["status"] == "ok" and result["label"] == 0 and result["answer"] == "water"
    assert result["confidence"] is None and result["p_land"] is None


async def test_typesafe_run_requires_its_own_key(store, grid, monkeypatch):
    # Formerly a missing key refused to start. Keys are optional now, so the guarantee that remains is
    # isolation: each run authenticates with its own provider's key, or with nothing at all.
    monkeypatch.setenv("TYPESAFE_API_KEY", "env-ts-key")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-chat-key")
    sent = []

    async def handler(request):
        sent.append((request.url.path, request.headers.get("Authorization")))
        if request.url.path.endswith("/systemone"):
            return httpx.Response(200, json=systemone_reply())
        return httpx.Response(200, json={"choices": [{"message": {"content": "Land"}, "finish_reason": "stop"}]})

    runner, typesafe = typesafe_runner(store, handler)
    chat = add_provider(store, name="Other chat", api_key="other-chat-key")
    keyless = add_provider(store, name="Keyless Jev", kind="systemone", base_url=TYPESAFE_URL, api_key="")
    from_env = add_provider(store, name="Env Jev", kind="systemone", base_url=TYPESAFE_URL, api_key="",
                            key_env="TYPESAFE_API_KEY")
    for provider, model in ((typesafe, "jev-latest"), (chat, "some-model"), (keyless, "jev-latest"),
                            (from_env, "jev-latest")):
        runner.start(store.create(grid, "api", 2, 1, model=model, provider=provider))
        await runner.task
    assert sent == [("/v1/systemone", "Bearer ts-key"), ("/v1/chat/completions", "Bearer other-chat-key"),
                    ("/v1/systemone", None), ("/v1/systemone", "Bearer env-ts-key")]
    await runner.close()


def test_legacy_points_columns_migrate_and_old_rows_stay_readable(tmp_path, grid):
    path = tmp_path / "legacy.sqlite3"
    store = Store(path)
    run_id = store.create(grid, "api", 2, 1, model="some-model", provider=add_provider(store))
    store.set_state(run_id, "running")
    point = store.claim(run_id)
    store.settle(point, {"status": "ok", "label": 1, "answer": "Land",
                         "input_tokens": 51, "output_tokens": 1}, .1)
    with store.db:
        for column in ("p_land", "confidence"):
            store.db.execute(f"ALTER TABLE points DROP COLUMN {column}")
    store.close()
    store = Store(path)
    migrated = store.points(run_id)[0]
    assert migrated["label"] == 1 and migrated["answer"] == "Land"
    assert migrated["p_land"] is None and migrated["confidence"] is None
    store.close()


async def test_catalog_tags_providers_and_filters_systemone_family():
    def handler(request):
        if request.url.host == "typesafe.example":
            assert request.headers["Authorization"] == "Bearer ts-key"
            return httpx.Response(200, json={"data": [
                {"id": "jev-latest", "owned_by": "TypeSafe", "supported_endpoint_types": ["typesafe-systemone"]},
                {"id": "jev-preview", "owned_by": "TypeSafe", "supported_endpoint_types": ["typesafe-systemone"]},
                {"id": "typesafe-embed", "supported_endpoint_types": ["openai-embedding"]},
                {"id": "untagged-direct-model"},
            ]})
        assert request.headers["Authorization"] == "Bearer chat-key"
        return httpx.Response(200, json={"data": [{"id": "qwen3.7-flash"}, {"id": "qwen-image"}]})

    client = mock_client(handler)
    catalog = ModelCatalog(client)
    # Listings are per provider now; each is filtered by its own kind and sent with its own key.
    chat = await catalog.get({"id": "chat", "kind": "openai", "base_url": "https://chat.example/v1"}, "chat-key")
    typesafe = await catalog.get({"id": "ts", "kind": "systemone", "base_url": TYPESAFE_URL}, "ts-key")
    assert chat == {"provider_id": "chat", "models": [{"id": "qwen3.7-flash"}]}
    # A direct System One endpoint lists IDs without endpoint tags; those are kept.
    assert typesafe == {"provider_id": "ts", "models": [{"id": "jev-latest"}, {"id": "jev-preview"},
                                                        {"id": "untagged-direct-model"}]}
    await client.close()


async def test_catalog_skips_typesafe_without_key():
    # There is no combined listing to skip a provider from any more: a keyless provider is listed on
    # request, without credentials, and only its own endpoint is contacted.
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        assert "Authorization" not in request.headers
        return httpx.Response(200, json={"data": [{"id": "jev-latest"}]})

    client = mock_client(handler)
    result = await ModelCatalog(client).get({"id": "ts", "kind": "systemone", "base_url": TYPESAFE_URL}, "")
    assert result == {"provider_id": "ts", "models": [{"id": "jev-latest"}]}
    assert hosts == ["typesafe.example"]
    await client.close()


def test_api_accepts_provider_and_guards_per_provider_keys(tmp_path):
    sent = []

    def handler(request):
        sent.append((request.url.path, request.headers.get("Authorization")))
        return httpx.Response(422, json={"detail": "upstream_error"})

    with TestClient(make_app(tmp_path, handler, live_point_limit=2, demo_delay=0)) as client:
        api_provider(client, name="Chat", api_key="chat-key-0123456789")
        typesafe = api_provider(client, name="Jev", kind="systemone", base_url=TYPESAFE_URL,
                                api_key="ts-key-0123456789")
        listed = client.get("/api/providers").json()
        assert [(item["name"], item["kind"], item["key_source"]) for item in listed] == [
            ("Chat", "openai", "stored"), ("Jev", "systemone", "stored")]
        for model in ("jev-latest", "jev-preview"):
            assert validate_model(model) == model
        assert client.post("/api/runs", json={"provider": "postgres"}).status_code == 422
        problem(client.post("/api/runs", json={"mode": "api", "provider_id": "postgres", "model": "jev-latest",
                                               "limit": 1}), 404, "provider_missing")
        live = {"mode": "api", "provider_id": typesafe, "model": "jev-latest", "limit": 1}
        created = client.post("/api/runs", json=live)
        assert created.status_code == 201 and created.json()["config"]["provider"] == {
            "id": typesafe, "name": "Jev", "kind": "systemone", "base_url": TYPESAFE_URL}
        first = settled(client, created.json()["id"])
        assert first["points"][0]["error"] == "HTTP 422 · upstream_error"
        assert sent[-1] == ("/v1/systemone", "Bearer ts-key-0123456789")
        # Removing the key no longer blocks new runs or repairs: requests go out unauthenticated
        # instead of borrowing the chat provider's key.
        cleared = client.patch(f"/api/providers/{typesafe}", json={"api_key": ""})
        assert cleared.status_code == 200 and cleared.json()["key_source"] is None
        allowed = client.post("/api/runs", json=live)
        assert allowed.status_code == 201
        settled(client, allowed.json()["id"])
        assert len(sent) == 2 and sent[-1] == ("/v1/systemone", None)
        repaired = client.post(f"/api/runs/{created.json()['id']}/retry")
        assert repaired.status_code == 200
        settled(client, created.json()["id"])
        assert len(sent) == 3 and sent[-1] == ("/v1/systemone", None)
        assert client.patch(f"/api/providers/{typesafe}", json={"api_key": "ts-key-0123456789"}).status_code == 200
        demo = client.post("/api/runs", json={"mode": "demo", "limit": 2})
        assert demo.json()["config"]["provider"] == DEMO_PROVIDER
        settled(client, demo.json()["id"])
        probe = client.post("/api/model-tests", json={"model": "jev-preview", "provider_id": typesafe})
        assert probe.status_code == 201 and probe.json()["config"]["provider"]["id"] == typesafe
        settled(client, probe.json()["id"])
        assert len(sent) == 4 and sent[-1] == ("/v1/systemone", "Bearer ts-key-0123456789")
