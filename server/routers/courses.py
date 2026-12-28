"""Управление курсами, файлами методичек, index-bundle и manifest синхронизации."""
from __future__ import annotations

import hashlib
import re
import shutil
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import get_current_user, get_db, get_settings, require_teacher
from ..models import Course, CourseFile, QuizQuestion, User, utcnow
from ..schemas import (
    CourseCreateRequest,
    CourseFileOut,
    CourseOut,
    CourseUpdateRequest,
    SyncManifestOut,
)

router = APIRouter(prefix="/api/courses", tags=["courses"])

ALLOWED_EXTS = {".docx", ".pdf", ".pptx", ".xlsx"}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def _slugify(text: str) -> str:
    trans = "".join(_TRANSLIT.get(ch, ch) for ch in text.lower())
    slug = re.sub(r"[^a-z0-9]+", "-", trans).strip("-")
    if not slug:
        return f"course-{uuid.uuid4().hex[:8]}"
    return slug[:48].rstrip("-")


def _safe_filename(raw_name: str | None) -> str:
    if not raw_name:
        raise HTTPException(status_code=400, detail="Пустое имя файла.")
    # Отсекаем любые каталоги (POSIX и Windows разделители)
    normalized = raw_name.replace("\\", "/")
    if ".." in normalized.split("/"):
        raise HTTPException(status_code=400, detail="Недопустимое имя файла.")
    name = PurePosixPath(normalized).name.strip()
    if not name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="Недопустимое имя файла.")
    return name


def _safe_rel_path(raw_rel: str | None, fallback: str) -> str:
    if not raw_rel:
        return fallback
    norm = raw_rel.replace("\\", "/").strip("/")
    parts = [p for p in norm.split("/") if p]
    if any(p == ".." for p in parts) or norm.startswith("/") or ":" in (parts[0] if parts else ""):
        raise HTTPException(status_code=400, detail="Недопустимый относительный путь.")
    return "/".join(parts) or fallback


def _course_dir(settings: Settings, course_id: str) -> Path:
    return settings.storage_dir / "courses" / course_id


def _bundle_path(settings: Settings, course_id: str) -> Path:
    return _course_dir(settings, course_id) / "index_bundle.zip"


def _file_to_out(f: CourseFile) -> CourseFileOut:
    out = CourseFileOut.model_validate(f)
    out.download_url = f"/api/courses/{f.course_id}/files/{f.id}/download"
    return out


def _course_to_out(db: Session, settings: Settings, course: Course) -> CourseOut:
    files_count = int(
        db.scalar(select(func.count(CourseFile.id)).where(CourseFile.course_id == course.id)) or 0
    )
    approved_quiz_count = int(
        db.scalar(
            select(func.count(QuizQuestion.id)).where(
                QuizQuestion.course_id == course.id,
                QuizQuestion.is_approved.is_(True),
            )
        )
        or 0
    )
    return CourseOut(
        id=course.id,
        title=course.title,
        description=course.description,
        index_hash=course.index_hash,
        embed_model=course.embed_model,
        chunks_count=course.chunks_count,
        files_count=files_count,
        approved_quiz_count=approved_quiz_count,
        has_index_bundle=_bundle_path(settings, course.id).exists(),
        created_at=course.created_at,
        updated_at=course.updated_at,
    )


