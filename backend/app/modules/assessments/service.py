import random
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.logging import logger
from app.modules.assessments.models import (
    Assessment,
    AssessmentQuestion,
    Attempt,
    Result,
    UserAnswer,
)
from app.modules.assessments.schemas import (
    AssessmentCreate,
    AssessmentSummaryResponse,
    AttemptQuestionItem,
    AttemptStateResponse,
    ResultBreakdownItem,
    ResultResponse,
    SaveAnswersRequest,
    SaveAnswersResponse,
    SavedAnswerItem,
)
from app.modules.questions.models import Question
from app.modules.users.models import Achievement, User, UserAchievement, UserReward
from app.modules.users.service import compute_level_details, ensure_default_achievements


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. from SQLite) to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def evaluate_question_answer(question: Question, answer_data: dict | None) -> bool:
    """Deterministically evaluate objective/expected-output answers."""
    if not answer_data:
        return False

    qtype = question.question_type
    expected = question.correct_answer or {}

    if qtype == "mcq":
        selected = str(answer_data.get("selected_option", "")).strip()
        target = str(expected.get("option_id", "")).strip()
        return bool(selected) and selected == target

    if qtype == "output_prediction":
        user_out = str(answer_data.get("text", "")).strip()
        target_out = str(expected.get("expected_output", "")).strip()
        return bool(user_out) and user_out == target_out

    # debugging & coding: deterministic normalized comparison against expected_answer
    user_ans = normalize_text(str(answer_data.get("text", "")))
    target_ans = normalize_text(str(expected.get("expected_answer", "")))
    return bool(user_ans) and user_ans == target_ans


def create_assessment(db: Session, user: User, payload: AssessmentCreate) -> AssessmentSummaryResponse:
    stmt = select(Question).where(Question.created_by_user_id == user.id)

    if payload.difficulty != "mixed":
        stmt = stmt.where(Question.difficulty == payload.difficulty)
    if payload.topic_ids:
        stmt = stmt.where(Question.topic_id.in_(payload.topic_ids))
    if payload.question_types:
        stmt = stmt.where(Question.question_type.in_(payload.question_types))

    candidates = list(db.scalars(stmt.order_by(Question.created_at.asc())).all())
    if len(candidates) < payload.question_count:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Requested {payload.question_count} questions, but only {len(candidates)} "
                "matching questions exist in your Question Bank."
            ),
        )

    selected = (
        random.sample(candidates, payload.question_count)
        if payload.randomize_questions
        else candidates[: payload.question_count]
    )
    total_marks = sum(q.marks for q in selected)

    assessment = Assessment(
        user_id=user.id,
        title=payload.title.strip(),
        description=payload.description,
        question_count=len(selected),
        duration_minutes=payload.duration_minutes,
        total_marks=total_marks,
        difficulty=payload.difficulty,
        topic_ids=[str(tid) for tid in payload.topic_ids],
        question_types=list(payload.question_types),
        randomize_questions=payload.randomize_questions,
    )
    db.add(assessment)
    db.flush()

    for idx, q in enumerate(selected):
        db.add(
            AssessmentQuestion(
                assessment_id=assessment.id,
                question_id=q.id,
                order_index=idx,
                marks=q.marks,
            )
        )

    db.commit()
    db.refresh(assessment)
    return AssessmentSummaryResponse.model_validate(assessment)


