from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import logger
from app.modules.ai.models import AIJob
from app.modules.ai.prompts import SYSTEM_PROMPT, build_generation_user_prompt, sanitize_user_prompt
from app.modules.ai.providers import LLMProviderError, get_llm_provider
from app.modules.ai.schemas import (
    AIJobPreviewResponse,
    AIJobResponse,
    ApproveJobRequest,
    ApproveJobResponse,
    GeneratedQuestionPreview,
    GenerateQuestionsRequest,
    LLMGeneratedBatch,
    RegenerateRequest,
    TokenUsageSummary,
)
from app.modules.ai.validator import validate_generated_batch
from app.modules.assessments.models import Assessment, AssessmentQuestion
from app.modules.questions.models import Question, Topic
from app.modules.questions.schemas import QuestionCreate
from app.modules.questions.service import get_or_create_default_bank
from app.modules.users.models import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_llm_batch(raw_text: str) -> LLMGeneratedBatch:
    """Parse and strictly validate LLM JSON output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned invalid JSON: {exc.msg}") from exc

    if isinstance(parsed, list):
        parsed = {"questions": parsed}
    return LLMGeneratedBatch.model_validate(parsed)


def to_job_response(job: AIJob) -> AIJobResponse:
    items = job.generated_items or []
    valid_count = sum(1 for i in items if i.get("validation_status") == "valid")
    needs_review_count = sum(1 for i in items if i.get("validation_status") == "needs_review")
    rejected_count = sum(1 for i in items if i.get("validation_status") == "rejected")

    return AIJobResponse(
        id=job.id,
        status=job.status,
        provider=job.provider,
        model_name=job.model_name,
        prompt_config=job.prompt_config,
        token_usage=TokenUsageSummary(**job.token_usage) if job.token_usage else None,
        error_message=job.error_message,
        total_generated=len(items),
        valid_count=valid_count,
        needs_review_count=needs_review_count,
        rejected_count=rejected_count,
        approved_question_ids=job.approved_question_ids or [],
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


def create_ai_generation_job(
    db: Session, user: User, payload: GenerateQuestionsRequest
) -> AIJob:
    if payload.question_count > settings.AI_MAX_QUESTIONS_PER_JOB:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {settings.AI_MAX_QUESTIONS_PER_JOB} questions allowed per generation job.",
        )

    # Enforce daily generation limit
    since = utcnow() - timedelta(hours=24)
    recent_count = (
        db.scalar(
            select(func.count(AIJob.id)).where(
                AIJob.user_id == user.id,
                AIJob.created_at >= since,
            )
        )
        or 0
    )
    if recent_count >= settings.AI_DAILY_JOB_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily AI generation limit ({settings.AI_DAILY_JOB_LIMIT} jobs) reached.",
        )

    topic = db.scalar(select(Topic).where(Topic.id == payload.topic_id))
    if not topic:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")

    sanitized_prompt = sanitize_user_prompt(payload.prompt)
    provider_name = (payload.provider or settings.LLM_PROVIDER).strip().lower()
    if provider_name not in ("gemini", "openai"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported LLM provider: {provider_name}",
        )

    model_name = settings.OPENAI_MODEL if provider_name == "openai" else settings.GEMINI_MODEL

    job = AIJob(
        user_id=user.id,
        status="queued",
        provider=provider_name,
        model_name=model_name,
        prompt_config={
            "prompt": sanitized_prompt,
            "job_role": payload.job_role.strip(),
            "topic_id": str(topic.id),
            "topic_name": topic.name,
            "difficulty": payload.difficulty,
            "question_count": payload.question_count,
            "question_types": list(payload.question_types),
            "duration_minutes": payload.duration_minutes,
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    logger.info("Queued AI generation job %s for user %s (%s)", job.id, user.id, provider_name)
    return job


def execute_ai_generation_job(job_id: uuid.UUID, db: Session | None = None) -> None:
    """Execute an AI generation job in background, preventing duplicate processing."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        job = session.scalar(select(AIJob).where(AIJob.id == job_id))
        if not job:
            return
        if job.status in ("running", "completed", "approved"):
            logger.info("Skipping duplicate execution for AI job %s (status=%s)", job.id, job.status)
            return

        job.status = "running"
        job.error_message = None
        session.add(job)
        session.commit()

        cfg = job.prompt_config
        provider = get_llm_provider(job.provider)
        user_prompt = build_generation_user_prompt(
            sanitized_prompt=cfg.get("prompt", ""),
            job_role=cfg.get("job_role", "Software Development"),
            topic_name=cfg.get("topic_name", "General"),
            difficulty=cfg.get("difficulty", "mixed"),
            question_count=int(cfg.get("question_count", 5)),
            question_types=list(cfg.get("question_types", [])),
            duration_minutes=int(cfg.get("duration_minutes", 15)),
        )

        llm_result = provider.generate_json(SYSTEM_PROMPT, user_prompt)
        batch = parse_llm_batch(llm_result.raw_text)

        previews = validate_generated_batch(
            session,
            user_id=job.user_id,
            topic_id=uuid.UUID(cfg["topic_id"]),
            topic_name=cfg["topic_name"],
            raw_questions=batch.questions,
        )

        job.generated_items = [p.model_dump(mode="json") for p in previews]
        job.token_usage = {
            "prompt_tokens": llm_result.prompt_tokens,
            "completion_tokens": llm_result.completion_tokens,
            "total_tokens": llm_result.total_tokens,
            "estimated_cost_usd": llm_result.estimated_cost_usd,
        }
        job.model_name = llm_result.model
        job.status = "completed"
        job.completed_at = utcnow()
        session.add(job)
        session.commit()
        logger.info(
            "AI job %s completed (%d questions, %d tokens)",
            job.id,
            len(previews),
            llm_result.total_tokens,
        )
    except (LLMProviderError, ValidationError, ValueError) as exc:
        logger.error("AI job %s failed: %s", job_id, str(exc))
        job = session.scalar(select(AIJob).where(AIJob.id == job_id))
        if job:
            job.status = "failed"
            job.generated_items = []
            job.error_message = str(exc)
            job.completed_at = utcnow()
            session.add(job)
            session.commit()
    except Exception as exc:
        logger.exception("Unexpected error in AI job %s: %s", job_id, exc)
        job = session.scalar(select(AIJob).where(AIJob.id == job_id))
        if job:
            job.status = "failed"
            job.generated_items = []
            job.error_message = "Unexpected internal error during question generation."
            job.completed_at = utcnow()
            session.add(job)
            session.commit()
    finally:
        if own_session:
            session.close()


