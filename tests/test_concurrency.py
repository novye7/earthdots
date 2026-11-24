import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import add_provider, make_app, mock_client

from earthdots.config import request_body
from earthdots.runner import Runner
from earthdots.store import Store


class ControlledHTTP:
    def __init__(self):
        self.calls = []
        self.ready = asyncio.Queue()
        self.active = 0
        self.peak = 0

    async def __call__(self, request):
        future = asyncio.get_running_loop().create_future()
        self.calls.append((json.loads(request.content), future))
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.ready.put_nowait(len(self.calls) - 1)
        try:
            return await future
        finally:
            self.active -= 1

    async def entered(self, count):
        return [await asyncio.wait_for(self.ready.get(), 3) for _ in range(count)]

    def finish(self, index, status=200):
        payload, future = self.calls[index]
        future.set_result(httpx.Response(status, json={
            "id": str(index), "echo_prompt": payload["messages"][0]["content"],
            "choices": [{"message": {"content": "Land" if index % 2 else "Water"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 51, "completion_tokens": 1},
        }))


@pytest.fixture
def environment(store, grid):
    return store, grid


def make_runner(store, handler):
    return Runner(store, mock_client(handler))


def api_run(store, grid, step, limit, **options):
    return store.create(grid, "api", step, limit, model="some-model", provider=add_provider(store), **options)


async def test_bounded_concurrency_and_out_of_order_replies(environment):
    store, grid = environment
    handler = ControlledHTTP()
    runner = make_runner(store, handler)
    run_id = api_run(store, grid, 2, 12, concurrency=3)
    runner.start(run_id)
    assert await handler.entered(3) == [0, 1, 2]
    assert store.summary(run_id)["in_flight"] == 3
    # Complete the newest request first; only its slot may be refilled.
    handler.finish(2)
    assert await handler.entered(1) == [3]
    assert handler.peak == 3
    for index in range(3, 12):
        handler.finish(index)
        if index < 11:
            assert await handler.entered(1) == [index + 1]
    handler.finish(1)
    handler.finish(0)
    await asyncio.wait_for(runner.task, 3)
    assert store.summary(run_id)["state"] == "completed"
    assert store.summary(run_id)["tokens"] == 624
    assert len(handler.calls) == 12 and handler.peak == 3
    points = store.points(run_id)
    assert len({p["idx"] for p in points}) == 12
    assert sorted(p["request_id"] for p in points) != [p["request_id"] for p in points]
    config = store.summary(run_id)["config"]
    for point in points:
        record = store.request(point["request_id"])
        expected = request_body(point["lat"], point["lon"], config)
        assert record["response"]["echo_prompt"] == expected["messages"][0]["content"]
        assert point["label"] == int(record["response"]["id"]) % 2
    await runner.close()


async def test_pause_drains_all_requests_and_restart_preserves_concurrency(tmp_path, grid):
    path = tmp_path / "restart.sqlite3"
    store = Store(path)
    handler = ControlledHTTP()
    runner = make_runner(store, handler)
    run_id = api_run(store, grid, 10, 9, concurrency=3)
    expected = [row[0] for row in store.db.execute(
        "SELECT idx FROM points WHERE run_id=? ORDER BY ordinal", (run_id,))]
    runner.start(run_id)
    await handler.entered(3)
    closing = asyncio.create_task(runner.close())
    await asyncio.sleep(0)
    assert store.summary(run_id)["state"] == "pausing"
    handler.finish(2)
    handler.finish(0)
    await asyncio.sleep(0)
    assert not closing.done()
    handler.finish(1)
    await asyncio.wait_for(closing, 3)
    assert len(handler.calls) == 3 and store.summary(run_id)["processed"] == 3
    store.close()

    store = Store(path)
    store.recover()
    second = ControlledHTTP()
    runner = make_runner(store, second)
    assert store.summary(run_id)["config"]["concurrency"] == 3
    runner.start(run_id)
    for offset in (0, 3):
        assert await second.entered(3) == list(range(offset, offset + 3))
        for index in reversed(range(offset, offset + 3)):
            second.finish(index)
    await asyncio.wait_for(runner.task, 3)
    records = [json.loads(line) for line in store.export(run_id)][1:]
    assert [record["point_idx"] for record in records] == expected
    assert len({record["point_idx"] for record in records}) == 9
    assert all(record["response"] and record["status"] == "ok" for record in records)
    assert store.summary(run_id)["state"] == "completed"
    await runner.close()
    store.close()


@pytest.mark.parametrize("unexpected", [False, True])
async def test_failure_stops_new_claims_and_preserves_sibling_replies(environment, unexpected):
    store, grid = environment
    handler = ControlledHTTP()
    runner = make_runner(store, handler)
    run_id = api_run(store, grid, 2, 10, concurrency=3)
    runner.start(run_id)
    await handler.entered(3)
    if unexpected:
        handler.calls[0][1].set_exception(RuntimeError("test worker failure"))
    else:
        handler.finish(0, status=429)
    await asyncio.sleep(0)
    assert store.summary(run_id)["state"] == "pausing"
    assert not runner.task.done()
    handler.finish(2)
    handler.finish(1)
    if unexpected:
        with pytest.raises(RuntimeError, match="test worker failure"):
            await asyncio.wait_for(runner.task, 3)
    else:
        await asyncio.wait_for(runner.task, 3)
    assert len(handler.calls) == 3
    summary = store.summary(run_id)
    assert summary["state"] == "paused" and summary["valid"] == 2 and summary["errors"] == 1
    assert summary["in_flight"] == 0
    records = [json.loads(line) for line in store.export(run_id)][1:]
    assert all(record["response"] for record in records[1:])
    assert records[0]["status"] == ("interrupted" if unexpected else "error")
    assert records[0]["error"] == ("Service interrupted; outcome unknown; not retried" if unexpected
                                   else "HTTP 429 · Request failed")
    await runner.close()


def test_api_concurrency_validation_and_persistence(tmp_path):
    with TestClient(make_app(tmp_path, demo_delay=0)) as client:
        for concurrency in (0, 101, True, 1.5, "10"):
            assert client.post("/api/runs", json={"mode": "demo", "limit": 6,
                                                  "concurrency": concurrency}).status_code == 422
        response = client.post("/api/runs", json={"mode": "demo", "limit": 6, "concurrency": 100})
        assert response.status_code == 201 and response.json()["config"]["concurrency"] == 100
        assert client.get("/api/config").json()["max_concurrency"] == 100


def test_store_rejects_invalid_concurrency(store, grid):
    for concurrency in (0, 101, True, 1.5, "10"):
        with pytest.raises(ValueError, match="Invalid concurrency"):
            store.create(grid, "demo", 10, 6, concurrency=concurrency)


async def test_legacy_run_without_concurrency_stays_serial(environment):
    store, grid = environment
    run_id = api_run(store, grid, 2, 3)
    config = store.summary(run_id)["config"]
    del config["concurrency"]
    with store.db:
        store.db.execute("UPDATE runs SET config=? WHERE id=?", (json.dumps(config), run_id))
    handler = ControlledHTTP()
    runner = make_runner(store, handler)
    runner.start(run_id)
    for index in range(3):
        assert await handler.entered(1) == [index]
        assert store.summary(run_id)["in_flight"] == 1
        handler.finish(index)
    await asyncio.wait_for(runner.task, 3)
    assert handler.peak == 1 and store.summary(run_id)["state"] == "completed"
    await runner.close()
