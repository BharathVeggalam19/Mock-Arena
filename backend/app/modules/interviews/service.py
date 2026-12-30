from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.logging import logger
from app.modules.ai.providers import LLMProviderError, get_llm_provider
from app.modules.code.models import CodeSubmission
from app.modules.documents.rag import retrieve_relevant_chunks
from app.modules.interviews.models import (
    InterviewEvaluation,
    InterviewMessage,
    InterviewQuestion,
    InterviewSession,
)
from app.modules.interviews.prompts import (
    EVALUATION_SYSTEM_PROMPT,
    FINAL_FEEDBACK_SYSTEM_PROMPT,
    FOLLOW_UP_SYSTEM_PROMPT,
    INTERVIEW_QUESTION_SYSTEM_PROMPT,
    get_rubric_for_type,
    sanitize_candidate_input,
)
from app.modules.interviews.schemas import (
    InterviewCreateRequest,
    InterviewEvaluationResponse,
    InterviewFeedbackResponse,
    InterviewHistoryResponse,
    InterviewMessageRequest,
    InterviewMessageResponse,
    InterviewQuestionResponse,
    InterviewSessionStateResponse,
    InterviewSessionSummary,
    InterviewStatsSummary,
    InterviewStatusResponse,
    InterviewTurnResponse,
)
from app.modules.questions.models import Question, Topic
from app.modules.users.models import Achievement, User, UserAchievement, UserReward
from app.modules.users.service import compute_level_details, ensure_default_achievements


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_json_obj(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object from LLM.")
    return data


def _compute_remaining_seconds(session: InterviewSession) -> int:
    if session.status in ("completed", "expired", "abandoned"):
        return 0
    if session.status == "configured" or session.expires_at is None:
        return session.duration_minutes * 60
    if session.status == "paused" and session.paused_at is not None:
        return max(0, int((ensure_utc(session.expires_at) - ensure_utc(session.paused_at)).total_seconds()))
    return max(0, int((ensure_utc(session.expires_at) - utcnow()).total_seconds()))


def _sync_expiry_if_needed(db: Session, session: InterviewSession) -> bool:
    if (
        session.status == "in_progress"
        and session.expires_at is not None
        and utcnow() >= ensure_utc(session.expires_at)
    ):
        finalize_interview_session(db, session, expired=True)
        return True
    return False


def get_owned_session(db: Session, user: User, session_id: uuid.UUID) -> InterviewSession:
    session = db.scalar(
        select(InterviewSession)
        .options(
            joinedload(InterviewSession.questions),
            joinedload(InterviewSession.messages),
            joinedload(InterviewSession.evaluations),
        )
        .where(InterviewSession.id == session_id)
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    if session.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this interview session.",
        )
    return session


def _strip_hidden_coding_meta(q: InterviewQuestion) -> InterviewQuestionResponse:
    meta = dict(q.coding_metadata) if q.coding_metadata else None
    if meta and "hidden_test_cases" in meta:
        hidden_len = len(meta.pop("hidden_test_cases") or [])
        meta["hidden_test_cases_count"] = hidden_len
    return InterviewQuestionResponse(
        id=q.id,
        source_question_id=q.source_question_id,
        parent_question_id=q.parent_question_id,
        order_index=q.order_index,
        question_type=q.question_type,
        difficulty=q.difficulty,
        topic_name=q.topic_name,
        question_text=q.question_text,
        code_snippet=q.code_snippet,
        coding_metadata=meta,
        is_follow_up=q.is_follow_up,
        status=q.status,
        asked_at=q.asked_at,
    )


def _current_question(session: InterviewSession) -> InterviewQuestion | None:
    pending_or_asked = [q for q in session.questions if q.status in ("asked", "pending")]
    for q in pending_or_asked:
        if q.status == "asked":
            return q
    return pending_or_asked[0] if pending_or_asked else None


def build_session_state(session: InterviewSession) -> InterviewSessionStateResponse:
    cur_q = _current_question(session)
    return InterviewSessionStateResponse(
        session=InterviewSessionSummary.model_validate(session),
        server_now=utcnow(),
        remaining_seconds=_compute_remaining_seconds(session),
        current_question=_strip_hidden_coding_meta(cur_q) if cur_q else None,
        questions=[_strip_hidden_coding_meta(q) for q in session.questions],
        messages=[InterviewMessageResponse.model_validate(m) for m in session.messages],
    )


def create_interview_session(
    db: Session, user: User, payload: InterviewCreateRequest
) -> InterviewSessionSummary:
    provider_name = (payload.provider or settings.LLM_PROVIDER).strip().lower()
    initial_diff = "medium" if payload.difficulty == "mixed" else payload.difficulty

    session = InterviewSession(
        user_id=user.id,
        role=payload.role.strip(),
        experience_level=payload.experience_level,
        difficulty=payload.difficulty,
        current_difficulty=initial_diff,
        interview_type=payload.interview_type,
        duration_minutes=payload.duration_minutes,
        question_count=payload.question_count,
        question_source=payload.question_source,
        topic_ids=[str(tid) for tid in payload.topic_ids],
        document_id=payload.document_id,
        provider=provider_name,
        status="configured",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    logger.info("Created interview session %s for user %s (%s)", session.id, user.id, session.role)
    return InterviewSessionSummary.model_validate(session)


def list_interview_sessions(db: Session, user: User) -> InterviewStatsSummary:
    sessions = list(
        db.scalars(
            select(InterviewSession)
            .where(InterviewSession.user_id == user.id)
            .order_by(InterviewSession.created_at.desc())
        ).all()
    )
    completed = [s for s in sessions if s.status == "completed" and s.overall_score is not None]
    scores = [float(s.overall_score) for s in completed if s.overall_score is not None]
    return InterviewStatsSummary(
        interviews_completed=len(completed),
        best_score=max(scores) if scores else None,
        average_score=round(sum(scores) / len(scores), 2) if scores else None,
        sessions=[InterviewSessionSummary.model_validate(s) for s in sessions],
    )


def _prepare_interview_questions(db: Session, user: User, session: InterviewSession) -> list[InterviewQuestion]:
    prepared: list[InterviewQuestion] = []
    topic_names: list[str] = []
    if session.topic_ids:
        t_uuids = [uuid.UUID(tid) for tid in session.topic_ids]
        topic_rows = db.scalars(select(Topic).where(Topic.id.in_(t_uuids))).all()
        topic_names = [t.name for t in topic_rows]

    # 1. Reuse existing Question Bank if selected
    if session.question_source == "question_bank":
        stmt = select(Question).options(joinedload(Question.topic)).where(Question.created_by_user_id == user.id)
        if session.topic_ids:
            stmt = stmt.where(Question.topic_id.in_([uuid.UUID(t) for t in session.topic_ids]))
        if session.interview_type == "coding":
            stmt = stmt.where(Question.question_type == "coding")
        bank_qs = list(db.scalars(stmt.limit(session.question_count)).all())
        for idx, bq in enumerate(bank_qs):
            qtype = "coding" if bq.question_type == "coding" else (
                "hr" if session.interview_type == "hr" else "technical"
            )
            prepared.append(
                InterviewQuestion(
                    session_id=session.id,
                    source_question_id=bq.id,
                    order_index=idx,
                    question_type=qtype,
                    difficulty=bq.difficulty,
                    topic_name=bq.topic.name if bq.topic else "General",
                    question_text=bq.prompt,
                    code_snippet=bq.code_snippet,
                    coding_metadata=bq.coding_metadata,
                    status="pending",
                )
            )
        if prepared:
            return prepared

    # 2. RAG / Documents context if selected
    rag_context = ""
    if session.question_source in ("documents", "rag"):
        chunks = retrieve_relevant_chunks(
            db,
            user_id=user.id,
            query=f"{session.role} {' '.join(topic_names)} interview questions",
            document_id=session.document_id,
            top_k=5,
            min_similarity=0.05,
        )
        if chunks:
            rag_context = "\n\n".join(
                f"[{c.filename} p.{c.page_number}] {c.content}" for c in chunks
            )

    # 3. Generate structured questions via LLMProvider
    provider = get_llm_provider(session.provider)
    user_prompt = (
        f"Role: {session.role}\n"
        f"Experience Level: {session.experience_level}\n"
        f"Interview Type: {session.interview_type}\n"
        f"Difficulty: {session.difficulty}\n"
        f"Number of Questions: {session.question_count}\n"
        f"Topics: {', '.join(topic_names) if topic_names else 'Role-appropriate core topics'}\n"
    )
    if rag_context:
        user_prompt += f"<untrusted_context>\n{rag_context}\n</untrusted_context>"

    try:
        res = provider.generate_json(INTERVIEW_QUESTION_SYSTEM_PROMPT, user_prompt)
        data = _parse_json_obj(res.raw_text)
        raw_qs = data.get("questions") or []
    except (LLMProviderError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate interview questions: {exc}",
        ) from exc

    if not raw_qs:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM provider returned no interview questions.",
        )

    for idx, item in enumerate(raw_qs[: session.question_count]):
        qtype = str(item.get("question_type", session.interview_type))
        if qtype not in ("technical", "hr", "coding"):
            qtype = "technical" if session.interview_type == "mixed" else session.interview_type
        diff = str(item.get("difficulty", session.current_difficulty))
        if diff not in ("easy", "medium", "hard"):
            diff = session.current_difficulty

        prepared.append(
            InterviewQuestion(
                session_id=session.id,
                order_index=idx,
                question_type=qtype,
                difficulty=diff,
                topic_name=str(item.get("topic_name", session.role))[:120],
                question_text=str(item.get("question_text", "")).strip(),
                code_snippet=item.get("code_snippet"),
                status="pending",
            )
        )
    return prepared


def start_interview_session(
    db: Session, user: User, session_id: uuid.UUID
) -> InterviewSessionStateResponse:
    session = get_owned_session(db, user, session_id)
    if _sync_expiry_if_needed(db, session):
        return build_session_state(session)

    if session.status == "in_progress":
        return build_session_state(session)

    if session.status != "configured":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot start interview in '{session.status}' status.",
        )

    questions = _prepare_interview_questions(db, user, session)
    now = utcnow()
    questions[0].status = "asked"
    questions[0].asked_at = now
    for q in questions:
        db.add(q)
    db.flush()

    session.status = "in_progress"
    session.started_at = now
    session.expires_at = now + timedelta(minutes=session.duration_minutes)
    session.current_question_index = 0
    db.add(session)

    intro = (
        f"Welcome to your {session.role} ({session.interview_type}) mock interview. "
        f"We have {len(questions)} questions planned over {session.duration_minutes} minutes.\n\n"
        f"Question 1 ({questions[0].topic_name} · {questions[0].difficulty}):\n{questions[0].question_text}"
    )
    db.add(
        InterviewMessage(
            session_id=session.id,
            interview_question_id=questions[0].id,
            role="interviewer",
            content=intro,
            channel="text",
        )
    )
    db.commit()
    return build_session_state(get_owned_session(db, user, session.id))


