import asyncio
import json

import httpx
import pytest
from helpers import BASE_URL, add_provider, mock_client

from earthdots.config import DEMO_PROVIDER
from earthdots.runner import Runner, parse_response
from earthdots.store import Store


def body(answer="Water", finish="stop"):
    return {"id": "test-response", "model": "qwen3.7-flash",
            "choices": [{"message": {"content": answer}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 51, "completion_tokens": 1, "total_tokens": 52},
            "extra_provider_field": {"preserve": True}}


async def test_single_request_payload_and_lossless_reply(store, grid):
    sent = []
    async def handler(request):
        sent.append((str(request.url), request.headers.get("Authorization"), json.loads(request.content)))
        return httpx.Response(200, json=body(), headers={"x-request-id": "provider-123"})
    runner = Runner(store, mock_client(handler))
    provider = add_provider(store, api_key="test-key", extra_body={"enable_thinking": False})
    run_id = store.create(grid, "api", 2, 1, model="qwen3.7-flash", provider=provider)
    runner.start(run_id)
    await runner.task
    assert len(sent) == 1
    url, authorization, payload = sent[0]
    assert url == BASE_URL + "/chat/completions" and authorization == "Bearer test-key"
    assert set(payload) == {"model", "messages", "temperature", "enable_thinking"}
    assert payload["temperature"] == 1.0
    assert payload["enable_thinking"] is False
    assert payload["model"] == "qwen3.7-flash"
    assert len(payload["messages"]) == 1
    assert payload["messages"][0]["content"].startswith("If this location is over land, say 'Land'.")
    summary = store.summary(run_id)
    assert summary["state"] == "completed"
    assert summary["tokens"] == 52 and summary["processed"] == 1
    record = store.request(store.points(run_id)[0]["request_id"])
    assert record["response"] == body()
    assert record["response_headers"]["x-request-id"] == "provider-123"
    assert record["request"] == payload
    exported = "".join(store.export(run_id))
    assert "test-key" not in exported and "Authorization" not in exported
    assert json.loads(exported.splitlines()[1])["response"]["extra_provider_field"]["preserve"]
    await runner.close()


async def test_pause_finishes_in_flight_and_resume_never_repeats(store, grid):
    entered, release = asyncio.Event(), asyncio.Event()
    sent = []
    async def handler(request):
        sent.append(request.content)
        entered.set()
        await release.wait()
        return httpx.Response(200, json=body())
    runner = Runner(store, mock_client(handler))
    run_id = store.create(grid, "api", 2, 3, model="some-model", provider=add_provider(store))
    runner.start(run_id)
    await entered.wait()
    assert store.points(run_id)[0]["status"] == "in_flight"
    runner.pause(run_id)
    assert store.summary(run_id)["state"] == "pausing"
    release.set()
    await runner.task
    paused = store.summary(run_id)
    assert paused["state"] == "paused" and paused["processed"] == 1
    cursor = paused["revision"]
    runner.start(run_id)
    await runner.task
    assert len(sent) == len(set(sent)) == 3
    assert store.summary(run_id)["processed"] == 3
    assert len(store.points(run_id, since=cursor)) == 2
    await runner.close()


async def test_rate_limit_pauses_without_retry_or_extra_spend(store, grid):
    calls = []
    async def handler(request):
        calls.append(1)
        return httpx.Response(429, text='{"error":{"code":"Throttling"}}')
    runner = Runner(store, mock_client(handler))
    run_id = store.create(grid, "api", 2, 10, model="some-model", provider=add_provider(store))
    runner.start(run_id)
    await runner.task
    assert len(calls) == 1
    result = store.summary(run_id)
    assert result["state"] == "paused" and result["errors"] == 1
    assert result["valid"] == 0 and result["accuracy"] is None
    assert result["unknown_usage"] == 1
    point = store.points(run_id)[0]
    assert point["error"] == "HTTP 429 · Request failed"
    assert store.request(point["request_id"])["response_text"] == '{"error":{"code":"Throttling"}}'
    await runner.close()


async def test_transport_failure_is_preserved_and_not_retried(store, grid):
    async def handler(request):
        raise httpx.ReadTimeout("unsafe exception detail", request=request)
    runner = Runner(store, mock_client(handler))
    run_id = store.create(grid, "api", 2, 2, model="some-model", provider=add_provider(store))
    runner.start(run_id)
    await runner.task
    result = store.points(run_id)
    assert len(result) == 1 and result[0]["status"] == "error"
    assert "ReadTimeout" in result[0]["error"]
    assert "unsafe exception" not in result[0]["error"]
    assert result[0]["error"] == "ReadTimeout · outcome unknown"
    await runner.close()


async def test_provider_error_message_is_stored_truncated_and_the_reply_kept_whole(store, grid):
    message = "The model `some-model` does not exist or you do not have access to it. " * 6
    reply = json.dumps({"error": {"message": message, "type": "invalid_request_error", "code": "model_not_found"}})
    async def handler(request):
        return httpx.Response(404, text=reply)
    runner = Runner(store, mock_client(handler))
    run_id = store.create(grid, "api", 2, 3, model="some-model", provider=add_provider(store), auto_retries=2)
    runner.start(run_id)
    await runner.task
    point = store.points(run_id)[0]
    assert len(message) > 200
    assert point["status"] == "error" and point["error"] == "HTTP 404 · " + message[:200]
    assert point["attempts"] == 1 and store.summary(run_id)["state"] == "paused"
    record = store.request(point["request_id"])
    assert record["error"] == point["error"] and record["http_status"] == 404
    assert record["response_text"] == reply
    await runner.close()


async def test_restart_does_not_reissue_ambiguous_request(tmp_path, grid):
    path = tmp_path / "db.sqlite3"
    first = Store(path)
    run_id = first.create(grid, "demo", 2, 2)
    first.set_state(run_id, "running")
    uncertain = first.claim(run_id)
    first.close()
    second = Store(path)
    second.recover()
    assert second.summary(run_id)["state"] == "paused"
    assert second.points(run_id)[0]["status"] == "interrupted"
    assert second.points(run_id)[0]["error"] == "Service interrupted; outcome unknown; not retried"
    runner = Runner(second, mock_client(demo_delay=0))
    runner.start(run_id)
    await runner.task
    records = [json.loads(line) for line in second.export(run_id)]
    requests = [r for r in records if r["type"] == "request"]
    assert len(requests) == 2
    assert sum(r["point_idx"] == uncertain["idx"] for r in requests) == 1
    assert second.summary(run_id)["errors"] == 1
    await runner.close()
    second.close()


@pytest.mark.parametrize("answer,finish", [("Water, probably", "stop"), ("Land", "length"),
                                         (None, "stop"), ("", "stop"), ("Land.", "stop"),
                                         ("Water", "content_filter")])
def test_invalid_is_not_water_and_tokens_are_retained(answer, finish):
    result = parse_response(json.dumps(body(answer, finish)), 200, {})
    assert result["status"] == "invalid" and "label" not in result
    assert result["error"] == "No valid Land / Water answer" and result["retryable"] is True
    assert result["input_tokens"] == 51


def test_bad_json_is_preserved():
    result = parse_response("{broken", 200, {})
    assert result["response_text"] == "{broken" and result["status"] == "invalid"
    assert result["error"] == "Malformed response"


async def test_simulator_never_contacts_provider(store, grid):
    async def forbidden(request):
        pytest.fail("Simulator attempted a network request")
    runner = Runner(store, mock_client(forbidden, demo_delay=0))
    # A simulation ignores any model or provider it is given, even one that does not exist.
    run_id = store.create(grid, "demo", 10, 20, model="some-model", provider="missing")
    runner.start(run_id)
    await runner.task
    result = store.summary(run_id)
    assert result["processed"] == 20 and result["tokens"] == 0 and result["valid"] == 20
    assert result["config"]["model"] == "simulation" and result["config"]["provider"] == DEMO_PROVIDER
    assert DEMO_PROVIDER == {"id": "demo", "name": "Simulation", "kind": "demo", "base_url": ""}
    await runner.close()
