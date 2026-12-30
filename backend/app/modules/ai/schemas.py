import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.questions.schemas import DifficultyLevel, QuestionOption, QuestionType

AIProviderName = Literal["gemini", "openai"]
AIJobStatus = Literal["queued", "running", "completed", "failed", "approved"]
ValidationStatus = Literal["valid", "needs_review", "rejected"]


class GenerateQuestionsRequest(BaseModel):
    prompt: str = Field(default="", max_length=2000)
    job_role: str = Field(default="Software Development", min_length=2, max_length=100)
    topic_id: uuid.UUID
    difficulty: Literal["easy", "medium", "hard", "mixed"] = "mixed"
    question_count: int = Field(default=5, ge=1, le=20)
    question_types: list[QuestionType] = Field(default_factory=lambda: ["mcq"])
    duration_minutes: int = Field(default=15, ge=1, le=240)
    provider: AIProviderName | None = None


class LLMGeneratedQuestion(BaseModel):
    title: str
    prompt: str
    question_type: QuestionType
    difficulty: DifficultyLevel
    code_snippet: str | None = None
    options: list[QuestionOption] | None = None
    correct_answer: dict
    explanation: str | None = None
    marks: int = 1
    estimated_time_seconds: int = 120


class LLMGeneratedBatch(BaseModel):
    questions: list[LLMGeneratedQuestion]


class GeneratedQuestionPreview(BaseModel):
    temp_id: str
    topic_id: uuid.UUID
    topic_name: str
    title: str
    prompt: str
    question_type: QuestionType
    difficulty: DifficultyLevel
    code_snippet: str | None = None
    options: list[QuestionOption] | None = None
    correct_answer: dict
    explanation: str | None = None
    marks: int
    estimated_time_seconds: int
    validation_status: ValidationStatus
    validation_issues: list[str] = Field(default_factory=list)
    duplicate_of_id: str | None = None


class TokenUsageSummary(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class AIJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    provider: str
    model_name: str
    prompt_config: dict
    token_usage: TokenUsageSummary | None = None
    error_message: str | None = None
    total_generated: int = 0
    valid_count: int = 0
    needs_review_count: int = 0
    rejected_count: int = 0
    approved_question_ids: list[str] = Field(default_factory=list)
    created_at: datetime
    completed_at: datetime | None = None


class AIJobPreviewResponse(BaseModel):
    job: AIJobResponse
    items: list[GeneratedQuestionPreview]


class ApproveQuestionInput(BaseModel):
    temp_id: str
    title: str = Field(min_length=3, max_length=200)
    prompt: str = Field(min_length=5, max_length=5000)
    question_type: QuestionType
    difficulty: DifficultyLevel
    code_snippet: str | None = None
    options: list[QuestionOption] | None = None
    correct_answer: dict
    explanation: str | None = None
    marks: int = Field(default=1, ge=1, le=20)
    estimated_time_seconds: int = Field(default=120, ge=15, le=3600)


class ApproveJobRequest(BaseModel):
    items: list[ApproveQuestionInput] = Field(min_length=1, max_length=20)
    create_assessment: bool = False
    assessment_title: str | None = Field(default=None, max_length=200)
    duration_minutes: int | None = Field(default=None, ge=1, le=240)


class ApproveJobResponse(BaseModel):
    job_id: uuid.UUID
    saved_question_ids: list[uuid.UUID]
    assessment_id: uuid.UUID | None = None


class RegenerateRequest(BaseModel):
    temp_id: str | None = None
    provider: AIProviderName | None = None
