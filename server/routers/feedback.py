"""Сбор оценок ответов, просмотр отзывов преподавателем, KPI-статистика и экспорт CSV."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..deps import get_current_user, get_db, require_teacher
from ..models import Feedback, User
from ..schemas import FeedbackCreateRequest, FeedbackOut, FeedbackStatsOut

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


def _to_out(fb: Feedback) -> FeedbackOut:
    return FeedbackOut(
        id=fb.id,
        user_id=fb.user_id,
        username=fb.user.username if fb.user else None,
        full_name=fb.user.full_name if fb.user else None,
        course_ids=list(fb.course_ids or []),
        question=fb.question,
        answer=fb.answer,
        status=fb.status,
        sources=list(fb.sources or []),
        rating=fb.rating,
        reason=fb.reason,
        model=fb.model,
        created_at=fb.created_at,
    )


@router.post("", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    body: FeedbackCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    reason = body.reason.strip() if isinstance(body.reason, str) and body.reason.strip() else None
    fb = Feedback(
        user_id=user.id,
        course_ids=[str(c).strip() for c in body.course_ids if str(c).strip()],
        question=body.question.strip(),
        answer=body.answer.strip(),
        status=body.status.strip(),
        sources=[str(s).strip() for s in body.sources if str(s).strip()],
        rating=body.rating,
        reason=reason,
        model=body.model.strip(),
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    fb.user = user
    return _to_out(fb)


@router.get("", response_model=list[FeedbackOut])
def list_feedback(
    rating: int | None = Query(default=None),
    course_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    stmt = select(Feedback).options(joinedload(Feedback.user)).order_by(Feedback.id.desc())
    if rating in (1, -1):
        stmt = stmt.where(Feedback.rating == rating)
    rows = db.scalars(stmt).all()
    if course_id:
        rows = [r for r in rows if course_id in (r.course_ids or [])]
    sliced = rows[offset:offset + limit]
    return [_to_out(r) for r in sliced]


@router.get("/stats", response_model=FeedbackStatsOut)
def feedback_stats(
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    rows = db.scalars(select(Feedback)).all()
    total = len(rows)
    pos = sum(1 for r in rows if r.rating == 1)
    neg = sum(1 for r in rows if r.rating == -1)
    accuracy = (pos / total) if total else None

    by_reason: dict[str, int] = {}
    by_course_raw: dict[str, list[int]] = {}
    for r in rows:
        if r.rating == -1 and r.reason:
            by_reason[r.reason] = by_reason.get(r.reason, 0) + 1
        cids = r.course_ids or ["unspecified"]
        for cid in cids:
            bucket = by_course_raw.setdefault(cid, [0, 0])
            if r.rating == 1:
                bucket[0] += 1
            else:
                bucket[1] += 1

    by_reason_sorted = dict(sorted(by_reason.items(), key=lambda kv: (-kv[1], kv[0])))
    by_course: dict[str, dict[str, int | float | None]] = {}
    for cid, (p, n) in sorted(by_course_raw.items()):
        t = p + n
        by_course[cid] = {
            "total": t,
            "positive": p,
            "negative": n,
            "accuracy": (p / t) if t else None,
        }

    return FeedbackStatsOut(
        total=total,
        positive=pos,
        negative=neg,
        accuracy=accuracy,
        kpi_met=(accuracy is not None and accuracy >= 0.8),
        by_reason=by_reason_sorted,
        by_course=by_course,
    )


@router.get("/export.csv")
def export_feedback_csv(
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    rows = db.scalars(
        select(Feedback).options(joinedload(Feedback.user)).order_by(Feedback.id.asc())
    ).all()
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([
        "id", "created_at", "username", "course_ids", "rating",
        "reason", "status", "question", "answer", "sources", "model",
    ])
    for r in rows:
        writer.writerow([
            r.id,
            r.created_at.isoformat(),
            r.user.username if r.user else "",
            ",".join(r.course_ids or []),
            r.rating,
            r.reason or "",
            r.status,
            r.question,
            r.answer,
            " | ".join(r.sources or []),
            r.model,
        ])
    data = buf.getvalue().encode("utf-8-sig")
    return StreamingResponse(
        io.BytesIO(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="feedback_export.csv"'},
    )
