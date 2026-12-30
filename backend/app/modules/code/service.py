from datetime import datetime, timezone
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import logger
from app.modules.assessments.models import AssessmentQuestion, Attempt, UserAnswer
from app.modules.assessments.service import get_owned_attempt, sync_expiry_if_needed
from app.modules.code.models import CodeSubmission
from app.modules.code.sandbox import (
    SandboxCaseInput,
    execute_python_in_docker,
    run_code_against_cases,
)
from app.modules.code.schemas import (
    CodeRunRequest,
    CodeSubmissionResponse,
    CodeSubmitRequest,
    CodingExample,
    CodingQuestionPublicResponse,
    TestCaseResultItem,
)
from app.modules.questions.models import Question
from app.modules.users.models import User


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_coding_question(db: Session, question_id: uuid.UUID) -> Question:
    q = db.scalar(select(Question).options(joinedload(Question.topic)).where(Question.id == question_id))
    if not q:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found.")
    if q.question_type != "coding":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question is not a coding question.",
        )
    return q


def _verify_attempt_for_coding(
    db: Session, user: User, attempt_id: uuid.UUID | None, question_id: uuid.UUID
) -> Attempt | None:
    if attempt_id is None:
        return None
    attempt = get_owned_attempt(db, user, attempt_id)
    if sync_expiry_if_needed(db, attempt) or attempt.status != "in_progress":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assessment attempt is closed or expired; code cannot be submitted.",
        )
    qids = {aq.question_id for aq in attempt.assessment.assessment_questions}
    if question_id not in qids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Coding question does not belong to this assessment attempt.",
        )
    return attempt


def get_coding_question_public(
    db: Session, user: User, question_id: uuid.UUID, attempt_id: uuid.UUID | None = None
) -> CodingQuestionPublicResponse:
    q = _get_coding_question(db, question_id)
    if attempt_id is not None:
        attempt = get_owned_attempt(db, user, attempt_id)
        qids = {aq.question_id for aq in attempt.assessment.assessment_questions}
        if question_id not in qids:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not part of attempt.")
    elif q.created_by_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    meta = q.coding_metadata or {}
    visible_cases = [
        {"input": tc.get("input", ""), "expected_output": tc.get("expected_output", "")}
        for tc in (meta.get("visible_test_cases") or [])
    ]
    hidden_count = len(meta.get("hidden_test_cases") or [])

    examples = [
        CodingExample(**ex)
        for ex in (meta.get("examples") or [])
        if isinstance(ex, dict) and "input" in ex and "output" in ex
    ]

    return CodingQuestionPublicResponse(
        id=q.id,
        title=q.title,
        prompt=q.prompt,
        difficulty=q.difficulty,
        topic_name=q.topic.name if q.topic else None,
        marks=q.marks,
        problem_description=str(meta.get("problem_description") or q.prompt),
        input_format=meta.get("input_format"),
        output_format=meta.get("output_format"),
        constraints=meta.get("constraints"),
        examples=examples,
        starter_code=str(meta.get("starter_code") or q.code_snippet or "# Write your Python solution here\n"),
        function_signature=meta.get("function_signature"),
        visible_test_cases=visible_cases,
        hidden_test_cases_count=hidden_count,
        time_limit_seconds=int(meta.get("time_limit_seconds") or settings.SANDBOX_DEFAULT_TIMEOUT_SECONDS),
        memory_limit_mb=int(meta.get("memory_limit_mb") or settings.SANDBOX_DEFAULT_MEMORY_MB),
    )


def to_submission_response(sub: CodeSubmission) -> CodeSubmissionResponse:
    safe_results: list[TestCaseResultItem] = []
    for item in sub.test_results or []:
        is_hidden = bool(item.get("is_hidden", False))
        safe_results.append(
            TestCaseResultItem(
                case_id=str(item.get("case_id", "")),
                is_hidden=is_hidden,
                passed=bool(item.get("passed", False)),
                status=str(item.get("status", "")),
                execution_time_ms=int(item.get("execution_time_ms", 0)),
                stdout=None if is_hidden else item.get("stdout"),
                stderr=None if is_hidden and item.get("status") == "wrong_answer" else item.get("stderr"),
                expected_output=None if is_hidden else item.get("expected_output"),
            )
        )

    return CodeSubmissionResponse(
        id=sub.id,
        question_id=sub.question_id,
        attempt_id=sub.attempt_id,
        mode=sub.mode,
        language=sub.language,
        source_code=sub.source_code,
        custom_input=sub.custom_input,
        status=sub.status,
        passed_test_cases=sub.passed_test_cases,
        total_test_cases=sub.total_test_cases,
        marks_awarded=sub.marks_awarded,
        max_marks=sub.max_marks,
        execution_time_ms=sub.execution_time_ms,
        memory_used_kb=sub.memory_used_kb,
        stdout=sub.stdout,
        stderr=sub.stderr,
        test_results=safe_results,
        is_final_submission=sub.is_final_submission,
        created_at=sub.created_at,
        completed_at=sub.completed_at,
    )