def _get_course_or_404(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Курс не найден.")
    return course


@router.get("", response_model=list[CourseOut])
def list_courses(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
):
    courses = db.scalars(select(Course).order_by(Course.created_at.desc())).all()
    return [_course_to_out(db, settings, c) for c in courses]


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(
    body: CourseCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    teacher: User = Depends(require_teacher),
):
    if body.id:
        cid = body.id.strip().lower()
        if not SLUG_RE.match(cid):
            raise HTTPException(
                status_code=400,
                detail="ID курса может содержать только строчные латинские буквы, цифры, '-' и '_'.",
            )
        if db.get(Course, cid) is not None:
            raise HTTPException(status_code=409, detail="Курс с таким ID уже существует.")
    else:
        base = _slugify(body.title)
        cid = base
        i = 2
        while db.get(Course, cid) is not None:
            cid = f"{base}-{i}"
            i += 1

    course = Course(
        id=cid,
        title=body.title.strip(),
        description=body.description.strip(),
        created_by=teacher.id,
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return _course_to_out(db, settings, course)


@router.get("/{course_id}", response_model=CourseOut)
def get_course(
    course_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
):
    course = _get_course_or_404(db, course_id)
    return _course_to_out(db, settings, course)


@router.patch("/{course_id}", response_model=CourseOut)
def update_course(
    course_id: str,
    body: CourseUpdateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _teacher: User = Depends(require_teacher),
):
    course = _get_course_or_404(db, course_id)
    if body.title is not None:
        course.title = body.title.strip()
    if body.description is not None:
        course.description = body.description.strip()
    course.updated_at = utcnow()
    db.commit()
    db.refresh(course)
    return _course_to_out(db, settings, course)


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(
    course_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _teacher: User = Depends(require_teacher),
):
    course = _get_course_or_404(db, course_id)
    db.delete(course)
    db.commit()
    cdir = _course_dir(settings, course_id)
    if cdir.exists():
        shutil.rmtree(cdir, ignore_errors=True)


@router.get("/{course_id}/files", response_model=list[CourseFileOut])
def list_files(
    course_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    _get_course_or_404(db, course_id)
    files = db.scalars(
        select(CourseFile)
        .where(CourseFile.course_id == course_id)
        .order_by(CourseFile.id.asc())
    ).all()
    return [_file_to_out(f) for f in files]


@router.post("/{course_id}/files", response_model=CourseFileOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    course_id: str,
    file: UploadFile = File(...),
    doc_id: str = Form(""),
    rel_path: str = Form(""),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    teacher: User = Depends(require_teacher),
):
    course = _get_course_or_404(db, course_id)
    safe_name = _safe_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Неподдерживаемый формат '{ext}'. Разрешены: {', '.join(sorted(ALLOWED_EXTS))}.",
        )
    safe_rel = _safe_rel_path(rel_path, safe_name)

    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Файл превышает максимальный размер {settings.max_upload_mb} МБ.",
        )
    if not data:
        raise HTTPException(status_code=400, detail="Загружен пустой файл.")

    sha256 = hashlib.sha256(data).hexdigest()
    orig_dir = _course_dir(settings, course_id) / "originals"
    orig_dir.mkdir(parents=True, exist_ok=True)
    disk_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest = orig_dir / disk_name
    dest.write_bytes(data)

    rel_storage = dest.relative_to(settings.storage_dir).as_posix()
    record = CourseFile(
        course_id=course_id,
        doc_id=doc_id.strip(),
        filename=safe_name,
        rel_path=safe_rel,
        file_ext=ext,
        size_bytes=len(data),
        sha256=sha256,
        storage_path=rel_storage,
        uploaded_by=teacher.id,
    )
    course.updated_at = utcnow()
    db.add(record)
    db.commit()
    db.refresh(record)
    return _file_to_out(record)


@router.get("/{course_id}/files/{file_id}/download")
def download_file(
    course_id: str,
    file_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
):
    record = db.scalar(
        select(CourseFile).where(CourseFile.id == file_id, CourseFile.course_id == course_id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Файл не найден.")
    disk_path = (settings.storage_dir / record.storage_path).resolve()
    storage_root = settings.storage_dir.resolve()
    if storage_root not in disk_path.parents or not disk_path.exists():
        raise HTTPException(status_code=404, detail="Файл отсутствует в хранилище.")
    return FileResponse(path=disk_path, filename=record.filename, media_type="application/octet-stream")


@router.delete("/{course_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_file(
    course_id: str,
    file_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _teacher: User = Depends(require_teacher),
):
    course = _get_course_or_404(db, course_id)
    record = db.scalar(
        select(CourseFile).where(CourseFile.id == file_id, CourseFile.course_id == course_id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Файл не найден.")
    disk_path = (settings.storage_dir / record.storage_path).resolve()
    storage_root = settings.storage_dir.resolve()
    if storage_root in disk_path.parents and disk_path.exists():
        disk_path.unlink(missing_ok=True)
    db.delete(record)
    course.updated_at = utcnow()
    db.commit()


def _validate_zip_bytes(data: bytes) -> None:
    import io

    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = zf.namelist()
            if not names:
                raise HTTPException(status_code=400, detail="Архив index-bundle пуст.")
            for info in zf.infolist():
                raw = info.filename.replace("\\", "/")
                if raw.startswith("/") or ".." in raw.split("/") or re.match(r"^[A-Za-z]:", raw):
                    raise HTTPException(status_code=400, detail="Архив содержит небезопасные пути.")
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="Загруженный файл не является корректным ZIP-архивом.")


@router.put("/{course_id}/index-bundle", response_model=CourseOut)
async def upload_index_bundle(
    course_id: str,
    file: UploadFile = File(...),
    index_hash: str = Form(""),
    embed_model: str = Form(""),
    chunks_count: int = Form(0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _teacher: User = Depends(require_teacher),
):
    course = _get_course_or_404(db, course_id)
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Архив превышает максимальный размер {settings.max_upload_mb} МБ.",
        )
    _validate_zip_bytes(data)

    bpath = _bundle_path(settings, course_id)
    bpath.parent.mkdir(parents=True, exist_ok=True)
    bpath.write_bytes(data)

    course.index_hash = index_hash.strip() or hashlib.sha256(data).hexdigest()[:16]
    course.embed_model = embed_model.strip() or None
    course.chunks_count = max(0, int(chunks_count))
    course.updated_at = utcnow()
    db.commit()
    db.refresh(course)
    return _course_to_out(db, settings, course)


@router.get("/{course_id}/index-bundle")
def download_index_bundle(
    course_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
):
    _get_course_or_404(db, course_id)
    bpath = _bundle_path(settings, course_id)
    if not bpath.exists():
        raise HTTPException(status_code=404, detail="Пакет индекса ещё не загружен для этого курса.")
    return FileResponse(path=bpath, filename=f"{course_id}_index_bundle.zip", media_type="application/zip")


@router.get("/{course_id}/sync-manifest", response_model=SyncManifestOut)
def sync_manifest(
    course_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
):
    course = _get_course_or_404(db, course_id)
    course_out = _course_to_out(db, settings, course)
    files = db.scalars(
        select(CourseFile)
        .where(CourseFile.course_id == course_id)
        .order_by(CourseFile.id.asc())
    ).all()
    return SyncManifestOut(
        course=course_out,
        files=[_file_to_out(f) for f in files],
        has_index_bundle=course_out.has_index_bundle,
        index_hash=course_out.index_hash,
        embed_model=course_out.embed_model,
        chunks_count=course_out.chunks_count,
        approved_quiz_count=course_out.approved_quiz_count,
    )
