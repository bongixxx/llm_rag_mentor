"""Банк вопросов самопроверки, одобрение преподавателем и попытки студентов."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import get_course_for_user, user_can_access_course
from ..deps import get_current_user, get_db, require_teacher
from ..models import Course, QuizAttempt, QuizQuestion, User, utcnow
from ..schemas import (
    MyAttemptsOut,
    QuizAnswerRequest,
    QuizAnswerResult,
    QuizAttemptOut,
    QuizQuestionBulkCreate,
    QuizQuestionCreate,
    QuizQuestionStudentOut,
    QuizQuestionTeacherOut,
    QuizQuestionUpdate,
    QuizTopicOut,
)

router = APIRouter(prefix="/api", tags=["quiz"])


def _ensure_course(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Курс не найден.")
    return course


@router.get("/courses/{course_id}/quiz/topics", response_model=list[QuizTopicOut])
def list_quiz_topics(
    course_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    get_course_for_user(db, user, course_id)
    questions = db.scalars(
        select(QuizQuestion).where(
            QuizQuestion.course_id == course_id,
            QuizQuestion.is_approved.is_(True),
        )
    ).all()
    grouped: dict[tuple[str, str, str], int] = {}
    for q in questions:
        key = (q.topic, q.doc_id, q.source_ref)
        grouped[key] = grouped.get(key, 0) + 1
    return [
        QuizTopicOut(topic=t, doc_id=d, source_ref=s, questions_count=cnt)
        for (t, d, s), cnt in sorted(grouped.items())
    ]


@router.get("/courses/{course_id}/quiz/questions")
def list_quiz_questions(
    course_id: str,
    topic: str | None = Query(default=None),
    include_drafts: bool = Query(default=True),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    get_course_for_user(db, user, course_id)
    stmt = select(QuizQuestion).where(QuizQuestion.course_id == course_id)
    if topic is not None:
        stmt = stmt.where(QuizQuestion.topic == topic)
    if user.role != "teacher" or not include_drafts:
        stmt = stmt.where(QuizQuestion.is_approved.is_(True))
    stmt = stmt.order_by(QuizQuestion.id.asc())
    questions = db.scalars(stmt).all()
    if user.role == "teacher":
        return [QuizQuestionTeacherOut.model_validate(q) for q in questions]
    return [QuizQuestionStudentOut.model_validate(q) for q in questions]


@router.post(
    "/courses/{course_id}/quiz/questions",
    response_model=QuizQuestionTeacherOut,
    status_code=status.HTTP_201_CREATED,
)
def create_quiz_question(
    course_id: str,
    body: QuizQuestionCreate,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher),
):
    _ensure_course(db, course_id)
    q = QuizQuestion(
        course_id=course_id,
        topic=body.topic.strip(),
        doc_id=body.doc_id.strip(),
        source_ref=body.source_ref.strip(),
        question=body.question.strip(),
        options=[o.strip() for o in body.options],
        correct_index=body.correct_index,
        explanation=body.explanation.strip(),
        evidence=body.evidence.strip(),
        is_approved=body.is_approved,
        created_by=teacher.id,
    )
    db.add(q)
    db.commit()
    db.refresh(q)
    return QuizQuestionTeacherOut.model_validate(q)


@router.post(
    "/courses/{course_id}/quiz/questions/bulk",
    response_model=list[QuizQuestionTeacherOut],
    status_code=status.HTTP_201_CREATED,
)
def bulk_create_quiz_questions(
    course_id: str,
    body: QuizQuestionBulkCreate,
    db: Session = Depends(get_db),
    teacher: User = Depends(require_teacher),
):
    _ensure_course(db, course_id)
    created: list[QuizQuestion] = []
    for item in body.questions:
        q = QuizQuestion(
            course_id=course_id,
            topic=item.topic.strip(),
            doc_id=item.doc_id.strip(),
            source_ref=item.source_ref.strip(),
            question=item.question.strip(),
            options=[o.strip() for o in item.options],
            correct_index=item.correct_index,
            explanation=item.explanation.strip(),
            evidence=item.evidence.strip(),
            is_approved=item.is_approved,
            created_by=teacher.id,
        )
        db.add(q)
        created.append(q)
    db.commit()
    for q in created:
        db.refresh(q)
    return [QuizQuestionTeacherOut.model_validate(q) for q in created]


@router.patch("/quiz/questions/{question_id}", response_model=QuizQuestionTeacherOut)
def update_quiz_question(
    question_id: int,
    body: QuizQuestionUpdate,
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    q = db.get(QuizQuestion, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Вопрос не найден.")
    new_options = [o.strip() for o in body.options] if body.options is not None else q.options
    new_correct = body.correct_index if body.correct_index is not None else q.correct_index
    if new_correct >= len(new_options):
        raise HTTPException(status_code=422, detail="correct_index выходит за границы списка options.")
    if body.topic is not None:
        q.topic = body.topic.strip()
    if body.doc_id is not None:
        q.doc_id = body.doc_id.strip()
    if body.source_ref is not None:
        q.source_ref = body.source_ref.strip()
    if body.question is not None:
        q.question = body.question.strip()
    if body.options is not None:
        q.options = new_options
    if body.correct_index is not None:
        q.correct_index = new_correct
    if body.explanation is not None:
        q.explanation = body.explanation.strip()
    if body.evidence is not None:
        q.evidence = body.evidence.strip()
    if body.is_approved is not None:
        q.is_approved = body.is_approved
    q.updated_at = utcnow()
    db.commit()
    db.refresh(q)
    return QuizQuestionTeacherOut.model_validate(q)


@router.delete("/quiz/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quiz_question(
    question_id: int,
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    q = db.get(QuizQuestion, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Вопрос не найден.")
    db.delete(q)
    db.commit()


@router.post("/quiz/questions/{question_id}/answer", response_model=QuizAnswerResult)
def answer_quiz_question(
    question_id: int,
    body: QuizAnswerRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.get(QuizQuestion, question_id)
    if q is None or (not q.is_approved and user.role != "teacher"):
        raise HTTPException(status_code=404, detail="Вопрос не найден.")
    if not user_can_access_course(db, user, q.course_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Вы не записаны на этот курс. Обратитесь к преподавателю.",
        )
    if body.selected_index >= len(q.options):
        raise HTTPException(status_code=422, detail="selected_index выходит за границы вариантов ответа.")
    is_correct = body.selected_index == q.correct_index
    attempt = QuizAttempt(
        user_id=user.id,
        course_id=q.course_id,
        question_id=q.id,
        selected_index=body.selected_index,
        is_correct=is_correct,
    )
    db.add(attempt)
    db.commit()
    return QuizAnswerResult(
        question_id=q.id,
        selected_index=body.selected_index,
        is_correct=is_correct,
        correct_index=q.correct_index,
        explanation=q.explanation,
        evidence=q.evidence,
        source_ref=q.source_ref,
    )


@router.get("/quiz/my-attempts", response_model=MyAttemptsOut)
def my_attempts(
    course_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(QuizAttempt).where(QuizAttempt.user_id == user.id)
    if course_id is not None:
        stmt = stmt.where(QuizAttempt.course_id == course_id)
    all_rows = db.scalars(stmt.order_by(QuizAttempt.id.desc())).all()
    total = len(all_rows)
    correct = sum(1 for r in all_rows if r.is_correct)
    recent = all_rows[:limit]
    return MyAttemptsOut(
        total=total,
        correct=correct,
        accuracy=(correct / total) if total else None,
        attempts=[
            QuizAttemptOut(
                id=r.id,
                course_id=r.course_id,
                question_id=r.question_id,
                selected_index=r.selected_index,
                is_correct=r.is_correct,
                created_at=r.created_at,
            )
            for r in recent
        ],
    )
