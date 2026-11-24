import httpx
from fastapi.testclient import TestClient
from helpers import BASE_URL, KEY, api_provider, make_app, mock_client, problem

from earthdots.catalog import ModelCatalog, language_model, systemone_model

PROVIDER = {'id': 'p1', 'kind': 'openai', 'base_url': BASE_URL}


def test_language_filter_excludes_generation_audio_embeddings_and_unknown_models():
    for name in ['qwen-image-3.0', 'qwen3-tts', 'qwen-omni', 'qwen3-asr', 'qwen3-vl-ocr',
                 'qwen-text-embedding', 'qwen-rerank', 'MiniMax/speech-02', 'wan2.7-image']:
        assert not language_model({'id': name})
    # Names are only a denylist now: anything unrecognized is offered rather than hidden.
    for name in ['qwen3.8-flash', 'qwen3-vl-plus', 'ZHIPU/GLM-5', 'kimi-k3', 'MiniMax/MiniMax-M3',
                 'unknown-service', 'gpt-4o', 'claude-opus-4', 'llama3.2:3b', 'deepseek-chat']:
        assert language_model({'id': name})
    for name in ['whisper-1', 'dall-e-3', 'text-embedding-3-small', 'tts-1', 'omni-moderation-latest',
                 'gpt-4o-realtime-preview', 'sora-2', 'veo-3', 'meta/llama-guard-4', 'o3-deep-research']:
        assert not language_model({'id': name})
    assert not language_model({'id': 'qwen-test', 'output_modalities': ['audio']})
    assert language_model({'id': 'new-provider-chat', 'output_modalities': ['text']})
    # Declared output modalities take precedence over the name, wherever the listing puts them.
    assert language_model({'id': 'qwen-omni', 'output_modalities': ['text']})
    assert not language_model({'id': 'plain-chat', 'output_modalities': ['text', 'image']})
    assert not language_model({'id': 'plain-chat', 'output_modalities': []})
    assert language_model({'id': 'vendor/omni-chat', 'architecture': {'output_modalities': ['text']}})
    assert not language_model({'id': 'vendor/plain-chat', 'architecture': {'output_modalities': ['image']}})
    assert not language_model({'id': 'qwen-image', 'architecture': 'unknown'})
    for item in [{}, {'id': None}, {'id': 7}, {'id': ''}, {'id': 'has space'}, {'id': 'x' * 201}]:
        assert not language_model(item) and not systemone_model(item)


async def test_catalog_pagination_cache_and_no_completion_requests():
    calls = []
    def handler(request):
        assert request.method == 'GET' and request.url.path.endswith('/models')
        calls.append((request.url, request.headers.get('Authorization')))
        if not request.url.params.get('after'):
            return httpx.Response(200, json={'data': [{'id': 'qwen3.8-flash'}, {'id': 'qwen-image'}],
                                            'has_more': True, 'last_id': 'cursor'})
        return httpx.Response(200, json={'data': [{'id': 'qwen3.7-flash'}, {'id': 'qwen-audio'},
                                                  {'id': 'qwen3.8-flash'}], 'has_more': False})
    client = mock_client(handler)
    catalog = ModelCatalog(client)
    result = await catalog.get(PROVIDER, 'hidden')
    assert result == {'provider_id': 'p1', 'models': [{'id': 'qwen3.7-flash'}, {'id': 'qwen3.8-flash'}]}
    assert await catalog.get(PROVIDER, 'hidden') == result and len(calls) == 2
    assert [str(url) for url, _ in calls] == [BASE_URL + '/models',
                                              BASE_URL + '/models?after=cursor&after_id=cursor']
    assert all(authorization == 'Bearer hidden' for _, authorization in calls)
    # An explicit refresh, a rotated key or a moved endpoint each bypass the cache.
    assert await catalog.get(PROVIDER, 'hidden', refresh=True) == result and len(calls) == 4
    await catalog.get(PROVIDER, 'rotated')
    assert len(calls) == 6 and calls[-1][1] == 'Bearer rotated'
    await catalog.get({**PROVIDER, 'base_url': 'https://moved.example/v1'}, 'rotated')
    assert len(calls) == 8 and calls[-1][0].host == 'moved.example'
    # A provider without a key is listed without credentials.
    await catalog.get({**PROVIDER, 'id': 'local'}, '')
    assert len(calls) == 10 and calls[-1][1] is None
    await client.close()


