import asyncio
import hashlib
import json
import re
import time

import httpx

from .config import MAX_CONCURRENCY, Settings
from .errors import Problem
from .store import Store

RETRYABLE_STATUS = (408, 409, 425, 429, 500, 502, 503, 504, 529)
# Billing failures arrive as 429 or 5xx on some services; retrying them only burns attempts.
BILLING_MARKERS = ("arrearage", "insufficient_quota", "insufficient_balance", "billing", "payment")
# Local reasoning models often inline their scratchpad ahead of the answer.
THINK_BLOCK = re.compile(r"^\s*<think(?:ing)?>.*?</think(?:ing)?>", re.DOTALL | re.IGNORECASE)
# Ollama, LM Studio and other servers on this machine are reached directly. httpx would otherwise hand
# them to a proxy from the environment or the system settings, whose loopback exceptions it ignores.
DIRECT_HOSTS = {f"all://{host}": None for host in ("localhost", "127.0.0.1", "[::1]")}


def http_failure(result: dict, text: str, status_code: int) -> dict:
    """Describe a non-2xx reply with the provider's own message, never with request details."""
    code = message = ""
    try:
        body = json.loads(text)
        error = body.get("error") if isinstance(body.get("error"), dict) else body
        code = " ".join(str(error.get(key) or "") for key in ("code", "type"))
        for key in ("error", "message", "detail", "msg"):
            value = error.get(key)
            # FastAPI-style services report a list of {"msg": ...} entries.
            if isinstance(value, list) and value and isinstance(value[0], dict):
                value = value[0].get("msg")
            if isinstance(value, str) and value.strip():
                message = value
                break
    except (ValueError, AttributeError):
        pass
    summary = " ".join(message.split())[:200] or "Request failed"
    billing = any(marker in code.lower() for marker in BILLING_MARKERS)
    return {**result, "error": f"HTTP {status_code} · {summary}",
            "retryable": status_code in RETRYABLE_STATUS and not billing}


def token_count(usage: dict, *names: str) -> int | None:
    for name in names:
        value = usage.get(name)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def parse_response(text: str, status_code: int, headers: dict) -> dict:
    """Read an OpenAI-compatible chat completion."""
    result = {"response_text": text, "http_status": status_code, "headers": headers,
              "status": "error", "input_tokens": None, "output_tokens": None}
    if not 200 <= status_code < 300:
        return http_failure(result, text, status_code)
    try:
        body = json.loads(text)
        usage = body.get("usage") or {}
        result["input_tokens"] = token_count(usage, "prompt_tokens", "input_tokens")
        result["output_tokens"] = token_count(usage, "completion_tokens", "output_tokens")
        choice = body["choices"][0]
        answer = choice["message"]["content"]
        result["answer"] = answer if isinstance(answer, str) else None
        # Only reasoning wrappers, whitespace and case are normalized;
        # explanations, punctuation and truncated replies remain invalid.
        normalized = THINK_BLOCK.sub("", answer).strip().lower() if isinstance(answer, str) else ""
        if choice.get("finish_reason") in ("length", "content_filter") or normalized not in ("land", "water"):
            return {**result, "status": "invalid", "error": "No valid Land / Water answer", "retryable": True}
        return {**result, "status": "ok", "label": int(normalized == "land")}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {**result, "status": "invalid", "error": "Malformed response", "retryable": True}


def parse_systemone(text: str, status_code: int, headers: dict) -> dict:
    """Read a TypeSafe System One reply, including its confidence scores."""
    result = {"response_text": text, "http_status": status_code, "headers": headers,
              "status": "error", "input_tokens": None, "output_tokens": None,
              "confidence": None, "p_land": None}
    if not 200 <= status_code < 300:
        return http_failure(result, text, status_code)
    try:
        body = json.loads(text)
        usage = body.get("usage") or {}
        result["input_tokens"] = token_count(usage, "input_tokens")
        result["output_tokens"] = token_count(usage, "output_tokens")
        terrain = body["answers"]["terrain"]
        answer = terrain["choice"]
        result["answer"] = answer if isinstance(answer, str) else None
        normalized = answer.strip().lower() if isinstance(answer, str) else ""
        if normalized not in ("land", "water"):
            return {**result, "status": "invalid", "error": "No valid Land / Water answer", "retryable": True}
        result.update(status="ok", label=int(normalized == "land"))
        probabilities = terrain.get("probabilities")
        p_land = probabilities.get("Land") if isinstance(probabilities, dict) else None
        for source, target in ((terrain.get("confidence"), "confidence"), (p_land, "p_land")):
            if isinstance(source, (int, float)) and not isinstance(source, bool):
                result[target] = float(source)
        return result
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {**result, "status": "invalid", "error": "Malformed response", "retryable": True}


