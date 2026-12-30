"""Проверка доступа пользователей к курсам (личные записи и академические группы)."""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Course, CourseGroup, CourseMember, User


def user_can_access_course(db: Session, user: User, course_id: str) -> bool:
    if user.role == "teacher":
        return True
    direct = db.scalar(
        select(CourseMember.id).where(
            CourseMember.course_id == course_id,
            CourseMember.user_id == user.id,
        )
    )
    if direct is not None:
        return True
    group_name = (user.academic_group or "").strip()
    if group_name:
        via_group = db.scalar(
            select(CourseGroup.id).where(
                CourseGroup.course_id == course_id,
                CourseGroup.group_name == group_name,
            )
        )
        if via_group is not None:
            return True
    return False


def accessible_course_ids(db: Session, user: User) -> set[str] | None:
    if user.role == "teacher":
        return None
    ids = set(
        db.scalars(
            select(CourseMember.course_id).where(CourseMember.user_id == user.id)
        ).all()
    )
    group_name = (user.academic_group or "").strip()
    if group_name:
        ids.update(
            db.scalars(
                select(CourseGroup.course_id).where(CourseGroup.group_name == group_name)
            ).all()
        )
    return ids


def get_course_for_user(db: Session, user: User, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Курс не найден.")
    if not user_can_access_course(db, user, course_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Вы не записаны на этот курс. Обратитесь к преподавателю.",
        )
    return course