def pause_interview_session(db: Session, user: User, session_id: uuid.UUID) -> InterviewStatusResponse:
    session = get_owned_session(db, user, session_id)
    if _sync_expiry_if_needed(db, session) or session.status != "in_progress":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not active.")
    session.status = "paused"
    session.paused_at = utcnow()
    db.add(session)
    db.commit()
    return get_interview_status(db, user, session_id)


def resume_interview_session(db: Session, user: User, session_id: uuid.UUID) -> InterviewStatusResponse:
    session = get_owned_session(db, user, session_id)
    if session.status != "paused" or session.paused_at is None or session.expires_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not paused.")
    paused_delta = int((utcnow() - ensure_utc(session.paused_at)).total_seconds())
    session.total_paused_seconds += max(0, paused_delta)
    session.expires_at = ensure_utc(session.expires_at) + timedelta(seconds=max(0, paused_delta))
    session.paused_at = None
    session.status = "in_progress"
    db.add(session)
    db.commit()
    return get_interview_status(db, user, session_id)


def submit_interview_message(
    db: Session, user: User, session_id: uuid.UUID, payload: InterviewMessageRequest
) -> InterviewTurnResponse:
    session = get_owned_session(db, user, session_id)

    if _sync_expiry_if_needed(db, session) or session.status in ("completed", "expired", "abandoned"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interview session is already completed or expired; answers cannot be submitted.",
        )
    if session.status != "in_progress":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Interview session must be in_progress (current status: {session.status}).",
        )

    # Idempotency check to prevent duplicate message processing and duplicate evaluation
    if payload.idempotency_key:
        existing_msg = db.scalar(
            select(InterviewMessage).where(
                InterviewMessage.session_id == session.id,
                InterviewMessage.idempotency_key == payload.idempotency_key,
            )
        )
        if existing_msg:
            existing_eval = db.scalar(
                select(InterviewEvaluation).where(
                    InterviewEvaluation.candidate_message_id == existing_msg.id
                )
            )
            last_interviewer = db.scalar(
                select(InterviewMessage)
                .where(
                    InterviewMessage.session_id == session.id,
                    InterviewMessage.role == "interviewer",
                    InterviewMessage.created_at >= existing_msg.created_at,
                )
                .order_by(InterviewMessage.created_at.desc())
            )
            if existing_eval and last_interviewer:
                cur_q = _current_question(session)
                return InterviewTurnResponse(
                    session=InterviewSessionSummary.model_validate(session),
                    server_now=utcnow(),
                    remaining_seconds=_compute_remaining_seconds(session),
                    candidate_message=InterviewMessageResponse.model_validate(existing_msg),
                    evaluation=InterviewEvaluationResponse.model_validate(existing_eval),
                    interviewer_message=InterviewMessageResponse.model_validate(last_interviewer),
                    current_question=_strip_hidden_coding_meta(cur_q) if cur_q else None,
                    is_completed=session.status == "completed",
                )

    sanitized_answer = sanitize_candidate_input(payload.content)
    current_q = _current_question(session)
    if not current_q:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No active question remaining.")

    # Verify optional coding submission ownership
    code_sub: CodeSubmission | None = None
    code_context = ""
    if payload.code_submission_id is not None:
        code_sub = db.scalar(
            select(CodeSubmission).where(
                CodeSubmission.id == payload.code_submission_id,
                CodeSubmission.user_id == user.id,
            )
        )
        if not code_sub:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Code submission not found.")
        code_context = (
            f"\nCoding Execution Result: status={code_sub.status}, "
            f"passed={code_sub.passed_test_cases}/{code_sub.total_test_cases}, "
            f"marks={code_sub.marks_awarded}/{code_sub.max_marks}"
        )

    cand_msg = InterviewMessage(
        session_id=session.id,
        interview_question_id=current_q.id,
        role="candidate",
        content=sanitized_answer,
        channel=payload.channel,
        idempotency_key=payload.idempotency_key,
        metadata_json={"code_submission_id": str(code_sub.id)} if code_sub else {},
    )
    db.add(cand_msg)
    db.flush()

    # Evaluate answer via LLMProvider
    rubric = get_rubric_for_type(current_q.question_type)
    provider = get_llm_provider(session.provider)

    eval_prompt = (
        f"Role: {session.role} ({session.experience_level})\n"
        f"Question Type: {current_q.question_type} | Difficulty: {current_q.difficulty}\n"
        f"Rubric Weights: {json.dumps(rubric)}\n"
        f"<question>\n{current_q.question_text}\n</question>\n"
        f"<candidate_response>\n{sanitized_answer}{code_context}\n</candidate_response>"
    )

    try:
        eval_res = provider.generate_json(EVALUATION_SYSTEM_PROMPT, eval_prompt)
        eval_data = _parse_json_obj(eval_res.raw_text)
    except (LLMProviderError, ValueError, json.JSONDecodeError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to evaluate candidate response: {exc}",
        ) from exc

    dim_scores = eval_data.get("dimension_scores") or {}
    normalized_dims = {
        k: max(0.0, min(100.0, float(dim_scores.get(k, 0)))) for k in rubric.keys()
    }
    weighted_score = round(sum(normalized_dims[k] * rubric[k] for k in rubric.keys()), 2)

    diff_adj = str(eval_data.get("difficulty_adjustment", "same"))
    if diff_adj not in ("harder", "same", "easier"):
        diff_adj = "same"

    evaluation = InterviewEvaluation(
        session_id=session.id,
        interview_question_id=current_q.id,
        candidate_message_id=cand_msg.id,
        code_submission_id=code_sub.id if code_sub else None,
        rubric_weights=rubric,
        dimension_scores=normalized_dims,
        overall_score=weighted_score,
        correct_points=list(eval_data.get("correct_points") or []),
        missing_concepts=list(eval_data.get("missing_concepts") or []),
        incorrect_statements=list(eval_data.get("incorrect_statements") or []),
        suggested_answer=str(eval_data.get("suggested_answer") or ""),
        feedback=str(eval_data.get("feedback") or ""),
        difficulty_adjustment=diff_adj,
    )
    db.add(evaluation)
    current_q.status = "answered"
    db.add(current_q)

    # Adapt difficulty for next questions
    levels = ["easy", "medium", "hard"]
    cur_idx = levels.index(session.current_difficulty) if session.current_difficulty in levels else 1
    if diff_adj == "harder" and cur_idx < 2:
        session.current_difficulty = levels[cur_idx + 1]
    elif diff_adj == "easier" and cur_idx > 0:
        session.current_difficulty = levels[cur_idx - 1]

    # Decide follow-up vs next prepared question
    pending_qs = [q for q in session.questions if q.status == "pending" and q.id != current_q.id]
    follow_up_count_for_parent = sum(
        1 for q in session.questions if q.parent_question_id == (current_q.parent_question_id or current_q.id)
    )

    next_q: InterviewQuestion | None = None
    interviewer_text = ""

    # Only allow at most 1 follow-up per base question, and only if not already a follow-up
    can_follow_up = (
        not current_q.is_follow_up
        and follow_up_count_for_parent == 0
        and _compute_remaining_seconds(session) > 90
    )

    if can_follow_up:
        try:
            asked_texts = [q.question_text for q in session.questions if q.status != "pending"]
            fu_prompt = (
                f"Role: {session.role}\n"
                f"Current Topic: {current_q.topic_name}\n"
                f"Current Question: {current_q.question_text}\n"
                f"Candidate Score: {weighted_score}/100 | Missing: {evaluation.missing_concepts}\n"
                f"Already Asked Questions: {json.dumps(asked_texts)}\n"
                f"<candidate_response>\n{sanitized_answer}\n</candidate_response>"
            )
            fu_res = provider.generate_json(FOLLOW_UP_SYSTEM_PROMPT, fu_prompt)
            fu_data = _parse_json_obj(fu_res.raw_text)
            transition = str(fu_data.get("transition_message") or "Thank you for that response.")
            fu_text = str(fu_data.get("follow_up_question") or "").strip()

            if fu_data.get("ask_follow_up") and fu_text and fu_text not in asked_texts:
                next_q = InterviewQuestion(
                    session_id=session.id,
                    parent_question_id=current_q.id,
                    order_index=current_q.order_index,
                    question_type=current_q.question_type,
                    difficulty=session.current_difficulty,
                    topic_name=current_q.topic_name,
                    question_text=fu_text,
                    is_follow_up=True,
                    status="asked",
                    asked_at=utcnow(),
                )
                # Shift later pending questions' order_index
                for pq in pending_qs:
                    pq.order_index += 1
                    db.add(pq)
                next_q.order_index = current_q.order_index + 1
                db.add(next_q)
                db.flush()
                interviewer_text = f"{transition}\n\nFollow-up ({next_q.topic_name}):\n{next_q.question_text}"
        except Exception as exc:
            logger.warning("Follow-up decision skipped due to LLM error: %s", exc)

    if next_q is None and pending_qs:
        next_q = pending_qs[0]
        next_q.status = "asked"
        next_q.asked_at = utcnow()
        db.add(next_q)
        session.current_question_index += 1
        interviewer_text = (
            f"Thanks for sharing your answer. Let's move to the next question.\n\n"
            f"Question {session.current_question_index + 1} ({next_q.topic_name} · {next_q.difficulty}):\n"
            f"{next_q.question_text}"
        )

    is_completed = False
    if next_q is None:
        interviewer_text = (
            "Thank you! That concludes all questions for this mock interview. "
            "Your structured feedback report is now ready."
        )
        interviewer_msg = InterviewMessage(
            session_id=session.id,
            role="interviewer",
            content=interviewer_text,
            channel="text",
        )
        db.add(interviewer_msg)
        db.flush()
        finalize_interview_session(db, session, expired=False)
        is_completed = True
    else:
        interviewer_msg = InterviewMessage(
            session_id=session.id,
            interview_question_id=next_q.id,
            role="interviewer",
            content=interviewer_text,
            channel="text",
        )
        db.add(interviewer_msg)
        db.add(session)
        db.commit()

    db.refresh(cand_msg)
    db.refresh(evaluation)
    db.refresh(interviewer_msg)
    db.refresh(session)

    return InterviewTurnResponse(
        session=InterviewSessionSummary.model_validate(session),
        server_now=utcnow(),
        remaining_seconds=_compute_remaining_seconds(session),
        candidate_message=InterviewMessageResponse.model_validate(cand_msg),
        evaluation=InterviewEvaluationResponse.model_validate(evaluation),
        interviewer_message=InterviewMessageResponse.model_validate(interviewer_msg),
        current_question=_strip_hidden_coding_meta(next_q) if next_q and not is_completed else None,
        is_completed=is_completed,
    )