def get_owned_ai_job(db: Session, user: User, job_id: uuid.UUID) -> AIJob:
    job = db.scalar(select(AIJob).where(AIJob.id == job_id))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found.")
    if job.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this AI job.",
        )
    return job


def get_ai_job_preview(db: Session, user: User, job_id: uuid.UUID) -> AIJobPreviewResponse:
    job = get_owned_ai_job(db, user, job_id)
    items = [GeneratedQuestionPreview(**item) for item in (job.generated_items or [])]
    return AIJobPreviewResponse(job=to_job_response(job), items=items)


def prepare_job_regeneration(
    db: Session, user: User, job_id: uuid.UUID, payload: RegenerateRequest
) -> AIJob:
    job = get_owned_ai_job(db, user, job_id)
    if job.status in ("queued", "running"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="AI job is already queued or running.",
        )

    if payload.provider:
        job.provider = payload.provider
        job.model_name = (
            settings.OPENAI_MODEL if payload.provider == "openai" else settings.GEMINI_MODEL
        )

    # Reset job to queued for regeneration
    job.status = "queued"
    job.error_message = None
    job.completed_at = None
    if not payload.temp_id:
        job.generated_items = []
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def approve_ai_job(
    db: Session, user: User, job_id: uuid.UUID, payload: ApproveJobRequest
) -> ApproveJobResponse:
    job = get_owned_ai_job(db, user, job_id)
    if job.status not in ("completed", "approved"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot approve questions while job status is '{job.status}'.",
        )

    topic_id = uuid.UUID(job.prompt_config["topic_id"])
    bank = get_or_create_default_bank(db, user)

    preview_map = {item["temp_id"]: item for item in (job.generated_items or [])}
    saved_questions: list[Question] = []

    for item in payload.items:
        # Validate structure strictly using QuestionCreate
        QuestionCreate(
            topic_id=topic_id,
            question_type=item.question_type,
            difficulty=item.difficulty,
            title=item.title,
            prompt=item.prompt,
            code_snippet=item.code_snippet,
            options=item.options,
            correct_answer=item.correct_answer,
            explanation=item.explanation,
            marks=item.marks,
        )

        orig = preview_map.get(item.temp_id, {})
        q = Question(
            question_bank_id=bank.id,
            topic_id=topic_id,
            created_by_user_id=user.id,
            question_type=item.question_type,
            difficulty=item.difficulty,
            title=item.title.strip(),
            prompt=item.prompt.strip(),
            code_snippet=item.code_snippet,
            options=[opt.model_dump() for opt in item.options] if item.options else None,
            correct_answer=item.correct_answer,
            explanation=item.explanation,
            marks=item.marks,
            estimated_time_seconds=item.estimated_time_seconds,
            source_type="ai_generated",
            source_metadata={
                "ai_job_id": str(job.id),
                "provider": job.provider,
                "model": job.model_name,
                "validation_status": orig.get("validation_status", "valid"),
                "validation_issues": orig.get("validation_issues", []),
            },
        )
        db.add(q)
        saved_questions.append(q)

    db.flush()
    saved_ids = [q.id for q in saved_questions]

    assessment_id: uuid.UUID | None = None
    if payload.create_assessment:
        duration = payload.duration_minutes or int(job.prompt_config.get("duration_minutes", 15))
        title = (
            payload.assessment_title.strip()
            if payload.assessment_title and payload.assessment_title.strip()
            else f"AI Generated: {job.prompt_config.get('topic_name', 'Assessment')}"
        )
        assessment = Assessment(
            user_id=user.id,
            title=title,
            description=f"Generated from AI Job {job.id} ({job.provider})",
            question_count=len(saved_questions),
            duration_minutes=duration,
            total_marks=sum(q.marks for q in saved_questions),
            difficulty=job.prompt_config.get("difficulty", "mixed"),
            topic_ids=[str(topic_id)],
            question_types=list({q.question_type for q in saved_questions}),
            randomize_questions=True,
        )
        db.add(assessment)
        db.flush()
        for idx, q in enumerate(saved_questions):
            db.add(
                AssessmentQuestion(
                    assessment_id=assessment.id,
                    question_id=q.id,
                    order_index=idx,
                    marks=q.marks,
                )
            )
        assessment_id = assessment.id

    existing_approved = list(job.approved_question_ids or [])
    job.approved_question_ids = existing_approved + [str(qid) for qid in saved_ids]
    job.status = "approved"
    db.add(job)
    db.commit()

    return ApproveJobResponse(
        job_id=job.id,
        saved_question_ids=saved_ids,
        assessment_id=assessment_id,
    )
