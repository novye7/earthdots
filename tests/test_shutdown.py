import os
import socket
import subprocess
import sys
import time

import httpx


def test_local_server_exits_with_an_open_event_stream(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # A private home and working directory: no developer `.env`, database or browser is involved.
    env = {**os.environ, "EARTHDOTS_DATABASE": str(tmp_path / "shutdown.sqlite3"),
           "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    process = subprocess.Popen([sys.executable, "-m", "earthdots", "--port", str(port), "--no-open"],
                               env=env, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False) as client:
            deadline = time.monotonic() + 10
            while True:
                try:
                    client.get("/api/config").raise_for_status()
                    break
                except httpx.ConnectError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(.05)
            assert client.get("/api/providers").json() == []
            run_id = client.post("/api/runs", json={"mode": "demo", "limit": 1000}).json()["id"]
            with client.stream("GET", f"/api/runs/{run_id}/events") as response:
                assert next(response.iter_lines()).startswith("id:")
                started = time.monotonic()
                process.terminate()
                process.communicate(timeout=7)
                assert time.monotonic() - started < 7
        assert (tmp_path / "shutdown.sqlite3").is_file()
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
