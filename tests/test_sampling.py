import json
import random

import httpx
import pytest
from helpers import add_provider, mock_client

from earthdots.config import request_body
from earthdots.grid import location
from earthdots.runner import Runner
from earthdots.store import Store


@pytest.mark.parametrize("step", [1, 2, 5, 10])
def test_full_grid_is_a_persisted_random_permutation(tmp_path, grid, step):
    path = tmp_path / "sampling.sqlite3"
    store = Store(path)
    run_id = store.create(grid, "demo", step, None)
    total = (180 // step) * (360 // step)
    rows = store.db.execute(
        "SELECT idx,ordinal,lat,lon FROM points WHERE run_id=? ORDER BY ordinal", (run_id,)
    ).fetchall()
    order = [row["idx"] for row in rows]
    assert len(order) == len(set(order)) == total
    assert set(order) == set(range(total))
    assert order != list(range(total))
    assert [row["ordinal"] for row in rows] == list(range(total))
    assert [(row["lat"], row["lon"]) for row in rows] == [location(idx, step) for idx in order]
    seed = store.summary(run_id)["config"]["seed"]
    reproduced = list(range(total))
    random.Random(seed).shuffle(reproduced)
    assert order == reproduced
    store.close()

    reopened = Store(path)
    reopened.recover()
    assert [row[0] for row in reopened.db.execute(
        "SELECT idx FROM points WHERE run_id=? ORDER BY ordinal", (run_id,)
    )] == order
    assert reopened.summary(run_id)["total"] == total
    reopened.close()


async def test_full_grid_requests_exactly_once_after_pause_and_restart(tmp_path, grid):
    path = tmp_path / "resume.sqlite3"
    store = Store(path)
    run_id = store.create(grid, "api", 10, None, model="some-model", provider=add_provider(store))
    config = store.summary(run_id)["config"]
    order = [row[0] for row in store.db.execute(
        "SELECT idx FROM points WHERE run_id=? ORDER BY ordinal", (run_id,)
    )]
    sent = []

    async def handler(request):
        sent.append(json.loads(request.content))
        if len(sent) == 17:
            runner.pause(run_id)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "Water"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 51, "completion_tokens": 1},
        })

    runner = Runner(store, mock_client(handler))
    runner.start(run_id)
    await runner.task
    assert store.summary(run_id)["state"] == "paused"
    assert store.summary(run_id)["processed"] == 17
    await runner.close()
    store.close()

    store = Store(path)
    store.recover()
    runner = Runner(store, mock_client(handler))
    runner.start(run_id)
    await runner.task
    summary = store.summary(run_id)
    assert summary["state"] == "completed"
    assert summary["processed"] == summary["valid"] == summary["total"] == 648
    assert summary["config"] == config
    assert sent == [request_body(*location(idx, 10), config) for idx in order]
    assert len({json.dumps(payload, sort_keys=True) for payload in sent}) == 648
    records = [json.loads(line) for line in store.export(run_id)][1:]
    assert [record["point_idx"] for record in records] == order
    assert all(record["status"] == "ok" and record["response"] for record in records)
    await runner.close()
    store.close()
