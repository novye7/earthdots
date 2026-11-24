"""Where the data lives and how the environment configures the server."""
import dataclasses
import os
import sys
from pathlib import Path

import pytest

from earthdots import __main__ as entry
from earthdots import config
from earthdots.config import Settings, default_home, resolve_database


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private home and working directory, so nothing resolves to the developer's real data."""
    home = tmp_path / "home"
    work = tmp_path / "work"
    home.mkdir()
    work.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("XDG_DATA_HOME", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(work)
    return home


def test_settings_fields_and_defaults(home):
    assert {field.name for field in dataclasses.fields(Settings)} == {
        "database", "truth_path", "web_dir", "live_point_limit", "allowed_hosts", "demo_delay", "retry_delay"}
    settings = Settings()
    assert settings.allowed_hosts == ("localhost", "127.0.0.1", "[::1]")
    assert settings.database == default_home() / "earthdots.sqlite3"
    assert settings.truth_path == config.TRUTH_PATH and settings.web_dir == config.PACKAGE / "web"
    assert settings.live_point_limit is None
    assert settings.demo_delay == 0.006 and settings.retry_delay == 1.0
    assert not hasattr(config, "ROOT") and not hasattr(config, "MODEL")


def test_per_user_default_location(home, monkeypatch):
    assert home in default_home().parents and default_home().name == "earthdots"
    assert resolve_database() == default_home() / "earthdots.sqlite3"
    assert Settings.from_env().database == default_home() / "earthdots.sqlite3"
    # Resolving a location never creates it.
    assert not default_home().exists()


@pytest.mark.parametrize("platform,variables,expected", [
    ("darwin", {}, "{home}/Library/Application Support/earthdots"),
    ("darwin", {"XDG_DATA_HOME": "{tmp}/xdg"}, "{home}/Library/Application Support/earthdots"),
    ("linux", {}, "{home}/.local/share/earthdots"),
    ("linux", {"XDG_DATA_HOME": "{tmp}/xdg"}, "{tmp}/xdg/earthdots"),
    ("linux", {"XDG_DATA_HOME": ""}, "{home}/.local/share/earthdots"),
    ("freebsd14", {}, "{home}/.local/share/earthdots"),
    ("win32", {"LOCALAPPDATA": "{tmp}/AppData/Local"}, "{tmp}/AppData/Local/earthdots"),
    ("win32", {}, "{home}/AppData/Local/earthdots"),
])
def test_default_home_follows_each_platform(home, tmp_path, monkeypatch, platform, variables, expected):
    monkeypatch.setattr(sys, "platform", platform)
    for name, value in variables.items():
        monkeypatch.setenv(name, value.format(tmp=tmp_path))
    assert default_home() == Path(expected.format(home=home, tmp=tmp_path))
    assert resolve_database() == default_home() / "earthdots.sqlite3"


def test_database_variable_wins_over_everything(home, tmp_path, monkeypatch):
    legacy = Path.cwd() / "runs" / "earthdots.sqlite3"
    legacy.parent.mkdir()
    legacy.touch()
    monkeypatch.setenv("EARTHDOTS_HOME", str(tmp_path / "data-home"))
    monkeypatch.setenv("EARTHDOTS_DATABASE", str(tmp_path / "explicit" / "custom-name.db"))
    assert resolve_database() == tmp_path / "explicit" / "custom-name.db"
    assert Settings.from_env().database == tmp_path / "explicit" / "custom-name.db"
    monkeypatch.setenv("EARTHDOTS_DATABASE", "~/in-home/runs.db")
    assert resolve_database() == home / "in-home" / "runs.db"
    # An empty value is the same as an unset one.
    monkeypatch.setenv("EARTHDOTS_DATABASE", "")
    assert resolve_database() == tmp_path / "data-home" / "earthdots.sqlite3"


def test_home_variable_wins_over_legacy_and_default(home, tmp_path, monkeypatch):
    legacy = Path.cwd() / "runs" / "earthdots.sqlite3"
    legacy.parent.mkdir()
    legacy.touch()
    monkeypatch.setenv("EARTHDOTS_HOME", str(tmp_path / "data-home"))
    assert resolve_database() == tmp_path / "data-home" / "earthdots.sqlite3"
    assert Settings.from_env().database == tmp_path / "data-home" / "earthdots.sqlite3"
    monkeypatch.setenv("EARTHDOTS_HOME", "~/earthdots-data")
    assert resolve_database() == home / "earthdots-data" / "earthdots.sqlite3"
    monkeypatch.setenv("EARTHDOTS_HOME", "")
    assert resolve_database() == legacy


def test_legacy_checkout_database_is_kept_in_place(home, monkeypatch):
    legacy = Path.cwd() / "runs" / "earthdots.sqlite3"
    assert resolve_database() == default_home() / "earthdots.sqlite3"
    # Only an existing file counts; an empty runs/ folder or a directory of that name does not.
    legacy.parent.mkdir()
    assert resolve_database() == default_home() / "earthdots.sqlite3"
    legacy.mkdir()
    assert resolve_database() == default_home() / "earthdots.sqlite3"
    legacy.rmdir()
    legacy.write_bytes(b"")
    assert resolve_database() == legacy
    assert Settings.from_env().database == legacy
    # It is found relative to the working directory, not the package.
    elsewhere = home / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert resolve_database() == default_home() / "earthdots.sqlite3"


@pytest.mark.parametrize("value,expected", [(None, None), ("", None), ("   ", None), ("1", 1), (" 25 ", 25),
                                            ("16200", 16200)])
def test_live_point_limit_from_environment(home, monkeypatch, value, expected):
    if value is not None:
        monkeypatch.setenv("EARTHDOTS_LIVE_POINT_LIMIT", value)
    assert Settings.from_env().live_point_limit == expected


@pytest.mark.parametrize("value", ["0", "-1", "ten", "1.5"])
def test_invalid_live_point_limit_is_rejected(home, monkeypatch, value):
    monkeypatch.setenv("EARTHDOTS_LIVE_POINT_LIMIT", value)
    with pytest.raises(ValueError):
        Settings.from_env()


def test_from_env_reads_dotenv_files_without_overriding_the_environment(home, tmp_path, monkeypatch):
    data = tmp_path / "data-home"
    data.mkdir()
    (Path.cwd() / ".env").write_text(
        f"EARTHDOTS_HOME={data}\nEARTHDOTS_LIVE_POINT_LIMIT=7\nEXAMPLE_SHARED=from-cwd\nEXAMPLE_CWD_KEY=cwd-key\n")
    (data / ".env").write_text("EXAMPLE_SHARED=from-data-dir\nEXAMPLE_DATA_KEY=data-key\nEXAMPLE_REAL=from-file\n")
    monkeypatch.setenv("EXAMPLE_REAL", "from-environment")
    settings = Settings.from_env()
    # The working directory's file can choose the data directory, whose own file is then read too.
    assert settings.database == data / "earthdots.sqlite3" and settings.live_point_limit == 7
    assert os.environ["EXAMPLE_CWD_KEY"] == "cwd-key" and os.environ["EXAMPLE_DATA_KEY"] == "data-key"
    # Earlier sources win: the real environment, then the working directory, then the data directory.
    assert os.environ["EXAMPLE_SHARED"] == "from-cwd" and os.environ["EXAMPLE_REAL"] == "from-environment"
    monkeypatch.setenv("EARTHDOTS_LIVE_POINT_LIMIT", "9")
    assert Settings.from_env().live_point_limit == 9


def run_main(monkeypatch, capsys, *arguments):
    started = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda *args, **options: started.update(args=args, **options))
    monkeypatch.setattr(entry.webbrowser, "open", lambda url: pytest.fail("The browser must not be opened"))
    monkeypatch.setattr(sys, "argv", ["earthdots", "--no-open", *arguments])
    entry.main()
    return started, capsys.readouterr().out


