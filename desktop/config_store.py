"""Локальное хранение настроек десктопного клиента (JSON)."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import config as C

DEFAULT_CONFIG_PATH = C.DATA_DIR / "desktop_config.json"


class DesktopConfigStore:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else (C.DATA_DIR / "desktop_config.json")
        self._lock = threading.Lock()
        self.data = self._load()
        self.apply_to_rag_config()

    def _defaults(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "server_url": "http://localhost:8000",
            "lmstudio_url": C.LMSTUDIO_URL,
            "llm_model": C.LLM_MODEL,
            "embed_model": C.EMBED_MODEL,
            "auth_token": "",
            "user": None,
            "offline_mode": False,
        }
        bundled = C.BUNDLE_DIR / "desktop_defaults.json"
        if bundled.exists():
            try:
                loaded = json.loads(bundled.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for k in ("server_url", "lmstudio_url", "llm_model", "embed_model"):
                        if loaded.get(k):
                            base[k] = str(loaded[k]).strip()
            except (json.JSONDecodeError, OSError):
                pass
        return base

    def _load(self) -> dict[str, Any]:
        base = self._defaults()
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    base.update(loaded)
            except (json.JSONDecodeError, OSError):
                pass
        return base

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def apply_to_rag_config(self) -> None:
        C.LMSTUDIO_URL = str(self.data.get("lmstudio_url") or C.LMSTUDIO_URL).rstrip("/")
        C.LLM_MODEL = str(self.data.get("llm_model") or C.LLM_MODEL)
        C.EMBED_MODEL = str(self.data.get("embed_model") or C.EMBED_MODEL)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self.data.get(key, default)

    def public_settings(self) -> dict[str, Any]:
        with self._lock:
            return {
                "server_url": self.data["server_url"],
                "lmstudio_url": self.data["lmstudio_url"],
                "llm_model": self.data["llm_model"],
                "embed_model": self.data["embed_model"],
                "offline_mode": bool(self.data["offline_mode"]),
            }

    def update(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            for k, v in kwargs.items():
                if k == "server_url" and v is not None:
                    self.data[k] = str(v).strip().rstrip("/")
                elif k == "lmstudio_url" and v is not None:
                    self.data[k] = str(v).strip().rstrip("/")
                elif k in ("llm_model", "embed_model") and v is not None:
                    self.data[k] = str(v).strip()
                elif k in ("auth_token", "user", "offline_mode"):
                    self.data[k] = v
            self._save()
            self.apply_to_rag_config()
            return dict(self.data)
