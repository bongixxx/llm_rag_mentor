"""Pydantic v2 схемы запросов и ответов API сервера."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Role = Literal["student", "teacher"]


# ------------------------------------------------------------------ auth

class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=160)
    role: Role = "student"
    academic_group: str = Field(default="", max_length=32)
    invite_code: str | None = None
    teacher_code: str | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AdminCreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=160)
    role: Role = "student"
    academic_group: str = Field(default="", max_length=32)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: Role
    academic_group: str = ""
    is_active: bool
    created_at: datetime


class GroupStatOut(BaseModel):
    group: str
    students_count: int


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --------------------------------------------------------------- courses

class CourseCreateRequest(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class CourseUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class CourseFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: str
    doc_id: str
    filename: str
    rel_path: str
    file_ext: str
    size_bytes: int
    sha256: str
    created_at: datetime
    download_url: str = ""


class CourseOut(BaseModel):
    id: str
    title: str
    description: str
    index_hash: str | None
    embed_model: str | None
    chunks_count: int
    files_count: int
    approved_quiz_count: int
    has_index_bundle: bool
    index_stale: bool = False
    created_at: datetime
    updated_at: datetime


class CourseGroupOut(BaseModel):
    group: str
    students_count: int


class CourseMemberOut(UserOut):
    direct: bool = False
    via_groups: list[str] = Field(default_factory=list)


class CourseMembersOut(BaseModel):
    groups: list[CourseGroupOut]
    students: list[CourseMemberOut]


class CourseMembersAddRequest(BaseModel):
    usernames: list[str] = Field(default_factory=list, max_length=500)
    user_ids: list[int] = Field(default_factory=list, max_length=500)


class CourseMembersAddResult(BaseModel):
    added: int
    not_found: list[str]
    members: CourseMembersOut


class CourseGroupAddRequest(BaseModel):
    group: str = Field(min_length=1, max_length=32)


class SyncManifestOut(BaseModel):
    course: CourseOut
    files: list[CourseFileOut]
    has_index_bundle: bool
    index_hash: str | None
    embed_model: str | None
    chunks_count: int
    approved_quiz_count: int


# ------------------------------------------------------------------ quiz

class QuizQuestionCreate(BaseModel):
    topic: str = Field(default="", max_length=200)
    doc_id: str = Field(default="", max_length=64)
    source_ref: str = Field(default="", max_length=200)
    question: str = Field(min_length=3, max_length=4000)
    options: list[str] = Field(min_length=2, max_length=10)
    correct_index: int = Field(ge=0)
    explanation: str = Field(default="", max_length=4000)
    evidence: str = Field(default="", max_length=4000)
    is_approved: bool = True

    @model_validator(mode="after")
    def _check_correct_index(self) -> "QuizQuestionCreate":
        if self.correct_index >= len(self.options):
            raise ValueError("correct_index выходит за границы списка options")
        return self


class QuizQuestionBulkCreate(BaseModel):
    questions: list[QuizQuestionCreate] = Field(min_length=1, max_length=200)


class QuizQuestionUpdate(BaseModel):
    topic: str | None = Field(default=None, max_length=200)
    doc_id: str | None = Field(default=None, max_length=64)
    source_ref: str | None = Field(default=None, max_length=200)
    question: str | None = Field(default=None, min_length=3, max_length=4000)
    options: list[str] | None = Field(default=None, min_length=2, max_length=10)
    correct_index: int | None = Field(default=None, ge=0)
    explanation: str | None = Field(default=None, max_length=4000)
    evidence: str | None = Field(default=None, max_length=4000)
    is_approved: bool | None = None


class QuizQuestionStudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: str
    topic: str
    doc_id: str
    source_ref: str
    question: str
    options: list[str]


class QuizQuestionTeacherOut(QuizQuestionStudentOut):
    correct_index: int
    explanation: str
    evidence: str
    is_approved: bool
    created_at: datetime
    updated_at: datetime


class QuizTopicOut(BaseModel):
    topic: str
    doc_id: str
    source_ref: str
    questions_count: int


class QuizAnswerRequest(BaseModel):
    selected_index: int = Field(ge=0)


class QuizAnswerResult(BaseModel):
    question_id: int
    selected_index: int
    is_correct: bool
    correct_index: int
    explanation: str
    evidence: str
    source_ref: str


class QuizAttemptOut(BaseModel):
    id: int
    course_id: str
    question_id: int
    selected_index: int
    is_correct: bool
    created_at: datetime


class MyAttemptsOut(BaseModel):
    total: int
    correct: int
    accuracy: float | None
    attempts: list[QuizAttemptOut]


# -------------------------------------------------------------- feedback

class FeedbackCreateRequest(BaseModel):
    course_ids: list[str] = Field(default_factory=list)
    question: str = Field(min_length=1, max_length=8000)
    answer: str = Field(default="", max_length=16000)
    status: str = Field(default="", max_length=32)
    sources: list[str] = Field(default_factory=list)
    rating: int
    reason: str | None = Field(default=None, max_length=2000)
    model: str = Field(default="", max_length=128)

    @model_validator(mode="after")
    def _check_rating(self) -> "FeedbackCreateRequest":
        if self.rating not in (1, -1):
            raise ValueError("rating должен быть 1 или -1")
        return self


class FeedbackOut(BaseModel):
    id: int
    user_id: int | None
    username: str | None
    full_name: str | None
    course_ids: list[str]
    question: str
    answer: str
    status: str
    sources: list[str]
    rating: int
    reason: str | None
    model: str
    created_at: datetime


class FeedbackStatsOut(BaseModel):
    total: int
    positive: int
    negative: int
    accuracy: float | None
    kpi_met: bool
    by_reason: dict[str, int]
    by_course: dict[str, dict[str, int | float | None]]
