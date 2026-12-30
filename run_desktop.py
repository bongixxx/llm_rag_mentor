"""Запуск десктопного приложения «Аргумент» (pywebview + локальный FastAPI + React).

Примеры:
  python run_desktop.py
  python run_desktop.py --browser
  python run_desktop.py --port 8765
  python run_desktop.py --smoke-test
"""
from __future__ import annotations

import argparse
import ctypes
import logging
import socket
import sys
import threading
import time
import traceback
import webbrowser

import requests
import uvicorn

import config as C
from desktop.local_api import create_local_app


def _setup_logging() -> logging.Logger:
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_path = C.DATA_DIR / "argument.log"
    logger = logging.getLogger("argument")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)
    return logger


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(f"{url}/local/health", timeout=1.0)
            if r.ok:
                return True
        except requests.RequestException:
            time.sleep(0.1)
    return False


def _show_error(title: str, message: str) -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        print(f"{title}: {message}", file=sys.stderr)


def _run_smoke_test(logger: logging.Logger) -> int:
    import parsers  # noqa: F401
    import rag  # noqa: F401
    import webview  # noqa: F401

    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_local_app()
    server_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None)
    server = uvicorn.Server(server_config)
    server_err: list[str] = []

    def _run_srv():
        try:
            server.run()
        except Exception:
            server_err.append(traceback.format_exc())

    thread = threading.Thread(target=_run_srv, daemon=True)
    thread.start()
    try:
        if not _wait_ready(url, timeout=15.0):
            extra = f"\n{server_err[0]}" if server_err else ""
            raise RuntimeError(f"Локальный сервер не ответил на /local/health{extra}")
        r_status = requests.get(f"{url}/local/status", timeout=10)
        r_status.raise_for_status()
        r_index = requests.get(f"{url}/", timeout=5)
        r_index.raise_for_status()
        if "Аргумент" not in r_index.text:
            raise RuntimeError("Главная страница не содержит заголовок 'Аргумент'")
        logger.info("SMOKE_OK")
        if sys.stdout is not None:
            print("SMOKE_OK")
        return 0
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def main() -> int:
    ap = argparse.ArgumentParser(description="Запуск десктопного приложения «Аргумент»")
    ap.add_argument("--port", type=int, default=0, help="порт локального API (0 — авто)")
    ap.add_argument("--browser", action="store_true", help="открыть в системном браузере вместо pywebview")
    ap.add_argument("--smoke-test", action="store_true", help="проверка сборки без открытия окна")
    a = ap.parse_args()

    logger = _setup_logging()

    try:
        if a.smoke_test:
            return _run_smoke_test(logger)

        port = a.port or _find_free_port()
        url = f"http://127.0.0.1:{port}"
        app = create_local_app()
        logger.info("Запуск «Аргумент» на %s (frozen=%s, data=%s)", url, C.IS_FROZEN, C.DATA_DIR)

        if a.browser:
            def _open():
                _wait_ready(url)
                webbrowser.open(url)

            threading.Thread(target=_open, daemon=True).start()
            uvicorn.run(app, host="127.0.0.1", port=port, log_config=None)
            return 0

        server_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None)
        server = uvicorn.Server(server_config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        if not _wait_ready(url, timeout=15.0):
            raise RuntimeError("Не удалось запустить локальный API-сервер.")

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
    except Exception:
        tb = traceback.format_exc()
        logger.error("Критическая ошибка:\n%s", tb)
        if not a.smoke_test:
            _show_error(
                "Аргумент — ошибка запуска",
                f"Не удалось запустить приложение.\nПодробности записаны в:\n{C.DATA_DIR / 'argument.log'}",
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
