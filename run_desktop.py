"""Запуск десктопного приложения «Аргумент» (pywebview + локальный FastAPI + React).

Примеры:
  python run_desktop.py
  python run_desktop.py --browser
  python run_desktop.py --port 8765
"""
from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser

import requests
import uvicorn

from desktop.local_api import create_local_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(f"{url}/local/status", timeout=0.5)
            if r.ok:
                return
        except requests.RequestException:
            time.sleep(0.1)


def main() -> int:
    ap = argparse.ArgumentParser(description="Запуск десктопного приложения «Аргумент»")
    ap.add_argument("--port", type=int, default=0, help="порт локального API (0 — авто)")
    ap.add_argument("--browser", action="store_true", help="открыть в системном браузере вместо pywebview")
    a = ap.parse_args()

    port = a.port or _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_local_app()

    if a.browser:
        def _open():
            _wait_ready(url)
            webbrowser.open(url)

        threading.Thread(target=_open, daemon=True).start()
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
        return 0

    server_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(server_config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_ready(url)

    try:
        import webview

        webview.create_window(
            "Аргумент — ИИ-наставник",
            url,
            width=1360,
            height=860,
            min_size=(1024, 680),
        )
        webview.start()
    finally:
        server.should_exit = True
        thread.join(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
