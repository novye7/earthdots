import hashlib
import json
import os
import random
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from .config import (
    DEFAULT_TEMPERATURE,
    DEMO_PROVIDER,
    MAX_CONCURRENCY,
    PROMPT,
    SYSTEMONE_INSTRUCTIONS,
    SYSTEMONE_STATE,
    request_body,
    validate_base_url,
    validate_extra_body,
    validate_key_env,
    validate_kind,
    validate_model,
    validate_temperature,
)
from .errors import Problem
from .grid import Grid, location, weight

FINAL = ("ok", "invalid", "error", "interrupted")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        try:
            # The database can hold API keys; keep it private to the current user.
            os.chmod(path, 0o600)
        except OSError:
            pass
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS runs (
          id TEXT PRIMARY KEY, mode TEXT NOT NULL, step INTEGER NOT NULL, total INTEGER NOT NULL,
          state TEXT NOT NULL, created REAL NOT NULL, active_seconds REAL NOT NULL DEFAULT 0,
          active_since REAL, last_activity REAL NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
          config TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS points (
          run_id TEXT NOT NULL REFERENCES runs(id), idx INTEGER NOT NULL, ordinal INTEGER NOT NULL,
          lat REAL NOT NULL, lon REAL NOT NULL, truth INTEGER NOT NULL, weight REAL NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', label INTEGER, answer TEXT, request_id INTEGER,
          latency REAL, input_tokens INTEGER, output_tokens INTEGER, p_land REAL, confidence REAL,
          error TEXT, updated_revision INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(run_id, idx)
        );
        CREATE INDEX IF NOT EXISTS point_order ON points(run_id, status, ordinal);
        CREATE INDEX IF NOT EXISTS point_revision ON points(run_id, updated_revision);
        CREATE TABLE IF NOT EXISTS requests (
          id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id),
          point_idx INTEGER NOT NULL, started REAL NOT NULL, finished REAL, status TEXT NOT NULL,
          request_json TEXT NOT NULL, response_text TEXT, response_headers TEXT, http_status INTEGER,
          error TEXT, UNIQUE(run_id, point_idx)
        );
        CREATE TABLE IF NOT EXISTS providers (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, base_url TEXT NOT NULL,
          api_key TEXT NOT NULL DEFAULT '', key_env TEXT NOT NULL DEFAULT '',
          extra_body TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL
        );
        """)
        self.migrate_attempts()
        self.migrate_point_scores()
        self.migrate_run_configs()
        # Summaries need usage, not the much larger raw request/response bodies.
        self.db.execute('''CREATE INDEX IF NOT EXISTS request_usage
                           ON requests(run_id,status,attempt,input_tokens,output_tokens)''')
        self.db.commit()

    def migrate_point_scores(self):
        columns = {r['name'] for r in self.db.execute('PRAGMA table_info(points)')}
        # Nullable additions only; rows from chat/demo runs keep NULL scores.
        with self.db:
            for column in ('p_land', 'confidence'):
                if column not in columns:
                    self.db.execute(f'ALTER TABLE points ADD COLUMN {column} REAL')

    def migrate_attempts(self):
        if 'attempt' not in {r['name'] for r in self.db.execute('PRAGMA table_info(requests)')}:
            # Preserve every original request ID and response, including pre-retry databases.
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                self.db.execute('''CREATE TABLE requests_v2 (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id),
                  point_idx INTEGER NOT NULL, started REAL NOT NULL, finished REAL, status TEXT NOT NULL,
                  request_json TEXT NOT NULL, response_text TEXT, response_headers TEXT, http_status INTEGER,
                  error TEXT, attempt INTEGER NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
                  UNIQUE(run_id,point_idx,attempt))''')
                self.db.execute('''INSERT INTO requests_v2
                  SELECT r.*,1,p.input_tokens,p.output_tokens FROM requests r
                  LEFT JOIN points p ON p.run_id=r.run_id AND p.idx=r.point_idx''')
                self.db.execute('DROP TABLE requests')
                self.db.execute('ALTER TABLE requests_v2 RENAME TO requests')
                self.db.execute('ALTER TABLE points ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0')
                self.db.execute('ALTER TABLE points ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 1')
                self.db.execute('ALTER TABLE points ADD COLUMN retry_at REAL NOT NULL DEFAULT 0')
                self.db.execute('UPDATE points SET attempts=1 WHERE request_id IS NOT NULL')

    def migrate_run_configs(self):
        """Rewrite runs saved before providers became records into the current config shape."""
        legacy = [(row["id"], row["mode"], json.loads(row["config"])) for row in self.db.execute("SELECT * FROM runs")]
        legacy = [item for item in legacy if not isinstance(item[2].get("provider"), dict)]
        if not legacy:
            return
        now = time.time()
        with self.db:
            for run_id, mode, config in legacy:
                name = config.pop("provider", None) or "chat"
                base_url = config.pop("base_url", "")
                temperature = config.pop("temperature", DEFAULT_TEMPERATURE)
                config.pop("enable_thinking", None)
                config.setdefault("purpose", "evaluation")
                if mode == "demo":
                    config["provider"] = dict(DEMO_PROVIDER)
                    self.db.execute("UPDATE runs SET config=? WHERE id=?", (json.dumps(config), run_id))
                    continue
                if name == "typesafe":
                    record = {"id": "typesafe", "name": "Jev", "kind": "systemone",
                              "base_url": os.getenv("TYPESAFE_BASE_URL", "").strip().rstrip("/"),
                              "key_env": "TYPESAFE_API_KEY", "extra_body": {}}
                elif name == "custom":
                    record = {"id": "custom-" + hashlib.sha256(base_url.encode()).hexdigest()[:8],
                              "name": urlsplit(base_url).hostname or "Custom", "kind": "openai",
                              "base_url": base_url, "key_env": "CUSTOM_API_KEY", "extra_body": {}}
                else:
                    record = {"id": "chat", "name": "DashScope", "kind": "openai",
                              "base_url": os.getenv("DASHSCOPE_BASE_URL", "").strip().rstrip("/")
                              or "https://dashscope.aliyuncs.com/compatible-mode/v1",
                              "key_env": "DASHSCOPE_API_KEY", "extra_body": {"enable_thinking": False}}
                config["provider"] = {key: record[key] for key in ("id", "name", "kind", "base_url")}
                if record["kind"] == "openai":
                    config["params"] = {"temperature": temperature, "extra_body": record["extra_body"]}
                self.db.execute("UPDATE runs SET config=? WHERE id=?", (json.dumps(config), run_id))
                # Old runs resume with the environment variables they were started with.
                self.db.execute("""INSERT OR IGNORE INTO providers(id,name,kind,base_url,key_env,extra_body,created,updated)
                                   VALUES(?,?,?,?,?,?,?,?)""",
                                (record["id"], record["name"], record["kind"], record["base_url"],
                                 record["key_env"], json.dumps(record["extra_body"]), now, now))

    @staticmethod
    def public_provider(row) -> dict:
        """Provider details for the UI; the key itself never leaves the database."""
        key, env = row["api_key"], row["key_env"]
        return {"id": row["id"], "name": row["name"], "kind": row["kind"], "base_url": row["base_url"],
                "key_env": env, "extra_body": json.loads(row["extra_body"]), "created": row["created"],
                "key_source": "stored" if key else "env" if env and os.getenv(env, "").strip() else None,
                "key_hint": key[-4:] if len(key) >= 12 else None}

    def providers(self) -> list[dict]:
        return [self.public_provider(row) for row in self.db.execute("SELECT * FROM providers ORDER BY created, id")]

    def provider_row(self, provider_id: str):
        row = self.db.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone()
        if row is None:
            raise Problem("provider_missing", "This provider no longer exists", 404)
        return row

    def save_provider(self, data: dict, provider_id: str | None = None) -> dict:
        """Create a provider, or update the given fields of an existing one."""
        current = dict(self.provider_row(provider_id)) if provider_id else {
            "id": uuid.uuid4().hex[:10], "name": "", "kind": "openai", "base_url": "",
            "api_key": "", "key_env": "", "extra_body": "{}", "created": time.time()}
        if "name" in data:
            current["name"] = data["name"].strip()
        if "kind" in data:
            current["kind"] = validate_kind(data["kind"])
        if "base_url" in data:
            current["base_url"] = validate_base_url(data["base_url"])
        if data.get("api_key") is not None:
            current["api_key"] = data["api_key"].strip()
        if "key_env" in data:
            current["key_env"] = validate_key_env(data["key_env"] or "")
        if "extra_body" in data:
            current["extra_body"] = json.dumps(validate_extra_body(data["extra_body"]), ensure_ascii=False)
        if not 1 <= len(current["name"]) <= 60:
            raise ValueError("Provider name must be 1-60 characters")
        validate_base_url(current["base_url"])
        with self.db:
            self.db.execute("""INSERT INTO providers(id,name,kind,base_url,api_key,key_env,extra_body,created,updated)
                               VALUES(:id,:name,:kind,:base_url,:api_key,:key_env,:extra_body,:created,:updated)
                               ON CONFLICT(id) DO UPDATE SET name=:name,kind=:kind,base_url=:base_url,
                               api_key=:api_key,key_env=:key_env,extra_body=:extra_body,updated=:updated""",
                            {**current, "updated": time.time()})
        return self.public_provider(self.provider_row(current["id"]))

    def delete_provider(self, provider_id: str):
        self.provider_row(provider_id)
        for row in self.db.execute("SELECT config FROM runs WHERE state IN ('running','pausing')"):
            if json.loads(row["config"])["provider"]["id"] == provider_id:
                raise Problem("pause_first", "Pause the current run first")
        with self.db:
            self.db.execute("DELETE FROM providers WHERE id=?", (provider_id,))

    def endpoint(self, config: dict) -> dict:
        """Where a run sends its requests: the endpoint saved with the run, the provider's current key."""
        provider = config["provider"]
        row = self.provider_row(provider["id"])
        key = row["api_key"] or (os.getenv(row["key_env"], "") if row["key_env"] else "")
        path = "/systemone" if provider["kind"] == "systemone" else "/chat/completions"
        return {"kind": provider["kind"], "url": (provider.get("base_url") or row["base_url"]) + path,
                "key": key.strip()}

    def recover(self):
        """An interrupted request may have been billed; never silently issue it again."""
        for row in self.db.execute("SELECT * FROM runs WHERE state IN ('running','pausing')").fetchall():
            with self.db:
                revision = row["revision"] + 1
                self.db.execute("""UPDATE points SET status='interrupted', error=?, updated_revision=?
                                   WHERE run_id=? AND status='in_flight'""",
                                ("Service interrupted; outcome unknown; not retried", revision, row["id"]))
                self.db.execute("""UPDATE requests SET status='interrupted', error=?
                                   WHERE run_id=? AND status='in_flight'""",
                                ("Service interrupted; outcome unknown; not retried", row["id"]))
                duration = max(0, row["last_activity"] - (row["active_since"] or row["last_activity"]))
                self.db.execute("""UPDATE runs SET state='paused', active_seconds=active_seconds+?,
                                   active_since=NULL, revision=? WHERE id=?""", (duration, revision, row["id"]))

    def row(self, run_id: str):
        row = self.db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return row

    def create(self, grid: Grid, mode: str, step: int, limit: int | None, concurrency: int = 1,
               *, model: str | None = None, provider: str | None = None, purpose: str = "evaluation",
               auto_retries: int = 0, temperature: float | None = DEFAULT_TEMPERATURE,
               extra_body: dict | None = None):
        if type(concurrency) is not int or not 1 <= concurrency <= MAX_CONCURRENCY:
            raise ValueError("Invalid concurrency")
        data = grid.get(step)
        order = list(range(len(data["truth"])))
        seed = random.SystemRandom().randrange(2**32)
        random.Random(seed).shuffle(order)
        order = order[:limit]
        run_id = uuid.uuid4().hex[:12]
        now = time.time()
        config = {"model": "simulation", "purpose": purpose, "provider": dict(DEMO_PROVIDER),
                  "samples_per_point": 1, "concurrency": concurrency, "auto_retries": auto_retries,
                  "grid_sha256": grid.sha256, "truth_source": data["source"], "seed": seed}
        if mode != "demo":
            row = self.provider_row(provider or "")
            config["model"] = validate_model(model or "")
            # The endpoint is saved with the run so a later provider edit cannot redirect it.
            config["provider"] = {key: row[key] for key in ("id", "name", "kind", "base_url")}
            if row["kind"] == "systemone":
                config.update({"state": SYSTEMONE_STATE, "instructions": SYSTEMONE_INSTRUCTIONS})
            else:
                extra = json.loads(row["extra_body"]) if extra_body is None else extra_body
                config.update({"prompt": PROMPT, "params": {
                    "temperature": validate_temperature(temperature),
                    "extra_body": validate_extra_body(extra)}})
        with self.db:
            self.db.execute("""INSERT INTO runs(id,mode,step,total,state,created,last_activity,config)
                               VALUES(?,?,?,?,'paused',?,?,?)""",
                            (run_id, mode, step, len(order), now, now, json.dumps(config, ensure_ascii=False)))
            self.db.executemany("""INSERT INTO points(run_id,idx,ordinal,lat,lon,truth,weight,max_attempts)
                                   VALUES(?,?,?,?,?,?,?,?)""",
                                [(run_id, idx, ordinal, *location(idx, step), data["truth"][idx],
                                  weight(location(idx, step)[0]), 1 + auto_retries)
                                 for ordinal, idx in enumerate(order)])
        return run_id

    def set_state(self, run_id: str, state: str):
        row = self.row(run_id)
        now = time.time()
        active_seconds = row["active_seconds"]
        active_since = row["active_since"]
        if state == "running" and active_since is None:
            active_since = now
        elif state not in ("running", "pausing") and active_since is not None:
            active_seconds += max(0, now - active_since)
            active_since = None
        with self.db:
            self.db.execute("""UPDATE runs SET state=?,active_seconds=?,active_since=?,last_activity=?,
                               revision=revision+1 WHERE id=?""",
                            (state, active_seconds, active_since, now, run_id))

    def claim(self, run_id: str, retry_only: bool = False):
        run = self.row(run_id)
        if run["state"] != "running":
            return None
        point = self.db.execute("""SELECT * FROM points WHERE run_id=? AND status IN ('pending','retry_wait')
                                   AND (?=0 OR status='retry_wait') AND retry_at<=? ORDER BY ordinal LIMIT 1""",
                                (run_id, retry_only, time.time())).fetchone()
        if point is None:
            return None
        run_config = json.loads(run["config"])
        body = request_body(point["lat"], point["lon"], run_config)
        revision = run["revision"] + 1
        now = time.time()
        with self.db:
            cursor = self.db.execute("""INSERT INTO requests(run_id,point_idx,started,status,request_json,attempt)
                                        VALUES(?,?,?,'in_flight',?,?)""",
                                     (run_id, point["idx"], now, json.dumps(body, ensure_ascii=False), point['attempts'] + 1))
            self.db.execute("""UPDATE points SET status='in_flight',attempts=attempts+1,request_id=?,updated_revision=?
                               WHERE run_id=? AND idx=?""", (cursor.lastrowid, revision, run_id, point["idx"]))
            self.db.execute("UPDATE runs SET revision=?,last_activity=? WHERE id=?", (revision, now, run_id))
        return {**dict(point), "attempts": point['attempts'] + 1, "request_id": cursor.lastrowid, "body": body}

    def settle(self, point: dict, result: dict, latency: float):
        revision = self.row(point["run_id"])["revision"] + 1
        now = time.time()
        with self.db:
            self.db.execute("""UPDATE requests SET finished=?,status=?,response_text=?,response_headers=?,
                               http_status=?,error=?,input_tokens=?,output_tokens=? WHERE id=?""",
                            (now, result["status"], result.get("response_text"),
                             json.dumps(result.get("headers", {})), result.get("http_status"),
                             result.get("error"), result.get('input_tokens'), result.get('output_tokens'), point["request_id"]))
            self.db.execute("""UPDATE points SET status=?,label=?,answer=?,latency=?,input_tokens=?,
                               output_tokens=?,p_land=?,confidence=?,error=?,updated_revision=?
                               WHERE run_id=? AND idx=?""",
                            (result["status"], result.get("label"), result.get("answer"), latency,
                             result.get("input_tokens"), result.get("output_tokens"),
                             result.get("p_land"), result.get("confidence"), result.get("error"),
                             revision, point["run_id"], point["idx"]))
            self.db.execute("UPDATE runs SET revision=?,last_activity=? WHERE id=?",
                            (revision, now, point["run_id"]))

    def points(self, run_id: str, since: int = 0):
        return [dict(p) for p in self.db.execute("""SELECT idx,lat,lon,truth,status,label,answer,request_id,
                  latency,input_tokens,output_tokens,p_land,confidence,error,updated_revision,attempts
                  FROM points WHERE run_id=? AND updated_revision>? ORDER BY updated_revision""",
                                                 (run_id, since))]

    def summary(self, run_id: str):
        row = dict(self.row(run_id))
        stats = dict(self.db.execute("""SELECT
          SUM(CASE WHEN status IN ('ok','invalid','error','interrupted') THEN 1 ELSE 0 END) AS processed,
          SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS valid,
          SUM(CASE WHEN status IN ('invalid','error','interrupted') THEN 1 ELSE 0 END) AS errors,
          SUM(CASE WHEN status='in_flight' THEN 1 ELSE 0 END) AS in_flight,
          SUM(CASE WHEN status='retry_wait' THEN 1 ELSE 0 END) AS retry_waiting,
          COALESCE(SUM(input_tokens),0) AS input_tokens, COALESCE(SUM(output_tokens),0) AS output_tokens,
          SUM(CASE WHEN status='ok' AND label=truth THEN 1 ELSE 0 END) AS correct,
          SUM(CASE WHEN status='ok' AND truth=1 THEN 1 ELSE 0 END) AS land,
          SUM(CASE WHEN status='ok' AND truth=1 AND label=1 THEN 1 ELSE 0 END) AS land_correct,
          SUM(CASE WHEN status='ok' AND truth=0 THEN 1 ELSE 0 END) AS water,
          SUM(CASE WHEN status='ok' AND truth=0 AND label=0 THEN 1 ELSE 0 END) AS water_correct,
          SUM(CASE WHEN status='ok' THEN weight ELSE 0 END) AS area,
          SUM(CASE WHEN status='ok' AND label=truth THEN weight ELSE 0 END) AS area_correct,
          SUM(CASE WHEN status IN ('ok','invalid','error','interrupted')
                        AND (input_tokens IS NULL OR output_tokens IS NULL)
                   THEN 1 ELSE 0 END) AS unknown_usage
          FROM points WHERE run_id=?""", (run_id,)).fetchone())
        usage = dict(self.db.execute('''SELECT COUNT(*) AS attempts,
          COALESCE(SUM(input_tokens),0) AS input_tokens, COALESCE(SUM(output_tokens),0) AS output_tokens,
          COALESCE(SUM(CASE WHEN status<>'in_flight' AND (input_tokens IS NULL OR output_tokens IS NULL)
            THEN 1 ELSE 0 END),0) AS unknown_usage,
          COALESCE(SUM(CASE WHEN attempt>1 THEN 1 ELSE 0 END),0) AS retries,
          COALESCE(SUM(CASE WHEN attempt=1 AND status IN ('invalid','error','interrupted') THEN 1 ELSE 0 END),0)
            AS first_attempt_errors FROM requests WHERE run_id=?''', (run_id,)).fetchone())
        stats.update(usage)
        elapsed = row["active_seconds"]
        if row["active_since"] is not None:
            elapsed += max(0, time.time() - row["active_since"])
        rate = stats["processed"] / elapsed if elapsed > 0 else 0
        correct = stats.pop("correct")
        accuracy = correct / stats["valid"] if stats["valid"] else None
        # Secondary scores over valid answers; the headline accuracy weights every coordinate equally.
        ratio = {}
        for name in ("land", "water", "area"):
            hits, total = stats.pop(name + "_correct"), stats.pop(name)
            ratio[name] = hits / total if total else None
        recalls = [ratio["land"], ratio["water"]]
        metrics = {"area_weighted_accuracy": ratio["area"], "land_recall": ratio["land"],
                   "water_recall": ratio["water"],
                   "balanced_accuracy": sum(recalls) / 2 if None not in recalls else None}
        return {"id": row["id"], "mode": row["mode"], "step": row["step"], "total": row["total"],
                "state": 'needs_attention' if row['state'] == 'completed' and stats['errors'] else row["state"],
                "created": row["created"], "revision": row["revision"],
                "config": json.loads(row["config"]), **stats, "elapsed": elapsed, "rate": rate,
                "eta": (row["total"] - stats["processed"]) / rate if rate else None,
                "accuracy": accuracy, "metrics": metrics,
                "tokens": stats["input_tokens"] + stats["output_tokens"]}

    def list_runs(self):
        ids = [r[0] for r in self.db.execute(
            """SELECT id FROM runs
               WHERE json_extract(config, '$.purpose') IS NOT 'model_test'
               ORDER BY created DESC LIMIT 100""")]
        return [self.summary(run_id) for run_id in ids]

    def request(self, request_id: int):
        row = self.db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if row is None:
            raise KeyError(request_id)
        result = dict(row)
        result["request"] = json.loads(result.pop("request_json"))
        result["response_headers"] = json.loads(result["response_headers"] or "{}")
        try:
            result["response"] = json.loads(result["response_text"] or "null")
        except ValueError:
            result["response"] = None
        return result

    def export(self, run_id: str):
        run = self.summary(run_id)
        yield json.dumps({"type": "run", **run}, ensure_ascii=False) + "\n"
        ids = [r[0] for r in self.db.execute("SELECT id FROM requests WHERE run_id=? ORDER BY id", (run_id,))]
        for request_id in ids:
            yield json.dumps({"type": "request", **self.request(request_id)}, ensure_ascii=False) + "\n"

    def total_live_tokens(self):
        return self.db.execute("""SELECT COALESCE(SUM(input_tokens),0)+COALESCE(SUM(output_tokens),0)
                                  FROM requests JOIN runs ON runs.id=requests.run_id WHERE mode='api'""").fetchone()[0]

    def queue_retry(self, point: dict, delay: float):
        revision = self.row(point['run_id'])['revision'] + 1
        with self.db:
            self.db.execute('''UPDATE points SET status='retry_wait',retry_at=?,updated_revision=?
              WHERE run_id=? AND idx=?''', (time.time() + delay, revision, point['run_id'], point['idx']))
            self.db.execute('UPDATE runs SET revision=? WHERE id=?', (revision, point['run_id']))

    def retry_failed(self, run_id: str):
        run = self.row(run_id)
        if run['state'] in ('running', 'pausing'):
            raise Problem("pause_first", "Pause the current run first")
        revision = run['revision'] + 1
        with self.db:
            count = self.db.execute('''UPDATE points SET status='retry_wait',retry_at=0,
                max_attempts=attempts+1,updated_revision=?
                WHERE run_id=? AND status IN ('invalid','error','interrupted')''', (revision, run_id)).rowcount
            if not count:
                raise Problem("nothing_to_retry", "No failed points to retry")
            self.db.execute("UPDATE runs SET state='paused',revision=? WHERE id=?", (revision, run_id))
        return count

    def attempts_for_point(self, run_id: str, idx: int):
        return [self.request(r[0]) for r in self.db.execute(
            'SELECT id FROM requests WHERE run_id=? AND point_idx=? ORDER BY attempt', (run_id, idx))]

    def delete_run(self, run_id: str):
        row = self.row(run_id)
        if row["state"] in ("running", "pausing"):
            raise Problem("pause_first", "Pause the current run first")
        # References are not cascading; drop children before the run row.
        with self.db:
            self.db.execute("DELETE FROM requests WHERE run_id=?", (run_id,))
            self.db.execute("DELETE FROM points WHERE run_id=?", (run_id,))
            self.db.execute("DELETE FROM runs WHERE id=?", (run_id,))

    def close(self):
        self.db.close()