async def test_catalog_follows_listings_paged_by_after_id():
    # Anthropic's listing returns 20 models per page and continues from `after_id`, ignoring `after`.
    pages = {None: (['claude-opus-5-5', 'claude-sonnet-5-5'], 'claude-sonnet-5-5'),
             'claude-sonnet-5-5': (['claude-haiku-5-5'], 'claude-haiku-5-5'),
             'claude-haiku-5-5': (['claude-haiku-4-5'], None)}

    def handler(request):
        names, last = pages[request.url.params.get('after_id')]
        return httpx.Response(200, json={'data': [{'id': name, 'type': 'model'} for name in names],
                                        'first_id': names[0], 'last_id': last or names[-1],
                                        'has_more': last is not None})

    client = mock_client(handler)
    result = await ModelCatalog(client).get(PROVIDER, 'hidden')
    assert [model['id'] for model in result['models']] == [
        'claude-haiku-4-5', 'claude-haiku-5-5', 'claude-opus-5-5', 'claude-sonnet-5-5']
    await client.close()


def test_model_test_remains_one_call_and_retry_rejects_busy(tmp_path):
    def unreachable(request):
        raise httpx.ConnectError('private connection detail', request=request)

    with TestClient(make_app(tmp_path, unreachable, demo_delay=.1)) as client:
        provider = api_provider(client)
        run = client.post('/api/runs', json={'limit': 10}).json()
        problem(client.post(f"/api/runs/{run['id']}/retry"), 409, 'busy')
        assert client.get('/api/models').status_code == 404
        problem(client.get('/api/providers/missing/models'), 404, 'provider_missing')
        failed = problem(client.get(f'/api/providers/{provider}/models'), 502, 'catalog_unreachable')
        assert 'private connection detail' not in failed['detail'] and KEY not in failed['detail']
        assert client.post('/api/runs', json={'auto_retries': 4}).status_code == 422


def test_malformed_catalog_returns_controlled_error(tmp_path):
    replies = [httpx.Response(200, json=[]), httpx.Response(200, text='<html>not json</html>'),
               httpx.Response(200, json={'data': {'id': 'not-a-list'}}),
               httpx.Response(200, json={'data': [{'id': 'a'}], 'has_more': True}),
               httpx.Response(200, json={'data': [{'id': 'a'}], 'has_more': True, 'last_id': 7})]
    with TestClient(make_app(tmp_path, lambda request: replies.pop(0))) as client:
        provider = api_provider(client, api_key='test-catalog-secret')
        while replies:
            response = client.get(f'/api/providers/{provider}/models', params={'refresh': True})
            payload = problem(response, 502, 'catalog_malformed')
            assert 'test' not in payload['detail'] and 'test-catalog-secret' not in response.text


def test_catalog_with_a_repeating_cursor_stops_instead_of_looping(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.params.get('after'))
        return httpx.Response(200, json={'data': [{'id': f'model-{len(calls)}'}], 'has_more': True,
                                        'last_id': 'same'})

    with TestClient(make_app(tmp_path, handler)) as client:
        provider = api_provider(client)
        problem(client.get(f'/api/providers/{provider}/models'), 502, 'catalog_malformed')
        assert calls == [None, 'same']


def test_catalog_http_failure_returns_controlled_error(tmp_path):
    # Regression: a refused listing is a 502 for the UI to explain, never an unhandled error.
    with TestClient(make_app(tmp_path, lambda request: httpx.Response(401, json={'error': 'bad key'}))) as client:
        provider = api_provider(client)
        payload = problem(client.get(f'/api/providers/{provider}/models'), 502, 'catalog_failed')
        assert KEY not in payload['detail'] and '401' in payload['detail']


def test_models_endpoint_lists_caches_and_refreshes(tmp_path):
    calls = []

    def handler(request):
        calls.append((str(request.url), request.headers.get('Authorization')))
        return httpx.Response(200, json={'data': [{'id': 'zeta-chat'}, {'id': 'Alpha-chat'},
                                                  {'id': 'text-embedding-3-small'}, 'not-an-object']})

    with TestClient(make_app(tmp_path, handler)) as client:
        provider = api_provider(client, base_url='https://listing.example/v1', api_key='first-catalog-key')
        listing = client.get(f'/api/providers/{provider}/models')
        assert listing.status_code == 200
        assert listing.json() == {'provider_id': provider, 'models': [{'id': 'Alpha-chat'}, {'id': 'zeta-chat'}]}
        assert client.get(f'/api/providers/{provider}/models').json() == listing.json()
        assert calls == [('https://listing.example/v1/models', 'Bearer first-catalog-key')]
        assert client.get(f'/api/providers/{provider}/models', params={'refresh': 'true'}).status_code == 200
        assert len(calls) == 2
        # Clearing the key is picked up immediately: the next listing is sent without credentials.
        assert client.patch(f'/api/providers/{provider}', json={'api_key': ''}).status_code == 200
        assert client.get(f'/api/providers/{provider}/models').status_code == 200
        assert len(calls) == 3 and calls[-1][1] is None
        assert 'first-catalog-key' not in listing.text
