import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import add_provider, api_provider, completed, make_app, mock_client, problem

from earthdots.config import Settings
from earthdots.runner import Client, Runner
from earthdots.store import Store


def test_custom_endpoint_probe_and_evaluation(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={
            'choices': [{'message': {'content': 'Water'}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 12, 'completion_tokens': 1},
        })

    with TestClient(make_app(tmp_path, handler, live_point_limit=4)) as client:
        # A second provider with its own key must never lend it to the custom endpoint.
        api_provider(client, name='Built-in', base_url='https://builtin.example/v1', api_key='built-in-only')
        saved = client.post('/api/providers', json={
            'name': 'Gateway', 'base_url': ' https://custom.example/gateway/v1/ ', 'api_key': 'custom-only'})
        assert saved.status_code == 201 and saved.json()['base_url'] == 'https://custom.example/gateway/v1'
        choice = {'provider_id': saved.json()['id'], 'model': 'custom-model'}
        probe = client.post('/api/model-tests', json=choice)
        assert probe.status_code == 201
        completed(client, probe.json()['id'])
        created = client.post('/api/runs', json={**choice, 'mode': 'api', 'limit': 4, 'concurrency': 2})
        assert created.status_code == 201
        result = completed(client, created.json()['id'])
        assert result['run']['processed'] == 4
        assert result['run']['config']['provider'] == {
            'id': saved.json()['id'], 'name': 'Gateway', 'kind': 'openai',
            'base_url': 'https://custom.example/gateway/v1'}
        assert len(calls) == 5
        for request in calls:
            assert str(request.url) == 'https://custom.example/gateway/v1/chat/completions'
            assert request.headers['Authorization'] == 'Bearer custom-only'
            body = json.loads(request.content)
            assert set(body) == {'model', 'messages', 'temperature'}
        public_config = client.get('/api/config').json()
        providers = client.get('/api/providers').json()
        assert [item['key_source'] for item in providers] == ['stored', 'stored']
        public = json.dumps(result) + json.dumps(public_config) + json.dumps(providers) + saved.text
        assert 'custom-only' not in public and 'built-in-only' not in public


@pytest.mark.parametrize('url', ['', 'file:///tmp/test', 'https://user:pass@example.com/v1',
                                 'https://example.com/v1?api_key=secret', 'https://example.com:invalid'])
def test_reject_invalid_custom_url_and_builtin_overrides(tmp_path, url):
    with TestClient(make_app(tmp_path)) as client:
        problem(client.post('/api/providers', json={'name': 'Custom', 'base_url': url}), 422, 'invalid_request')
        provider = api_provider(client)
        problem(client.patch(f'/api/providers/{provider}', json={'base_url': url}), 422, 'invalid_request')
        # A run can only name a saved provider; it cannot point that provider somewhere else.
        for path in ('/api/model-tests', '/api/runs'):
            assert client.post(path, json={'provider_id': provider, 'model': 'custom-model',
                                           'base_url': 'https://other.example/v1'}).status_code == 422
        assert [item['base_url'] for item in client.get('/api/providers').json()] == ['https://provider.example/v1']
        assert client.get('/api/runs').json() == []


def test_custom_provider_does_not_fall_back_to_builtin_key(tmp_path, monkeypatch):
    # Other providers' credentials exist both as a stored key and in the environment.
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'env-built-in')
    monkeypatch.setenv('CUSTOM_API_KEY', 'env-custom')
    headers = []

    def handler(request):
        headers.append(dict(request.headers))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'Water'}, 'finish_reason': 'stop'}]})

    with TestClient(make_app(tmp_path, handler)) as client:
        api_provider(client, name='Built-in', api_key='built-in-only', key_env='DASHSCOPE_API_KEY')
        keyless = client.post('/api/providers', json={'name': 'Local', 'base_url': 'http://localhost:11434/v1'})
        assert keyless.status_code == 201
        assert keyless.json()['key_source'] is None and keyless.json()['key_hint'] is None
        # A provider without a key is allowed (local servers); it simply sends no credentials.
        response = client.post('/api/model-tests', json={'provider_id': keyless.json()['id'], 'model': 'llama3.2'})
        assert response.status_code == 201
        completed(client, response.json()['id'])
        assert len(headers) == 1 and 'authorization' not in headers[0]
        assert headers[0]['host'] == 'localhost:11434'


@pytest.mark.asyncio
async def test_local_servers_are_reached_without_the_proxy(tmp_path, monkeypatch):
    # A proxy from the environment (or the macOS / Windows system settings) must not swallow requests to
    # Ollama or LM Studio. Nothing listens on the proxy port here, so a request sent through it would fail.
    class LocalServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            body = json.dumps({'choices': [{'message': {'content': 'Land'}, 'finish_reason': 'stop'}]}).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), LocalServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ('HTTP_PROXY', 'http_proxy', 'ALL_PROXY', 'all_proxy'):
        monkeypatch.setenv(name, 'http://127.0.0.1:9')
    for name in ('NO_PROXY', 'no_proxy'):
        monkeypatch.delenv(name, raising=False)
    client = Client(Settings(database=tmp_path / 'db.sqlite3'))
    try:
        for host in ('127.0.0.1', 'localhost'):
            endpoint = {'kind': 'openai', 'key': '', 'url': f'http://{host}:{server.server_port}/chat/completions'}
            result = await client.call({'body': {'model': 'llama3.2', 'messages': []}}, endpoint)
            assert result['status'] == 'ok' and result['label'] == 1, result
    finally:
        await client.close()
        server.shutdown()
        server.server_close()


@pytest.mark.asyncio
async def test_custom_resume_uses_saved_endpoint(tmp_path, grid):
    calls = []
    store = Store(tmp_path / 'resume.sqlite3')

    def handler(request):
        calls.append((str(request.url), request.headers.get('Authorization')))
        return httpx.Response(200, json={
            'choices': [{'message': {'content': 'Water'}, 'finish_reason': 'stop'}],
        })

    provider = add_provider(store, base_url='https://saved.example/v1', api_key='first-key')
    run_id = store.create(grid, 'api', 2, 2, model='custom-model', provider=provider)
    store.set_state(run_id, 'running')
    point = store.claim(run_id)
    store.settle(point, {'status': 'ok', 'label': 0, 'answer': 'Water'}, .1)
    store.set_state(run_id, 'paused')
    # Editing the provider afterwards cannot redirect the run; only the key follows the record.
    edited = store.save_provider({'base_url': 'https://changed.example/v1', 'api_key': 'rotated-key',
                                  'name': 'Renamed'}, provider)
    assert edited['base_url'] == 'https://changed.example/v1'
    runner = Runner(store, mock_client(handler))
    runner.start(run_id)
    await runner.task
    assert calls == [('https://saved.example/v1/chat/completions', 'Bearer rotated-key')]
    summary = store.summary(run_id)
    assert summary['state'] == 'completed'
    assert summary['config']['provider'] == {'id': provider, 'name': 'Test', 'kind': 'openai',
                                             'base_url': 'https://saved.example/v1'}
    # New runs pick up the edited endpoint.
    later = store.create(grid, 'api', 2, 1, model='custom-model', provider=provider)
    runner.start(later)
    await runner.task
    assert calls[-1] == ('https://changed.example/v1/chat/completions', 'Bearer rotated-key')
    await runner.close()
    store.close()