def list_assessments(db: Session, user: User) -> list[AssessmentSummaryResponse]:
    assessments = db.scalars(
        select(Assessment)
        .where(Assessment.user_id == user.id)
        .order_by(Assessment.created_at.desc())
    ).all()

    if not assessments:
        return []

    assessment_ids = [a.id for a in assessments]
    ranked = (
        select(
            Attempt.id.label("attempt_id"),
            Attempt.assessment_id.label("assessment_id"),
            Attempt.status.label("attempt_status"),
            func.row_number()
            .over(partition_by=Attempt.assessment_id, order_by=Attempt.started_at.desc())
            .label("rn"),
        )
        .where(Attempt.assessment_id.in_(assessment_ids), Attempt.user_id == user.id)
        .subquery()
    )
    latest_rows = db.execute(
        select(ranked.c.assessment_id, ranked.c.attempt_id, ranked.c.attempt_status).where(
            ranked.c.rn == 1
        )
    ).all()
    latest_by_assessment = {row[0]: (row[1], row[2]) for row in latest_rows}

    summaries: list[AssessmentSummaryResponse] = []
    for a in assessments:
        item = AssessmentSummaryResponse.model_validate(a)
        latest = latest_by_assessment.get(a.id)
        if latest:
            item.latest_attempt_id, item.latest_attempt_status = latest
        summaries.append(item)
    return summaries


def get_owned_assessment(db: Session, user: User, assessment_id: uuid.UUID) -> Assessment:
    assessment = db.scalar(select(Assessment).where(Assessment.id == assessment_id))
    if not assessment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    if assessment.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this assessment.",
        )
    return assessment


def get_owned_attempt(db: Session, user: User, attempt_id: uuid.UUID) -> Attempt:
    attempt = db.scalar(
        select(Attempt)
        .options(
            joinedload(Attempt.assessment)
            .joinedload(Assessment.assessment_questions)
            .joinedload(AssessmentQuestion.question)
            .joinedload(Question.topic),
            joinedload(Attempt.answers),
            joinedload(Attempt.result),
        )
        .where(Attempt.id == attempt_id)
    )
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")
    if attempt.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this attempt.",
        )
    return attempt


def finalize_attempt(db: Session, attempt: Attempt, auto_submitted: bool = False) -> Result:
    """Deterministically score an attempt and persist Result + XP idempotently."""
    if attempt.result is not None:
        return attempt.result

    now = utcnow()
    expires_at = ensure_utc(attempt.expires_at)

    attempt.status = "expired" if auto_submitted else "submitted"
    attempt.auto_submitted = auto_submitted
    attempt.submitted_at = expires_at if auto_submitted else now

    answer_map = {ans.question_id: ans for ans in attempt.answers}

    total_questions = len(attempt.assessment.assessment_questions)
    answered_count = 0
    correct_count = 0
    obtained_marks = 0.0
    total_marks = 0
    breakdown: list[dict] = []

    for aq in attempt.assessment.assessment_questions:
        q = aq.question
        ans_row = answer_map.get(q.id)
        ans_data = ans_row.answer_data if ans_row else None

        has_answer = bool(
            ans_data
            and (
                str(ans_data.get("selected_option", "")).strip()
                or str(ans_data.get("text", "")).strip()
            )
        )
        if has_answer:
            answered_count += 1

        if q.question_type == "coding" and ans_data and "submission_id" in ans_data:
            raw_awarded = round(float(ans_data.get("marks_awarded", 0)), 2)
            awarded = max(0.0, min(float(aq.marks), raw_awarded))
            is_correct = awarded >= float(aq.marks) and aq.marks > 0
        else:
            is_correct = evaluate_question_answer(q, ans_data)
            awarded = float(aq.marks) if is_correct else 0.0

        if is_correct:
            correct_count += 1
        obtained_marks = round(obtained_marks + awarded, 2)
        total_marks += aq.marks

        breakdown.append(
            {
                "question_id": str(q.id),
                "title": q.title,
                "question_type": q.question_type,
                "difficulty": q.difficulty,
                "is_correct": is_correct,
                "marks_awarded": awarded,
                "max_marks": aq.marks,
                "user_answer": ans_data,
                "correct_answer": q.correct_answer,
                "explanation": q.explanation,
            }
        )

    percentage = round((obtained_marks / total_marks) * 100, 2) if total_marks > 0 else 0.0
    xp_awarded = 50

    # Award XP and first_assessment achievement
    reward = db.scalar(select(UserReward).where(UserReward.user_id == attempt.user_id))
    if reward:
        reward.xp += xp_awarded
        ensure_default_achievements(db)
        first_ach = db.scalar(select(Achievement).where(Achievement.code == "first_assessment"))
        if first_ach:
            already_unlocked = db.scalar(
                select(UserAchievement).where(
                    UserAchievement.user_id == attempt.user_id,
                    UserAchievement.achievement_id == first_ach.id,
                )
            )
            if not already_unlocked:
                db.add(UserAchievement(user_id=attempt.user_id, achievement_id=first_ach.id))
                reward.xp += first_ach.xp_bonus
                xp_awarded += first_ach.xp_bonus

        new_level, _, _, _ = compute_level_details(reward.xp)
        reward.level = new_level
        db.add(reward)

    result = Result(
        attempt_id=attempt.id,
        user_id=attempt.user_id,
        total_questions=total_questions,
        answered_count=answered_count,
        correct_count=correct_count,
        obtained_marks=obtained_marks,
        total_marks=total_marks,
        percentage=percentage,
        xp_awarded=xp_awarded,
        breakdown=breakdown,
    )
    db.add(attempt)
    db.add(result)
    db.commit()
    db.refresh(result)
    logger.info(
        "Attempt %s finalized (auto=%s, score=%s/%s)",
        attempt.id,
        auto_submitted,
        obtained_marks,
        total_marks,
    )
    return result