def create_code_run(db: Session, user: User, payload: CodeRunRequest) -> CodeSubmission:
    q = _get_coding_question(db, payload.question_id)
    attempt = _verify_attempt_for_coding(db, user, payload.attempt_id, q.id)
    if attempt is None and q.created_by_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    sub = CodeSubmission(
        user_id=user.id,
        question_id=q.id,
        attempt_id=attempt.id if attempt else None,
        mode="run",
        language=payload.language,
        source_code=payload.source_code,
        custom_input=payload.custom_input,
        status="queued",
        max_marks=q.marks,
        is_final_submission=False,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def create_code_submit(db: Session, user: User, payload: CodeSubmitRequest) -> CodeSubmission:
    q = _get_coding_question(db, payload.question_id)
    attempt = _verify_attempt_for_coding(db, user, payload.attempt_id, q.id)
    if attempt is None and q.created_by_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    max_marks = q.marks
    if attempt is not None:
        aq = db.scalar(
            select(AssessmentQuestion).where(
                AssessmentQuestion.assessment_id == attempt.assessment_id,
                AssessmentQuestion.question_id == q.id,
            )
        )
        if aq:
            max_marks = aq.marks

    sub = CodeSubmission(
        user_id=user.id,
        question_id=q.id,
        attempt_id=attempt.id if attempt else None,
        mode="submit",
        language=payload.language,
        source_code=payload.source_code,
        status="queued",
        max_marks=max_marks,
        is_final_submission=True,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def execute_code_submission(submission_id: uuid.UUID, db: Session | None = None) -> None:
    """Execute a queued code submission inside the isolated Docker sandbox."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        sub = session.scalar(select(CodeSubmission).where(CodeSubmission.id == submission_id))
        if not sub:
            return
        if sub.status not in ("queued", "running"):
            logger.info("Skipping duplicate execution for submission %s (status=%s)", sub.id, sub.status)
            return

        q = session.scalar(select(Question).where(Question.id == sub.question_id))
        if not q:
            sub.status = "internal_error"
            sub.stderr = "Question no longer exists."
            sub.completed_at = utcnow()
            session.add(sub)
            session.commit()
            return

        sub.status = "running"
        session.add(sub)
        session.commit()

        meta = q.coding_metadata or {}
        timeout_s = int(meta.get("time_limit_seconds") or settings.SANDBOX_DEFAULT_TIMEOUT_SECONDS)
        memory_mb = int(meta.get("memory_limit_mb") or settings.SANDBOX_DEFAULT_MEMORY_MB)

        if sub.mode == "run" and sub.custom_input is not None:
            try:
                raw = execute_python_in_docker(
                    source_code=sub.source_code,
                    stdin_data=sub.custom_input,
                    timeout_seconds=timeout_s,
                    memory_mb=memory_mb,
                )
                if raw.get("oom") or "MemoryError" in str(raw.get("stderr", "")):
                    sub.status = "memory_limit_exceeded"
                elif raw.get("timed_out"):
                    sub.status = "time_limit_exceeded"
                elif int(raw.get("returncode", 0)) != 0:
                    sub.status = "runtime_error"
                else:
                    sub.status = "accepted"
                sub.stdout = str(raw.get("stdout", ""))
                sub.stderr = str(raw.get("stderr", ""))
                sub.execution_time_ms = int(raw.get("elapsed_ms", 0))
                sub.memory_used_kb = raw.get("memory_kb")
            except Exception as exc:
                logger.error("Custom run failed for %s: %s", sub.id, exc)
                sub.status = "internal_error"
                sub.stderr = "Execution sandbox is currently unavailable."
            sub.completed_at = utcnow()
            session.add(sub)
            session.commit()
            return

        # Build test cases: visible only for "run", visible + hidden for "submit"
        cases: list[SandboxCaseInput] = []
        for idx, tc in enumerate(meta.get("visible_test_cases") or []):
            cases.append(
                SandboxCaseInput(
                    case_id=f"visible-{idx + 1}",
                    stdin=str(tc.get("input", "")),
                    expected_output=str(tc.get("expected_output", "")),
                    is_hidden=False,
                )
            )
        if sub.mode == "submit":
            for idx, tc in enumerate(meta.get("hidden_test_cases") or []):
                cases.append(
                    SandboxCaseInput(
                        case_id=f"hidden-{idx + 1}",
                        stdin=str(tc.get("input", "")),
                        expected_output=str(tc.get("expected_output", "")),
                        is_hidden=True,
                    )
                )

        # Fallback if question only has legacy correct_answer.test_cases
        if not cases:
            for idx, tc in enumerate((q.correct_answer or {}).get("test_cases") or []):
                cases.append(
                    SandboxCaseInput(
                        case_id=f"case-{idx + 1}",
                        stdin=str(tc.get("input", "")),
                        expected_output=str(tc.get("expected_output", "")),
                        is_hidden=False,
                    )
                )

        if not cases:
            sub.status = "internal_error"
            sub.stderr = "No test cases configured for this coding question."
            sub.completed_at = utcnow()
            session.add(sub)
            session.commit()
            return

        exec_res = run_code_against_cases(
            source_code=sub.source_code,
            cases=cases,
            timeout_seconds=timeout_s,
            memory_mb=memory_mb,
        )

        sub.status = exec_res.status
        sub.passed_test_cases = exec_res.passed_count
        sub.total_test_cases = exec_res.total_count
        sub.execution_time_ms = exec_res.execution_time_ms
        sub.memory_used_kb = exec_res.memory_used_kb
        sub.stdout = exec_res.stdout
        sub.stderr = exec_res.stderr
        sub.test_results = [
            {
                "case_id": cr.case_id,
                "is_hidden": cr.is_hidden,
                "passed": cr.passed,
                "status": cr.status,
                "execution_time_ms": cr.execution_time_ms,
                "stdout": cr.stdout,
                "stderr": cr.stderr,
                "expected_output": cr.expected_output,
            }
            for cr in exec_res.case_results
        ]

        # Partial scoring on submit
        if sub.mode == "submit" and exec_res.total_count > 0:
            ratio = exec_res.passed_count / exec_res.total_count
            sub.marks_awarded = round(sub.max_marks * ratio, 2)

            # Sync into UserAnswer if linked to an in_progress assessment attempt
            if sub.attempt_id is not None:
                ans = session.scalar(
                    select(UserAnswer).where(
                        UserAnswer.attempt_id == sub.attempt_id,
                        UserAnswer.question_id == sub.question_id,
                    )
                )
                ans_payload = {
                    "text": sub.source_code,
                    "submission_id": str(sub.id),
                    "passed_test_cases": sub.passed_test_cases,
                    "total_test_cases": sub.total_test_cases,
                    "marks_awarded": sub.marks_awarded,
                    "status": sub.status,
                }
                if ans:
                    ans.answer_data = ans_payload
                    ans.updated_at = utcnow()
                    session.add(ans)
                else:
                    session.add(
                        UserAnswer(
                            attempt_id=sub.attempt_id,
                            question_id=sub.question_id,
                            answer_data=ans_payload,
                        )
                    )

        sub.completed_at = utcnow()
        session.add(sub)
        session.commit()
    except Exception as exc:
        logger.exception("Unexpected error executing submission %s: %s", submission_id, exc)
        sub = session.scalar(select(CodeSubmission).where(CodeSubmission.id == submission_id))
        if sub:
            sub.status = "internal_error"
            sub.stderr = "Internal execution error."
            sub.completed_at = utcnow()
            session.add(sub)
            session.commit()
    finally:
        if own_session:
            session.close()


def get_owned_submission(db: Session, user: User, submission_id: uuid.UUID) -> CodeSubmission:
    sub = db.scalar(select(CodeSubmission).where(CodeSubmission.id == submission_id))
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    if sub.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this submission.",
        )
    return sub


def list_submission_history(
    db: Session,
    user: User,
    question_id: uuid.UUID | None = None,
    attempt_id: uuid.UUID | None = None,
) -> list[CodeSubmissionResponse]:
    stmt = (
        select(CodeSubmission)
        .where(CodeSubmission.user_id == user.id)
        .order_by(CodeSubmission.created_at.desc())
        .limit(50)
    )
    if question_id is not None:
        stmt = stmt.where(CodeSubmission.question_id == question_id)
    if attempt_id is not None:
        stmt = stmt.where(CodeSubmission.attempt_id == attempt_id)
    subs = db.scalars(stmt).all()
    return [to_submission_response(s) for s in subs]
