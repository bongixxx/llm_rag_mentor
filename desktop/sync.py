"""Синхронизация курсов, файлов методичек и index-bundle с центральным сервером."""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import requests

import config as C
import rag
from convert_course import convert_single_file
from parsers.common import make_doc_id

from .errors import humanize_detail


class SyncError(Exception):
    """Ошибка взаимодействия с удалённым сервером."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _extract_detail(resp: requests.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get("detail") is not None:
            return humanize_detail(data["detail"])
    except ValueError:
        pass
    if resp.status_code in (502, 503, 504):
        return f"Сервер или туннель недоступен (HTTP {resp.status_code})."
    return f"Сервер вернул неожиданный ответ (HTTP {resp.status_code})."


def remote_request(method: str, server_url: str, path: str,
                   token: str | None = None, timeout: int = 30,
                   **kwargs: Any) -> requests.Response:
    url = f"{server_url.rstrip('/')}{path}"
    headers = dict(kwargs.pop("headers", {}) or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = requests.request(method, url, headers=headers, timeout=timeout, **kwargs)
    except requests.ConnectionError as e:
        raise SyncError(f"Не удаётся подключиться к серверу ({server_url}).", 503) from e
    except requests.Timeout as e:
        raise SyncError("Превышено время ожидания ответа сервера.", 504) from e
    if not resp.ok:
        raise SyncError(_extract_detail(resp), resp.status_code)
    return resp


def _safe_name(raw_name: str) -> str:
    norm = raw_name.replace("\\", "/")
    name = PurePosixPath(norm).name.strip()
    if not name or name in (".", ".."):
        return "document"
    return name


def _validate_and_extract_bundle(data: bytes, course_dir: Path) -> None:
    index_dir = course_dir / "index"
    kb_dir = course_dir / "kb"
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            members = zf.infolist()
            if not members:
                raise SyncError("Получен пустой архив индекса.", 500)
            for info in members:
                raw = info.filename.replace("\\", "/")
                if raw.startswith("/") or ".." in raw.split("/") or re.match(r"^[A-Za-z]:", raw):
                    raise SyncError("Архив индекса содержит небезопасные пути.", 400)
            index_dir.mkdir(parents=True, exist_ok=True)
            for info in members:
                if info.is_dir():
                    continue
                norm = info.filename.replace("\\", "/").lstrip("./")
                payload = zf.read(info)
                if norm.startswith("index/"):
                    rel = norm[len("index/"):]
                    target = (index_dir / rel).resolve()
                    if index_dir.resolve() not in target.parents:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(payload)
                elif norm.startswith("kb/"):
                    rel = norm[len("kb/"):]
                    kb_dir.mkdir(parents=True, exist_ok=True)
                    target = (kb_dir / rel).resolve()
                    if kb_dir.resolve() not in target.parents:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(payload)
                elif norm in ("chunks.json", "embeddings.npy", "meta.json"):
                    (index_dir / norm).write_bytes(payload)
    except zipfile.BadZipFile as e:
        raise SyncError("Сервер вернул повреждённый ZIP-архив индекса.", 500) from e


def sync_course(course_id: str, server_url: str, token: str,
                courses_dir: Path | None = None,
                request_fn=remote_request) -> dict[str, Any]:
    """Синхронизирует метаданные курса и его index-bundle с сервера в локальный кэш."""
    cdir = (Path(courses_dir) if courses_dir is not None else C.COURSES_DIR) / course_id
    cdir.mkdir(parents=True, exist_ok=True)

    manifest = request_fn("GET", server_url, f"/api/courses/{course_id}/sync-manifest", token=token).json()
    (cdir / "course.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    updated_index = False
    meta_path = cdir / "index" / "meta.json"
    local_hash = ""
    if meta_path.exists():
        try:
            local_hash = json.loads(meta_path.read_text(encoding="utf-8")).get("index_hash") or ""
            if not local_hash:
                local_hash = json.loads(meta_path.read_text(encoding="utf-8")).get("kb_hash") or ""
        except (json.JSONDecodeError, OSError):
            local_hash = ""

    remote_hash = manifest.get("index_hash") or ""
    if manifest.get("has_index_bundle") and (not (cdir / "index" / "chunks.json").exists() or local_hash != remote_hash):
        resp = request_fn("GET", server_url, f"/api/courses/{course_id}/index-bundle", token=token, timeout=120)
        _validate_and_extract_bundle(resp.content, cdir)
        # Сохраняем remote index_hash в meta.json для точной проверки актуальности
        if meta_path.exists():
            try:
                m = json.loads(meta_path.read_text(encoding="utf-8"))
                m["index_hash"] = remote_hash
                meta_path.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
            except (json.JSONDecodeError, OSError):
                pass
        updated_index = True

    return {
        "course_id": course_id,
        "updated_index": updated_index,
        "has_index_bundle": bool(manifest.get("has_index_bundle")),
        "index_hash": remote_hash,
        "files_count": len(manifest.get("files", [])),
        "chunks_count": manifest.get("chunks_count", 0),
    }


def download_course_file(course_id: str, file_id: int, filename: str,
                         server_url: str, token: str,
                         courses_dir: Path | None = None,
                         request_fn=remote_request) -> Path:
    """Скачивает оригинал файла курса в локальный кэш (если его ещё нет)."""
    files_dir = (Path(courses_dir) if courses_dir is not None else C.COURSES_DIR) / course_id / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    safe = _safe_name(filename)
    dest = files_dir / f"{file_id}_{safe}"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    resp = request_fn(
        "GET", server_url, f"/api/courses/{course_id}/files/{file_id}/download",
        token=token, timeout=120,
    )
    dest.write_bytes(resp.content)
    return dest


def pack_course_bundle(course_dir: Path) -> bytes:
    """Упаковывает index/ и kb/ курса в ZIP-байты."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for folder in ("index", "kb"):
            fdir = course_dir / folder
            if not fdir.exists():
                continue
            for p in sorted(fdir.rglob("*")):
                if p.is_file():
                    arc = f"{folder}/{p.relative_to(fdir).as_posix()}"
                    zf.write(p, arcname=arc)
    return buf.getvalue()


