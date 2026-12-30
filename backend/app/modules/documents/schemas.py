import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai.schemas import AIProviderName, ValidationStatus
from app.modules.questions.schemas import DifficultyLevel, QuestionOption, QuestionType


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    progress_percent: int
    page_count: int
    ocr_pages_count: int
    extracted_count: int = 0
    approved_count: int = 0
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class DocumentStatusResponse(BaseModel):
    id: uuid.UUID
    filename: str
    status: str
    progress_percent: int
    page_count: int
    ocr_pages_count: int
    extracted_count: int
    error_message: str | None = None
    completed_at: datetime | None = None


class ExtractedQuestionPreview(BaseModel):
    temp_id: str
    page_number: int
    source_reference: str
    title: str
    prompt: str
    question_type: QuestionType
    difficulty: DifficultyLevel
    topic_name: str
    code_snippet: str | None = None
    options: list[QuestionOption] | None = None
    correct_answer: dict
    answer_uncertain: bool = False
    explanation: str | None = None
    marks: int = 1
    validation_status: ValidationStatus
    validation_issues: list[str] = Field(default_factory=list)
    duplicate_of_id: str | None = None


class DocumentQuestionsResponse(BaseModel):
    document: DocumentSummaryResponse
    questions: list[ExtractedQuestionPreview]


class ApproveExtractedQuestionInput(BaseModel):
    temp_id: str
    topic_id: uuid.UUID
    page_number: int = 1
    source_reference: str
    title: str = Field(min_length=3, max_length=200)
    prompt: str = Field(min_length=5, max_length=5000)
    question_type: QuestionType
    difficulty: DifficultyLevel
    code_snippet: str | None = None
    options: list[QuestionOption] | None = None
    correct_answer: dict
    explanation: str | None = None
    marks: int = Field(default=1, ge=1, le=20)


class ApproveDocumentQuestionsRequest(BaseModel):
    items: list[ApproveExtractedQuestionInput] = Field(min_length=1, max_length=50)


class ApproveDocumentQuestionsResponse(BaseModel):
    document_id: uuid.UUID
    saved_question_ids: list[uuid.UUID]


class GenerateSimilarRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    topic_id: uuid.UUID
    difficulty: Literal["easy", "medium", "hard", "mixed"] = "mixed"
    question_count: int = Field(default=5, ge=1, le=20)
    question_types: list[QuestionType] = Field(default_factory=lambda: ["mcq"])
    provider: AIProviderName | None = None
