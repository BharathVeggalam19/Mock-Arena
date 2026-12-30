import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

QuestionType = Literal["mcq", "coding", "output_prediction", "debugging"]
DifficultyLevel = Literal["easy", "medium", "hard"]


class TopicCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class TopicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    created_at: datetime


class QuestionOption(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1, max_length=1000)


class QuestionCreate(BaseModel):
    topic_id: uuid.UUID
    question_type: QuestionType
    difficulty: DifficultyLevel
    title: str = Field(min_length=3, max_length=200)
    prompt: str = Field(min_length=5, max_length=5000)
    code_snippet: str | None = Field(default=None, max_length=10000)
    options: list[QuestionOption] | None = None
    correct_answer: dict
    explanation: str | None = Field(default=None, max_length=5000)
    marks: int = Field(default=1, ge=1, le=20)
    coding_metadata: dict | None = None

    @model_validator(mode="after")
    def validate_question_structure(self) -> "QuestionCreate":
        if self.question_type == "mcq":
            if not self.options or len(self.options) < 2:
                raise ValueError("MCQ questions must provide at least 2 options.")
            option_ids = {opt.id for opt in self.options}
            if self.correct_answer.get("option_id") not in option_ids:
                raise ValueError("MCQ correct_answer.option_id must match one of the option IDs.")
        elif self.question_type == "output_prediction":
            if not str(self.correct_answer.get("expected_output", "")).strip():
                raise ValueError("Output prediction questions must specify correct_answer.expected_output.")
        else:
            if not str(self.correct_answer.get("expected_answer", "")).strip():
                raise ValueError(
                    f"{self.question_type} questions must specify correct_answer.expected_answer."
                )
        return self


class QuestionUpdate(BaseModel):
    topic_id: uuid.UUID | None = None
    question_type: QuestionType | None = None
    difficulty: DifficultyLevel | None = None
    title: str | None = Field(default=None, min_length=3, max_length=200)
    prompt: str | None = Field(default=None, min_length=5, max_length=5000)
    code_snippet: str | None = Field(default=None, max_length=10000)
    options: list[QuestionOption] | None = None
    correct_answer: dict | None = None
    explanation: str | None = Field(default=None, max_length=5000)
    marks: int | None = Field(default=None, ge=1, le=20)
    coding_metadata: dict | None = None


class QuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_bank_id: uuid.UUID
    topic_id: uuid.UUID
    topic_name: str | None = None
    created_by_user_id: uuid.UUID
    question_type: str
    difficulty: str
    title: str
    prompt: str
    code_snippet: str | None = None
    options: list[dict] | None = None
    correct_answer: dict
    explanation: str | None = None
    marks: int
    estimated_time_seconds: int | None = None
    coding_metadata: dict | None = None
    source_type: str
    source_metadata: dict | None = None
    created_at: datetime
    updated_at: datetime