def build_and_upload_course_bundle(course_id: str, server_url: str, token: str,
                                   courses_dir: Path | None = None,
                                   request_fn=remote_request) -> dict[str, Any]:
    """Преподаватель: скачивает файлы курса, парсит, строит индекс через LM Studio и грузит на сервер."""
    cdir = (Path(courses_dir) if courses_dir is not None else C.COURSES_DIR) / course_id
    kb_dir = cdir / "kb"
    index_dir = cdir / "index"
    manifest = request_fn("GET", server_url, f"/api/courses/{course_id}/sync-manifest", token=token).json()
    course_title = manifest.get("course", {}).get("title") or course_id
    files = manifest.get("files", [])
    if not files:
        raise SyncError("В курсе пока нет загруженных файлов.", 400)

    # Очищаем предыдущие сгенерированные md-файлы курса перед пересборкой
    if kb_dir.exists():
        for old in kb_dir.glob("*.md"):
            old.unlink(missing_ok=True)
    kb_dir.mkdir(parents=True, exist_ok=True)

    used_ids: set[str] = set()
    converted = 0
    for f in files:
        local_path = download_course_file(
            course_id, int(f["id"]), f["filename"], server_url, token,
            courses_dir=courses_dir, request_fn=request_fn,
        )
        rel_str = f.get("rel_path") or f["filename"]
        doc_id = (f.get("doc_id") or "").strip() or make_doc_id(Path(rel_str), used_ids)
        used_ids.add(doc_id)
        convert_single_file(local_path, kb_dir, doc_id=doc_id, course=course_title, source=rel_str)
        converted += 1

    meta = rag.build_index(kb_dir=kb_dir, index_dir=index_dir, course_id=course_id)
    bundle_bytes = pack_course_bundle(cdir)
    resp = request_fn(
        "PUT", server_url, f"/api/courses/{course_id}/index-bundle",
        token=token, timeout=180,
        data={
            "index_hash": meta["kb_hash"],
            "embed_model": meta["embed_model"],
            "chunks_count": str(meta["chunks"]),
        },
        files={"file": (f"{course_id}_index_bundle.zip", bundle_bytes, "application/zip")},
    )
    return {
        "course": resp.json(),
        "converted_files": converted,
        "chunks_count": meta["chunks"],
        "index_hash": meta["kb_hash"],
        "embed_model": meta["embed_model"],
    }
