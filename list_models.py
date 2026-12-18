"""Показывает id моделей, доступных на сервере LM Studio. Эти id нужны для LLM_MODEL и EMBED_MODEL."""
import requests
import config as C

try:
    for m in requests.get(f"{C.LMSTUDIO_URL}/models", timeout=10).json()["data"]:
        print(m["id"])
except requests.ConnectionError:
    print("Сервер LM Studio не запущен: вкладка Developer → Start Server.")
