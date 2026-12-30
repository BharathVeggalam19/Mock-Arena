import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CodingExample(BaseModel):
    input: str
    output: str
    explanation: str | None = None


class CodingQuestionPublicResponse(BaseModel):
    id: uuid.UUID
    title: str
    prompt: str
    difficulty: str
    topic_name: str | None = None
    marks: int
    problem_description: str
    input_format: str | None = None
    output_format: str | None = None
    constraints: str | None = None
    examples: list[CodingExample] = Field(default_factory=list)
    starter_code: str
    function_signature: str | None = None
    visible_test_cases: list[dict] = Field(default_factory=list)
    hidden_test_cases_count: int = 0
    time_limit_seconds: int = 3
    memory_limit_mb: int = 128


class CodeRunRequest(BaseModel):
    question_id: uuid.UUID
    attempt_id: uuid.UUID | None = None
    language: Literal["python"] = "python"
    source_code: str = Field(min_length=1, max_length=50000)
    custom_input: str | None = Field(default=None, max_length=10000)


class CodeSubmitRequest(BaseModel):
    question_id: uuid.UUID
    attempt_id: uuid.UUID | None = None
    language: Literal["python"] = "python"
    source_code: str = Field(min_length=1, max_length=50000)


class TestCaseResultItem(BaseModel):
    case_id: str
    is_hidden: bool
    passed: bool
    status: str
    execution_time_ms: int
    stdout: str | None = None
    stderr: str | None = None
    expected_output: str | None = None


class CodeSubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_id: uuid.UUID
    attempt_id: uuid.UUID | None = None
    mode: str
    language: str
    source_code: str
    custom_input: str | None = None
    status: str
    passed_test_cases: int
    total_test_cases: int
    marks_awarded: float
    max_marks: int
    execution_time_ms: int | None = None
    memory_used_kb: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    test_results: list[TestCaseResultItem] = Field(default_factory=list)
    is_final_submission: bool
    created_at: datetime
    completed_at: datetime | None = None
