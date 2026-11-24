import argparse
import os
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .config import Settings, version


def main():
    parser = argparse.ArgumentParser(
        prog="earthdots",
        description="Ask a language model whether each point on Earth is land or water, and watch the map appear.")
    parser.add_argument("--port", type=int, default=8765, help="local port (default: 8765)")
    parser.add_argument("--data-dir", type=Path, metavar="PATH",
                        help="where runs and providers are stored (default: per-user data directory)")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--reload", action="store_true", help="restart on source changes (development)")
    parser.add_argument("--version", action="version", version=f"earthdots {version()}")
    args = parser.parse_args()
    if args.data_dir:
        # The app factory runs in the server process (and again on reload), so it reads the environment.
        # Set explicitly so a database named in a .env file cannot take precedence over the flag.
        home = args.data_dir.expanduser().resolve()
        os.environ["EARTHDOTS_HOME"] = str(home)
        os.environ["EARTHDOTS_DATABASE"] = str(home / "earthdots.sqlite3")
    settings = Settings.from_env()
    url = f"http://127.0.0.1:{args.port}"
    # Flushed so the address shows up at once when the output is piped or logged.
    print(f"\n  earthdots {version()}\n  ➜  {url}\n  data: {settings.database}\n", flush=True)
    if not (settings.web_dir / "index.html").is_file():
        print("  The web interface has not been built yet. Run: npm ci && npm run build\n", flush=True)
    elif not args.no_open and not args.reload:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    # Bound to this machine only: the API can spend provider credits and has no authentication.
    uvicorn.run("earthdots.app:create_app", factory=True, host="127.0.0.1", port=args.port,
                reload=args.reload, timeout_graceful_shutdown=3, log_level="warning")


if __name__ == "__main__":
    main()