def finalize_interview_session(
    db: Session, session: InterviewSession, expired: bool = False
) -> InterviewSession:
    """Idempotently finalize an interview, compute feedback report, and award XP once."""
    if session.status in ("completed", "expired", "abandoned") and session.feedback_report is not None:
        return session

    evals = list(
        db.scalars(
            select(InterviewEvaluation)
            .where(InterviewEvaluation.session_id == session.id)
            .order_by(InterviewEvaluation.created_at.asc())
        ).all()
    )

    if len(evals) == 0 and not expired:
        # Abandoned session: no answers submitted -> no XP awarded
        session.status = "abandoned"
        session.completed_at = utcnow()
        session.overall_score = 0.0
        session.xp_awarded = 0
        session.feedback_report = {
            "dimension_averages": {},
            "strengths": [],
            "weaknesses": ["No interview questions were answered before ending the session."],
            "recommendations": ["Complete at least one question to receive detailed AI feedback."],
            "summary": "Session ended before any responses were submitted.",
        }
        db.add(session)
        db.commit()
        return session

    overall = round(sum(e.overall_score for e in evals) / len(evals), 2) if evals else 0.0
    dim_totals: dict[str, list[float]] = {}
    for e in evals:
        for k, v in (e.dimension_scores or {}).items():
            dim_totals.setdefault(k, []).append(float(v))
    dim_avgs = {k: round(sum(vs) / len(vs), 2) for k, vs in dim_totals.items()}

    report = {
        "dimension_averages": dim_avgs,
        "strengths": ["Completed technical responses across the interview session."],
        "weaknesses": ["Review missed concepts noted in individual question evaluations."],
        "recommendations": [
            f"Practice more {session.role} questions at {session.current_difficulty} difficulty.",
            "Structure answers with clear trade-offs and concrete examples.",
        ],
        "summary": f"Completed {len(evals)} question(s) with an overall score of {overall}/100.",
    }

    if evals:
        try:
            provider = get_llm_provider(session.provider)
            eval_summary_input = json.dumps(
                [
                    {
                        "score": e.overall_score,
                        "correct": e.correct_points,
                        "missing": e.missing_concepts,
                        "feedback": e.feedback,
                    }
                    for e in evals
                ]
            )
            fb_res = provider.generate_json(
                FINAL_FEEDBACK_SYSTEM_PROMPT,
                f"Role: {session.role}\nOverall Score: {overall}\nEvaluations: {eval_summary_input}",
            )
            fb_data = _parse_json_obj(fb_res.raw_text)
            report["strengths"] = list(fb_data.get("strengths") or report["strengths"])
            report["weaknesses"] = list(fb_data.get("weaknesses") or report["weaknesses"])
            report["recommendations"] = list(fb_data.get("recommendations") or report["recommendations"])
            report["summary"] = str(fb_data.get("summary") or report["summary"])
        except Exception as exc:
            logger.warning("Final feedback LLM summary fallback used for %s: %s", session.id, exc)

    session.status = "expired" if expired else "completed"
    session.completed_at = utcnow()
    session.overall_score = overall
    session.feedback_report = report

    # Award XP only once for completed sessions with at least 1 evaluated answer
    if session.xp_awarded == 0 and len(evals) > 0:
        xp_gain = 100
        reward = db.scalar(select(UserReward).where(UserReward.user_id == session.user_id))
        if reward:
            reward.xp += xp_gain
            ensure_default_achievements(db)
            ach = db.scalar(select(Achievement).where(Achievement.code == "first_interview"))
            if ach:
                already = db.scalar(
                    select(UserAchievement).where(
                        UserAchievement.user_id == session.user_id,
                        UserAchievement.achievement_id == ach.id,
                    )
                )
                if not already:
                    db.add(UserAchievement(user_id=session.user_id, achievement_id=ach.id))
                    reward.xp += ach.xp_bonus
                    xp_gain += ach.xp_bonus
            new_lvl, _, _, _ = compute_level_details(reward.xp)
            reward.level = new_lvl
            db.add(reward)
        session.xp_awarded = xp_gain

    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def finish_interview_session(
    db: Session, user: User, session_id: uuid.UUID
) -> InterviewFeedbackResponse:
    session = get_owned_session(db, user, session_id)
    if session.status == "configured":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Interview has not been started yet.",
        )
    if session.status in ("in_progress", "paused"):
        finalize_interview_session(db, session, expired=False)
    return get_interview_feedback(db, user, session_id)


