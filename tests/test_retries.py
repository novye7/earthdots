import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import add_provider, api_provider, make_app, mock_client, problem, settled

from earthdots.errors import Problem
from earthdots.runner import Runner
from earthdots.store import Store


def reply(answer='Water'):
    return httpx.Response(200, json={'choices': [{'message': {'content': answer}, 'finish_reason': 'stop'}],
                                    'usage': {'prompt_tokens': 51, 'completion_tokens': 1}})


def api_run(store, grid, limit, **options):
    return store.create(grid, 'api', 2, limit, model='custom', provider=add_provider(store), **options)


@pytest.mark.parametrize('failure', ['invalid', 'timeout', '429', '503', '409', '529'])
async def test_retry_recovers_and_keeps_every_attempt(tmp_path, grid, failure):
    store = Store(tmp_path / 'db')
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            if failure == 'timeout':
                raise httpx.ReadTimeout('secret transport', request=request)
            if failure == 'invalid':
                return reply('Probably water.')
            return httpx.Response(int(failure), json={'error': {'code': 'Unavailable'}})
        return reply()

    runner = Runner(store, mock_client(handler, retry_delay=.001))
    rid = api_run(store, grid, 1, auto_retries=2)
    runner.start(rid)
    await runner.task
    result = store.summary(rid)
    assert result['state'] == 'completed' and result['valid'] == 1 and result['errors'] == 0
    assert result['attempts'] == 2 and result['retries'] == 1 and result['first_attempt_errors'] == 1
    assert calls[0] == calls[1]
    assert result['tokens'] == (104 if failure == 'invalid' else 52)
    assert store.total_live_tokens() == result['tokens']
    records = store.attempts_for_point(rid, store.points(rid)[0]['idx'])
    assert [r['attempt'] for r in records] == [1, 2]
    assert records[0]['status'] != 'ok' and records[1]['status'] == 'ok'
    assert records[0]['error'] == {'invalid': 'No valid Land / Water answer',
                                   'timeout': 'ReadTimeout · outcome unknown'}.get(
                                       failure, f'HTTP {failure} · Request failed')
    assert len(list(store.export(rid))) == 3
    assert 'secret transport' not in ''.join(store.export(rid))
    await runner.close()
    store.close()


async def test_retry_is_bounded_and_manual_repair_never_repeats_success(tmp_path, grid):
    store = Store(tmp_path / 'db')
    failing = True
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        return reply('Water.' if failing and count != 1 else 'Water')

    runner = Runner(store, mock_client(handler, retry_delay=.001))
    rid = api_run(store, grid, 2, auto_retries=2)
    runner.start(rid)
    await runner.task
    assert count == 4 and store.summary(rid)['state'] == 'needs_attention'
    success = next(p for p in store.points(rid) if p['status'] == 'ok')['request_id']
    failing = False
    assert store.retry_failed(rid) == 1
    runner.start(rid, retry_only=True)
    await runner.task
    assert count == 5 and store.summary(rid)['state'] == 'completed'
    assert any(p['request_id'] == success for p in store.points(rid))
    assert store.summary(rid)['tokens'] == 260
    with pytest.raises(Problem) as nothing:
        store.retry_failed(rid)
    assert nothing.value.code == 'nothing_to_retry' and nothing.value.status == 409
    await runner.close()
    store.close()


@pytest.mark.parametrize('status', [400, 429, 503])
async def test_arrearage_stops_and_manual_retry_does_not_claim_pending(tmp_path, grid, status):
    store = Store(tmp_path / 'db')
    arrearage = True
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        if arrearage:
            return httpx.Response(status, json={'error': {
                'code': 'Arrearage', 'message': 'Access denied, please make sure your account is in good standing.'}})
        return reply()

    runner = Runner(store, mock_client(handler, retry_delay=.001))
    rid = api_run(store, grid, 10, auto_retries=2)
    runner.start(rid)
    await runner.task
    # A billing failure is never retried automatically, even when it arrives as a 429 or 5xx.
    assert calls == 1 and store.summary(rid)['state'] == 'paused'
    assert store.points(rid)[0]['error'] == (
        f'HTTP {status} · Access denied, please make sure your account is in good standing.')
    arrearage = False
    store.retry_failed(rid)
    runner.start(rid, retry_only=True)
    await runner.task
    assert calls == 2 and store.summary(rid)['processed'] == 1
    assert store.summary(rid)['state'] == 'paused'
    await runner.close()
    store.close()


