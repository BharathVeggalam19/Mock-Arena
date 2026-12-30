import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

InterviewType = Literal["technical", "hr", "coding", "mixed"]
InterviewDifficulty = Literal["easy", "medium", "hard", "mixed"]
InterviewExperience = Literal["fresher", "0-1 years", "1-2 years"]
QuestionSource = Literal["ai", "question_bank", "documents", "rag"]
InterviewChannel = Literal["text"]  # Extensible to "voice_stt", "voice_tts" in future phases


class InterviewCreateRequest(BaseModel):
    role: str = Field(min_length=2, max_length=120)
    experience_level: InterviewExperience = "fresher"
    difficulty: InterviewDifficulty = "mixed"
    interview_type: InterviewType = "technical"
    duration_minutes: Literal[15, 30, 45, 60] = 30
    question_count: int = Field(default=5, ge=1, le=15)
    question_source: QuestionSource = "ai"
    topic_ids: list[uuid.UUID] = Field(default_factory=list)
    document_id: uuid.UUID | None = None
    provider: Literal["gemini", "openai"] | None = None


class InterviewQuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_question_id: uuid.UUID | None = None
    parent_question_id: uuid.UUID | None = None
    order_index: int
    question_type: str
    difficulty: str
    topic_name: str
    question_text: str
    code_snippet: str | None = None
    coding_metadata: dict | None = None
    is_follow_up: bool
    status: str
    asked_at: datetime | None = None


class InterviewMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    interview_question_id: uuid.UUID | None = None
    role: str
    content: str
    channel: str
    metadata_json: dict = Field(default_factory=dict)
    created_at: datetime


class InterviewEvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    interview_question_id: uuid.UUID
    candidate_message_id: uuid.UUID
    code_submission_id: uuid.UUID | None = None
    rubric_weights: dict
    dimension_scores: dict
    overall_score: float
    correct_points: list[str]
    missing_concepts: list[str]
    incorrect_statements: list[str]
    suggested_answer: str
    feedback: str
    difficulty_adjustment: str
    created_at: datetime


class InterviewSessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    experience_level: str
    difficulty: str
    current_difficulty: str
    interview_type: str
    duration_minutes: int
    question_count: int
    question_source: str
    status: str
    current_question_index: int
    started_at: datetime | None = None
    expires_at: datetime | None = None
    completed_at: datetime | None = None
    overall_score: float | None = None
    xp_awarded: int
    created_at: datetime


class InterviewSessionStateResponse(BaseModel):
    session: InterviewSessionSummary
    server_now: datetime
    remaining_seconds: int
    current_question: InterviewQuestionResponse | None = None
    questions: list[InterviewQuestionResponse]
    messages: list[InterviewMessageResponse]


class InterviewStatusResponse(BaseModel):
    id: uuid.UUID
    status: str
    current_question_index: int
    total_questions: int
    server_now: datetime
    remaining_seconds: int
    overall_score: float | None = None
    xp_awarded: int = 0


class InterviewMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=15000)
    channel: InterviewChannel = "text"
    idempotency_key: str | None = Field(default=None, max_length=120)
    code_submission_id: uuid.UUID | None = None


class InterviewTurnResponse(BaseModel):
    session: InterviewSessionSummary
    server_now: datetime
    remaining_seconds: int
    candidate_message: InterviewMessageResponse
    evaluation: InterviewEvaluationResponse
    interviewer_message: InterviewMessageResponse
    current_question: InterviewQuestionResponse | None = None
    is_completed: bool


class InterviewHistoryResponse(BaseModel):
    session: InterviewSessionSummary
    messages: list[InterviewMessageResponse]
    evaluations: list[InterviewEvaluationResponse]


class InterviewFeedbackResponse(BaseModel):
    session: InterviewSessionSummary
    overall_score: float
    dimension_averages: dict[str, float]
    strengths: list[str]
    weaknesses: list[str]
    recommendations: list[str]
    summary: str
    evaluations: list[InterviewEvaluationResponse]
    questions: list[InterviewQuestionResponse]


class InterviewStatsSummary(BaseModel):
    interviews_completed: int
    best_score: float | None = None
    average_score: float | None = None
    sessions: list[InterviewSessionSummary]
