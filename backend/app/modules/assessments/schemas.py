import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssessmentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    question_count: int = Field(ge=1, le=100)
    duration_minutes: int = Field(ge=1, le=240)
    difficulty: Literal["mixed", "easy", "medium", "hard"] = "mixed"
    topic_ids: list[uuid.UUID] = Field(default_factory=list)
    question_types: list[Literal["mcq", "coding", "output_prediction", "debugging"]] = Field(
        default_factory=list
    )
    randomize_questions: bool = True


class AssessmentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    question_count: int
    duration_minutes: int
    total_marks: int
    difficulty: str
    topic_ids: list[str]
    question_types: list[str]
    randomize_questions: bool
    created_at: datetime
    latest_attempt_id: uuid.UUID | None = None
    latest_attempt_status: str | None = None


class AttemptQuestionItem(BaseModel):
    question_id: uuid.UUID
    order_index: int
    question_type: str
    difficulty: str
    topic_name: str | None = None
    title: str
    prompt: str
    code_snippet: str | None = None
    options: list[dict] | None = None
    marks: int


class SavedAnswerItem(BaseModel):
    question_id: uuid.UUID
    answer_data: dict | None = None
    is_marked_for_review: bool = False
    updated_at: datetime


class AttemptStateResponse(BaseModel):
    id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    status: str
    started_at: datetime
    expires_at: datetime
    submitted_at: datetime | None = None
    auto_submitted: bool
    server_now: datetime
    remaining_seconds: int
    total_marks: int
    questions: list[AttemptQuestionItem]
    answers: list[SavedAnswerItem]


class AnswerSaveItem(BaseModel):
    question_id: uuid.UUID
    answer_data: dict | None = None
    is_marked_for_review: bool | None = None


class SaveAnswersRequest(BaseModel):
    answers: list[AnswerSaveItem] = Field(min_length=1, max_length=100)


class SaveAnswersResponse(BaseModel):
    attempt_id: uuid.UUID
    saved_count: int
    server_now: datetime
    remaining_seconds: int


class ResultBreakdownItem(BaseModel):
    question_id: uuid.UUID
    title: str
    question_type: str
    difficulty: str
    is_correct: bool
    marks_awarded: float
    max_marks: int
    user_answer: dict | None = None
    correct_answer: dict
    explanation: str | None = None


class ResultResponse(BaseModel):
    id: uuid.UUID
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    status: str
    auto_submitted: bool
    total_questions: int
    answered_count: int
    correct_count: int
    obtained_marks: float
    total_marks: int
    percentage: float
    xp_awarded: int
    breakdown: list[ResultBreakdownItem]
    created_at: datetime