def sync_expiry_if_needed(db: Session, attempt: Attempt) -> bool:
    """Auto-submit if server time has passed expires_at. Returns True if auto-submitted."""
    if attempt.status == "in_progress" and utcnow() >= ensure_utc(attempt.expires_at):
        finalize_attempt(db, attempt, auto_submitted=True)
        return True
    return False


def start_assessment(db: Session, user: User, assessment_id: uuid.UUID) -> AttemptStateResponse:
    assessment = get_owned_assessment(db, user, assessment_id)

    # Check for an existing in-progress attempt (supports reconnect/resume)
    existing = db.scalar(
        select(Attempt)
        .where(
            Attempt.assessment_id == assessment.id,
            Attempt.user_id == user.id,
            Attempt.status == "in_progress",
        )
        .order_by(Attempt.started_at.desc())
    )
    if existing:
        full_existing = get_owned_attempt(db, user, existing.id)
        if not sync_expiry_if_needed(db, full_existing):
            return build_attempt_state(full_existing)

    now = utcnow()
    expires_at = now + timedelta(minutes=assessment.duration_minutes)
    attempt = Attempt(
        assessment_id=assessment.id,
        user_id=user.id,
        status="in_progress",
        started_at=now,
        expires_at=expires_at,
        auto_submitted=False,
    )
    db.add(attempt)
    db.commit()
    loaded = get_owned_attempt(db, user, attempt.id)
    return build_attempt_state(loaded)


def build_attempt_state(attempt: Attempt) -> AttemptStateResponse:
    now = utcnow()
    expires_at = ensure_utc(attempt.expires_at)
    remaining = max(0, int((expires_at - now).total_seconds())) if attempt.status == "in_progress" else 0

    questions = [
        AttemptQuestionItem(
            question_id=aq.question.id,
            order_index=aq.order_index,
            question_type=aq.question.question_type,
            difficulty=aq.question.difficulty,
            topic_name=aq.question.topic.name if aq.question.topic else None,
            title=aq.question.title,
            prompt=aq.question.prompt,
            code_snippet=aq.question.code_snippet,
            options=aq.question.options,
            marks=aq.marks,
        )
        for aq in attempt.assessment.assessment_questions
    ]

    answers = [
        SavedAnswerItem(
            question_id=ans.question_id,
            answer_data=ans.answer_data,
            is_marked_for_review=ans.is_marked_for_review,
            updated_at=ans.updated_at,
        )
        for ans in attempt.answers
    ]

    return AttemptStateResponse(
        id=attempt.id,
        assessment_id=attempt.assessment_id,
        assessment_title=attempt.assessment.title,
        status=attempt.status,
        started_at=attempt.started_at,
        expires_at=attempt.expires_at,
        submitted_at=attempt.submitted_at,
        auto_submitted=attempt.auto_submitted,
        server_now=now,
        remaining_seconds=remaining,
        total_marks=attempt.assessment.total_marks,
        questions=questions,
        answers=answers,
    )