def test_command_line_serves_locally_from_the_data_directory(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EARTHDOTS_DATABASE", str(tmp_path / "ignored.sqlite3"))
    started, output = run_main(monkeypatch, capsys, "--port", "9123", "--data-dir", str(tmp_path / "chosen"))
    # The flag sets both variables, because the app factory reads the environment again in the server.
    assert os.environ["EARTHDOTS_HOME"] == str((tmp_path / "chosen").resolve())
    assert os.getenv("EARTHDOTS_DATABASE") == str((tmp_path / "chosen").resolve() / "earthdots.sqlite3")
    assert Settings.from_env().database == (tmp_path / "chosen").resolve() / "earthdots.sqlite3"
    assert started["args"] == ("earthdots.app:create_app",) and started["factory"] is True
    assert started["host"] == "127.0.0.1" and started["port"] == 9123 and started["reload"] is False
    assert "http://127.0.0.1:9123" in output and str((tmp_path / "chosen").resolve()) in output
    assert not (tmp_path / "chosen").exists()


def test_command_line_defaults(home, monkeypatch, capsys):
    started, output = run_main(monkeypatch, capsys)
    assert started["host"] == "127.0.0.1" and started["port"] == 8765
    assert str(default_home() / "earthdots.sqlite3") in output
    with pytest.raises(SystemExit) as version:
        run_main(monkeypatch, capsys, "--version")
    assert version.value.code == 0 and capsys.readouterr().out.strip() == f"earthdots {config.version()}"


def test_data_dir_flag_wins_over_a_dotenv_database(home, tmp_path, monkeypatch, capsys):
    # Regression: the flag wins even when a .env file names another database.
    (Path.cwd() / ".env").write_text(f"EARTHDOTS_DATABASE={tmp_path / 'from-dotenv.sqlite3'}\n")
    _, output = run_main(monkeypatch, capsys, "--data-dir", str(tmp_path / "chosen"))
    assert Settings.from_env().database == (tmp_path / "chosen").resolve() / "earthdots.sqlite3"
    assert str(tmp_path / "from-dotenv.sqlite3") not in output
