"""Mini Desktop App launcher for Study Planner (Waitress WSGI + PyWebView / Edge App window)."""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent
APP_DATA_DIR = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "StudyPlanner"
LOG_FILE = APP_DATA_DIR / "desktop.log"

DOCKER_FALLBACK_PATHS = (
    Path(os.getenv("LOCALAPPDATA") or "") / "Programs" / "DockerDesktop" / "resources" / "bin" / "docker.exe",
    Path(r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"),
)
DOCKER_DESKTOP_EXE_PATHS = (
    Path(os.getenv("LOCALAPPDATA") or "") / "Programs" / "DockerDesktop" / "Docker Desktop.exe",
    Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"),
)


def _setup_logging() -> logging.Logger:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout) if sys.stdout else logging.NullHandler(),
        ],
    )
    return logging.getLogger("study_planner.desktop")


def _show_error_dialog(title: str, message: str) -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
            return
        except Exception:
            pass
    print(f"{title}: {message}", file=sys.stderr)


def check_health(base_url: str, timeout: float = 2.0) -> bool:
    """Return True if /api/v1/health responds with HTTP 200."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/v1/health", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _find_docker_cli() -> str | None:
    if found := shutil.which("docker"):
        return found
    for candidate in DOCKER_FALLBACK_PATHS:
        if candidate.is_file():
            return str(candidate)
    return None


def ensure_postgres_running(db_url: str, logger: logging.Logger, allow_docker: bool = True) -> None:
    """Ensure local PostgreSQL is reachable; start Docker container if needed."""
    parsed = urlparse(db_url.replace("postgresql+psycopg://", "postgresql://"))
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432

    if _tcp_open(host, port):
        return
    if not allow_docker or host not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError(f"PostgreSQL is not reachable at {host}:{port}.")

    docker_cli = _find_docker_cli()
    if not docker_cli:
        raise RuntimeError(
            f"PostgreSQL is not running on {host}:{port} and Docker CLI was not found."
        )

    docker_dir = str(Path(docker_cli).parent)
    env = os.environ.copy()
    if docker_dir not in env.get("PATH", ""):
        env["PATH"] = docker_dir + os.pathsep + env.get("PATH", "")

    logger.info("PostgreSQL not yet open at %s:%s; starting Docker container...", host, port)
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.run(
        [docker_cli, "compose", "up", "-d"],
        cwd=str(ROOT_DIR),
        env=env,
        capture_output=True,
        text=True,
        creationflags=creationflags,
        check=False,
    )
    if proc.returncode != 0:
        # Attempt to launch Docker Desktop if the daemon is asleep
        for exe in DOCKER_DESKTOP_EXE_PATHS:
            if exe.is_file():
                logger.info("Starting Docker Desktop (%s)...", exe)
                subprocess.Popen([str(exe)], creationflags=creationflags)
                break
        deadline = time.time() + 45
        while time.time() < deadline:
            time.sleep(2)
            retry = subprocess.run(
                [docker_cli, "compose", "up", "-d"],
                cwd=str(ROOT_DIR),
                env=env,
                capture_output=True,
                text=True,
                creationflags=creationflags,
                check=False,
            )
            if retry.returncode == 0 or _tcp_open(host, port):
                break

    deadline = time.time() + 30
    while time.time() < deadline:
        if _tcp_open(host, port):
            return
        time.sleep(1)

    raise RuntimeError(
        f"Timed out waiting for PostgreSQL on {host}:{port}. Start Docker Desktop and try again."
    )


def _find_edge_or_chrome() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


def open_browser_app_window(target_url: str, logger: logging.Logger) -> None:
    """Open URL in standalone Edge/Chrome --app mode (no browser tabs/address bar)."""
    exe = _find_edge_or_chrome()
    if not exe:
        import webbrowser

        webbrowser.open(target_url)
        return
    profile_dir = APP_DATA_DIR / "browser_app"
    profile_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Launching standalone browser-app window via %s", exe)
    subprocess.Popen(
        [
            exe,
            f"--app={target_url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1280,820",
        ]
    )


def start_waitress_server(host: str, port: int, logger: logging.Logger):
    """Create Flask app, ensure migrations are current, and serve with Waitress."""
    from flask_migrate import upgrade as alembic_upgrade
    from waitress import create_server

    from app import create_app

    os.chdir(ROOT_DIR)
    flask_app = create_app("development", config_overrides={"DEBUG": False})
    with flask_app.app_context():
        alembic_upgrade(directory=str(ROOT_DIR / "migrations"))

    server = create_server(flask_app, host=host, port=port, threads=8)
    thread = threading.Thread(target=server.run, name="waitress-desktop", daemon=True)
    thread.start()
    logger.info("Waitress server listening on http://%s:%s", host, port)
    return server


def launch_desktop(args: argparse.Namespace) -> int:
    logger = _setup_logging()
    base_url = (args.remote_url or "").strip().rstrip("/")
    server = None

    if not base_url:
        base_url = f"http://{args.host}:{args.port}"
        if not check_health(base_url):
            from dotenv import load_dotenv

            load_dotenv(ROOT_DIR / ".env")
            db_url = os.getenv(
                "DATABASE_URL",
                "postgresql+psycopg://study_planner:study_planner_dev@localhost:5432/study_planner_dev",
            )
            ensure_postgres_running(db_url, logger, allow_docker=not args.no_docker)
            server = start_waitress_server(args.host, args.port, logger)
            for _ in range(30):
                if check_health(base_url):
                    break
                time.sleep(0.25)

    start_url = f"{base_url}/dashboard"
    if args.mode == "browser-app":
        open_browser_app_window(start_url, logger)
        if server is not None:
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                server.close()
        return 0

    try:
        import webview
    except ImportError:
        logger.warning("pywebview unavailable; falling back to Edge/Chrome app window.")
        open_browser_app_window(start_url, logger)
        return 0

    webview_storage = APP_DATA_DIR / "webview"
    webview_storage.mkdir(parents=True, exist_ok=True)
    icon_path = ROOT_DIR / "app" / "static" / "img" / "icon.ico"

    window = webview.create_window(
        "Study Planner",
        url=start_url,
        width=1280,
        height=820,
        min_size=(420, 640),
        background_color="#FAF9F7",
    )

    try:
        webview.start(
            private_mode=False,
            storage_path=str(webview_storage),
            icon=str(icon_path) if icon_path.is_file() else None,
        )
    finally:
        if server is not None:
            server.close()
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Study Planner Mini Desktop App")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("STUDY_PLANNER_DESKTOP_PORT", "5175")),
    )
    parser.add_argument(
        "--remote-url",
        default=os.getenv("STUDY_PLANNER_REMOTE_URL", ""),
        help="Optional cloud deployment URL (skips local Postgres & Waitress).",
    )
    parser.add_argument(
        "--mode",
        choices=("window", "browser-app"),
        default="window",
    )
    parser.add_argument("--no-docker", action="store_true")
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        raise SystemExit(launch_desktop(parse_args()))
    except Exception as exc:
        _show_error_dialog(
            "Study Planner Desktop Error",
            f"Could not start Study Planner:\n\n{exc}\n\nSee log: {LOG_FILE}",
        )
        raise SystemExit(1)