def get_attempt_state(db: Session, user: User, attempt_id: uuid.UUID) -> AttemptStateResponse:
    attempt = get_owned_attempt(db, user, attempt_id)
    sync_expiry_if_needed(db, attempt)
    return build_attempt_state(attempt)


def save_attempt_answers(
    db: Session, user: User, attempt_id: uuid.UUID, payload: SaveAnswersRequest
) -> SaveAnswersResponse:
    attempt = get_owned_attempt(db, user, attempt_id)

    if sync_expiry_if_needed(db, attempt):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attempt time expired and was automatically submitted; answers cannot be modified.",
        )

    if attempt.status != "in_progress":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attempt is already submitted; answers cannot be modified.",
        )

    valid_qids = {aq.question_id for aq in attempt.assessment.assessment_questions}
    existing_map = {ans.question_id: ans for ans in attempt.answers}

    saved_count = 0
    for item in payload.answers:
        if item.question_id not in valid_qids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Question {item.question_id} does not belong to this assessment.",
            )

        ans_row = existing_map.get(item.question_id)
        if not ans_row:
            ans_row = UserAnswer(
                attempt_id=attempt.id,
                question_id=item.question_id,
                answer_data=item.answer_data,
                is_marked_for_review=bool(item.is_marked_for_review)
                if item.is_marked_for_review is not None
                else False,
            )
            db.add(ans_row)
            existing_map[item.question_id] = ans_row
        else:
            if item.answer_data is not None:
                ans_row.answer_data = item.answer_data
            if item.is_marked_for_review is not None:
                ans_row.is_marked_for_review = item.is_marked_for_review
            ans_row.updated_at = utcnow()
            db.add(ans_row)
        saved_count += 1

    db.commit()
    now = utcnow()
    remaining = max(0, int((ensure_utc(attempt.expires_at) - now).total_seconds()))
    return SaveAnswersResponse(
        attempt_id=attempt.id,
        saved_count=saved_count,
        server_now=now,
        remaining_seconds=remaining,
    )


def submit_attempt(db: Session, user: User, attempt_id: uuid.UUID) -> ResultResponse:
    attempt = get_owned_attempt(db, user, attempt_id)
    if not sync_expiry_if_needed(db, attempt) and attempt.status == "in_progress":
        finalize_attempt(db, attempt, auto_submitted=False)
    return build_result_response(attempt)


def get_attempt_result(db: Session, user: User, attempt_id: uuid.UUID) -> ResultResponse:
    attempt = get_owned_attempt(db, user, attempt_id)
    sync_expiry_if_needed(db, attempt)
    if attempt.status == "in_progress" or attempt.result is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Attempt has not been submitted yet.",
        )
    return build_result_response(attempt)


def build_result_response(attempt: Attempt) -> ResultResponse:
    res = attempt.result
    assert res is not None
    return ResultResponse(
        id=res.id,
        attempt_id=attempt.id,
        assessment_id=attempt.assessment_id,
        assessment_title=attempt.assessment.title,
        status=attempt.status,
        auto_submitted=attempt.auto_submitted,
        total_questions=res.total_questions,
        answered_count=res.answered_count,
        correct_count=res.correct_count,
        obtained_marks=res.obtained_marks,
        total_marks=res.total_marks,
        percentage=res.percentage,
        xp_awarded=res.xp_awarded,
        breakdown=[ResultBreakdownItem(**item) for item in res.breakdown],
        created_at=res.created_at,
    )