class Client:
    """Sends one request per coordinate; the simulator answers without touching the network."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.http = http or httpx.AsyncClient(
            timeout=httpx.Timeout(60, connect=10),
            limits=httpx.Limits(max_connections=MAX_CONCURRENCY, max_keepalive_connections=MAX_CONCURRENCY),
            mounts=DIRECT_HOSTS,
        )

    async def call(self, point: dict, endpoint: dict | None):
        if endpoint is None:
            await asyncio.sleep(self.settings.demo_delay)
            digest = hashlib.sha256(f"demo:{point['idx']}:{point['lat']}".encode()).digest()
            label = point["truth"] if digest[0] > 12 else 1 - point["truth"]
            text = json.dumps({"model": "simulation", "simulated": True,
                               "choices": [{"message": {"role": "assistant", "content": "Land" if label else "Water"},
                                            "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
            return parse_response(text, 200, {})
        try:
            headers = {"Authorization": "Bearer " + endpoint["key"]} if endpoint["key"] else {}
            response = await self.http.post(endpoint["url"], json=point["body"], headers=headers)
            parse = parse_systemone if endpoint["kind"] == "systemone" else parse_response
            return parse(response.text, response.status_code, dict(response.headers))
        except httpx.HTTPError as error:
            # Do not expose credentials/URLs from exception messages; store the failure type instead.
            return {"status": "error", "error": f"{type(error).__name__} · outcome unknown", "retryable": True}

    async def close(self):
        await self.http.aclose()


class Runner:
    def __init__(self, store: Store, client: Client):
        self.store = store
        self.client = client
        self.endpoint: dict | None = None
        self.task: asyncio.Task | None = None
        self.run_id: str | None = None
        self.stopping = asyncio.Event()
        self.cooldown_until = 0.0

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    def start(self, run_id: str, retry_only: bool = False):
        if self.busy:
            raise Problem("busy", "Another run is in progress; pause it first")
        run = self.store.row(run_id)
        if run["state"] != "paused":
            raise Problem("not_resumable", "This run cannot be resumed")
        # Resolved once per start, so a changed key applies from the next resume.
        self.endpoint = self.store.endpoint(json.loads(run["config"])) if run["mode"] == "api" else None
        self.store.set_state(run_id, "running")
        self.stopping.clear()
        self.cooldown_until = 0.0
        self.run_id = run_id
        self.task = asyncio.create_task(self.work(run_id, retry_only))

    def pause(self, run_id: str):
        if self.store.row(run_id)["state"] == "running":
            self.store.set_state(run_id, "pausing")
            self.stopping.set()

    async def wait_backoff(self, delay):
        try:
            await asyncio.wait_for(self.stopping.wait(), timeout=max(.001, delay))
        except TimeoutError:
            pass

    async def work(self, run_id: str, retry_only: bool = False):
        try:
            run = self.store.row(run_id)
            concurrency = min(json.loads(run["config"]).get("concurrency", 1), run["total"])
            # All workers share one event loop. Claim/settle transactions never await,
            # so the persisted random order, unique claims and revisions remain atomic.
            results = await asyncio.gather(
                *(self.worker(run_id, retry_only) for _ in range(concurrency)), return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            pending = self.store.db.execute("SELECT 1 FROM points WHERE run_id=? AND status IN ('pending','retry_wait') LIMIT 1",
                                            (run_id,)).fetchone()
            errors = self.store.summary(run_id)['errors']
            self.store.set_state(run_id, "paused" if pending else 'needs_attention' if errors else "completed")
        except Exception:
            # Workers have drained before recovery; don't discard their received replies.
            self.store.recover()
            raise

    async def worker(self, run_id: str, retry_only: bool = False):
        try:
            while True:
                if self.store.row(run_id)['state'] != 'running':
                    return
                if self.cooldown_until > time.time():
                    await self.wait_backoff(self.cooldown_until - time.time())
                    continue
                point = self.store.claim(run_id, retry_only)
                if point is None:
                    waiting = self.store.db.execute("SELECT MIN(retry_at) FROM points WHERE run_id=? AND status='retry_wait'",
                                                    (run_id,)).fetchone()[0]
                    if waiting is not None:
                        await self.wait_backoff(max(.01, waiting - time.time()))
                        continue
                    return
                started = time.monotonic()
                result = await self.client.call(point, self.endpoint)
                self.store.settle(point, result, time.monotonic() - started)
                if result.get('retryable') and point['attempts'] < point['max_attempts']:
                    delay = self.client.settings.retry_delay * 2 ** (point['attempts'] - 1)
                    try:
                        delay = max(delay, min(3600, float(result.get('headers', {}).get('retry-after', 0))))
                    except (TypeError, ValueError):
                        pass
                    self.store.queue_retry(point, delay)
                    if result['status'] == 'error':
                        self.cooldown_until = max(self.cooldown_until, time.time() + delay)
                    continue
                if result["status"] == "error":
                    # Stop new claims immediately; other in-flight requests finish and save.
                    self.pause(run_id)
                    return
        except Exception:
            self.pause(run_id)
            raise

    async def close(self):
        if self.busy:
            self.pause(self.run_id)
            await self.task
        await self.client.close()