async def test_pause_interrupts_retry_delay_and_restart_keeps_budget(tmp_path, grid):
    path = tmp_path / 'db'
    store = Store(path)
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(429)
    runner = Runner(store, mock_client(handler, retry_delay=60))
    rid = api_run(store, grid, 1, auto_retries=2)
    runner.start(rid)
    while not calls:
        await asyncio.sleep(.001)
    await asyncio.wait_for(runner.close(), .5)
    assert len(calls) == 1 and store.points(rid)[0]['status'] == 'retry_wait'
    store.close()
    store = Store(path)
    row = store.db.execute('SELECT attempts,max_attempts FROM points').fetchone()
    assert tuple(row) == (1, 3)
    store.close()


async def test_busy_and_finished_runs_cannot_be_started(store, grid):
    release = asyncio.Event()

    async def handler(request):
        await release.wait()
        return reply()

    runner = Runner(store, mock_client(handler))
    first, second = api_run(store, grid, 1), api_run(store, grid, 1)
    runner.start(first)
    with pytest.raises(Problem) as busy:
        runner.start(second)
    assert busy.value.code == 'busy' and busy.value.status == 409
    with pytest.raises(Problem) as active:
        store.retry_failed(first)
    assert active.value.code == 'pause_first' and active.value.status == 409
    with pytest.raises(Problem) as undeletable:
        store.delete_run(first)
    assert undeletable.value.code == 'pause_first'
    release.set()
    await runner.task
    assert store.summary(first)['state'] == 'completed'
    with pytest.raises(Problem) as finished:
        runner.start(first)
    assert finished.value.code == 'not_resumable' and finished.value.status == 409
    assert store.summary(second)['state'] == 'paused' and store.summary(second)['processed'] == 0
    await runner.close()


def test_legacy_database_migration_preserves_ids_raw_replies_and_usage(tmp_path, grid):
    path = tmp_path / 'db'
    store = Store(path)
    rid = api_run(store, grid, 1)
    store.set_state(rid, 'running')
    point = store.claim(rid)
    store.settle(point, {'status': 'invalid', 'response_text': 'original', 'input_tokens': 51, 'output_tokens': 3}, .1)
    store.set_state(rid, 'completed')
    with store.db:
        store.db.execute('''CREATE TABLE legacy_requests AS SELECT id,run_id,point_idx,started,finished,status,
          request_json,response_text,response_headers,http_status,error FROM requests''')
        store.db.execute('DROP TABLE requests')
        store.db.execute('ALTER TABLE legacy_requests RENAME TO requests')
        for col in ('attempts', 'max_attempts', 'retry_at'):
            store.db.execute(f'ALTER TABLE points DROP COLUMN {col}')
    store.close()
    store = Store(path)
    record = store.request(point['request_id'])
    assert record['response_text'] == 'original' and record['attempt'] == 1
    assert store.total_live_tokens() == 54
    assert store.summary(rid)['state'] == 'needs_attention'
    store.close()
    # Migration is idempotent.
    store = Store(path)
    assert store.total_live_tokens() == 54
    store.close()


def test_retry_api_repairs_only_failed_points_and_stream_finishes(tmp_path):
    calls = []
    failing = True

    def handler(request):
        calls.append(json.loads(request.content))
        return reply('Water.' if failing and len(calls) != 1 else 'Water')

    with TestClient(make_app(tmp_path, handler, retry_delay=.001)) as client:
        live = {'mode': 'api', 'provider_id': api_provider(client), 'model': 'some-model', 'limit': 2}
        for value in (-1, 4, True, '2'):
            assert client.post('/api/runs', json={'limit': 1, 'auto_retries': value}).status_code == 422
        created = client.post('/api/runs', json=live)
        assert created.status_code == 201 and created.json()['config']['auto_retries'] == 2
        rid = created.json()['id']
        before = settled(client, rid)
        assert before['run']['state'] == 'needs_attention' and len(calls) == 4
        good = next(p for p in before['points'] if p['status'] == 'ok')
        bad = next(p for p in before['points'] if p['status'] != 'ok')
        assert bad['error'] == 'No valid Land / Water answer'
        assert len(client.get(f"/api/runs/{rid}/points/{bad['idx']}/attempts").json()) == 3
        assert 'needs_attention' in client.get(f'/api/runs/{rid}/events').text
        failing = False
        assert client.post(f'/api/runs/{rid}/retry').status_code == 200
        after = settled(client, rid)
        assert after['run']['state'] == 'completed' and len(calls) == 5
        assert next(p for p in after['points'] if p['idx'] == good['idx'])['request_id'] == good['request_id']
        assert after['run']['tokens'] == 260
        assert len(client.get(f'/api/runs/{rid}/export').text.splitlines()) == 6
        problem(client.post(f'/api/runs/{rid}/retry'), 409, 'nothing_to_retry')
        problem(client.post('/api/runs/missing/retry'), 404, 'not_found')
