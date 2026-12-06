"""Phase 8 tests for Mini Desktop App packaging, PNG/ICO PWA icons & Waitress WSGI server."""

from __future__ import annotations

import os
import socket
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

import desktop_app

RUN_PG_TESTS = os.getenv("RUN_PG_INTEGRATION_TESTS") == "1"


def test_pwa_and_windows_icons_present_and_valid(client):
    img_dir = Path("app/static/img")
    for fname, expected_size in (("icon-192.png", (192, 192)), ("icon-512.png", (512, 512))):
        fpath = img_dir / fname
        assert fpath.is_file()
        with Image.open(fpath) as im:
            assert im.size == expected_size
        resp = client.get(f"/static/img/{fname}")
        assert resp.status_code == 200

    assert (img_dir / "icon.ico").is_file()

    manifest = client.get("/manifest.json").get_json()
    png_sizes = {
        icon["sizes"]
        for icon in manifest["icons"]
        if icon["type"] == "image/png"
    }
    assert {"192x192", "512x512"} <= png_sizes


def test_desktop_app_cli_args_parsing():
    args = desktop_app.parse_args(
        ["--port", "5188", "--mode", "browser-app", "--remote-url", "https://study.example.com", "--no-docker"]
    )
    assert args.port == 5188
    assert args.mode == "browser-app"
    assert args.remote_url == "https://study.example.com"
    assert args.no_docker is True


@pytest.mark.skipif(
    not RUN_PG_TESTS,
    reason="Set RUN_PG_INTEGRATION_TESTS=1 to test Waitress desktop server against PostgreSQL.",
)
def test_desktop_waitress_server_boots_and_serves_health():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    logger = desktop_app._setup_logging()
    server = desktop_app.start_waitress_server("127.0.0.1", port, logger)
    try:
        assert desktop_app.check_health(f"http://127.0.0.1:{port}", timeout=3.0) is True
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/manifest.json", timeout=3.0) as resp:
            assert resp.status == 200
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/static/img/icon-192.png", timeout=3.0) as resp:
            assert resp.status == 200
    finally:
        server.close()