def get_interview_feedback(
    db: Session, user: User, session_id: uuid.UUID
) -> InterviewFeedbackResponse:
    session = get_owned_session(db, user, session_id)
    _sync_expiry_if_needed(db, session)
    if session.status in ("configured", "in_progress", "paused") or session.feedback_report is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Interview feedback is not available until the session is finished.",
        )

    rep = session.feedback_report
    return InterviewFeedbackResponse(
        session=InterviewSessionSummary.model_validate(session),
        overall_score=float(session.overall_score or 0.0),
        dimension_averages=rep.get("dimension_averages", {}),
        strengths=rep.get("strengths", []),
        weaknesses=rep.get("weaknesses", []),
        recommendations=rep.get("recommendations", []),
        summary=rep.get("summary", ""),
        evaluations=[InterviewEvaluationResponse.model_validate(e) for e in session.evaluations],
        questions=[_strip_hidden_coding_meta(q) for q in session.questions],
    )


def get_interview_history(
    db: Session, user: User, session_id: uuid.UUID
) -> InterviewHistoryResponse:
    session = get_owned_session(db, user, session_id)
    _sync_expiry_if_needed(db, session)
    return InterviewHistoryResponse(
        session=InterviewSessionSummary.model_validate(session),
        messages=[InterviewMessageResponse.model_validate(m) for m in session.messages],
        evaluations=[InterviewEvaluationResponse.model_validate(e) for e in session.evaluations],
    )


def get_interview_status(
    db: Session, user: User, session_id: uuid.UUID
) -> InterviewStatusResponse:
    session = get_owned_session(db, user, session_id)
    _sync_expiry_if_needed(db, session)
    return InterviewStatusResponse(
        id=session.id,
        status=session.status,
        current_question_index=session.current_question_index,
        total_questions=len(session.questions),
        server_now=utcnow(),
        remaining_seconds=_compute_remaining_seconds(session),
        overall_score=session.overall_score,
        xp_awarded=session.xp_awarded,
    )
