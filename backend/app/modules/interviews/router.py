import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.interviews.schemas import (
    InterviewCreateRequest,
    InterviewFeedbackResponse,
    InterviewHistoryResponse,
    InterviewMessageRequest,
    InterviewSessionStateResponse,
    InterviewSessionSummary,
    InterviewStatsSummary,
    InterviewStatusResponse,
    InterviewTurnResponse,
)
from app.modules.interviews.service import (
    build_session_state,
    create_interview_session,
    finish_interview_session,
    get_interview_feedback,
    get_interview_history,
    get_interview_status,
    get_owned_session,
    list_interview_sessions,
    pause_interview_session,
    resume_interview_session,
    start_interview_session,
    submit_interview_message,
)
from app.modules.users.models import User

interviews_router = APIRouter(prefix="/interviews", tags=["AI Mock Interviews"])


@interviews_router.post("", response_model=InterviewSessionSummary, status_code=status.HTTP_201_CREATED)
def create_interview(
    payload: InterviewCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewSessionSummary:
    return create_interview_session(db, current_user, payload)


@interviews_router.get("", response_model=InterviewStatsSummary)
def list_interviews(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewStatsSummary:
    return list_interview_sessions(db, current_user)


@interviews_router.get("/{session_id}", response_model=InterviewSessionStateResponse)
def get_interview(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewSessionStateResponse:
    return build_session_state(get_owned_session(db, current_user, session_id))


@interviews_router.post("/{session_id}/start", response_model=InterviewSessionStateResponse)
def start_interview(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewSessionStateResponse:
    return start_interview_session(db, current_user, session_id)


@interviews_router.post("/{session_id}/pause", response_model=InterviewStatusResponse)
def pause_interview(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewStatusResponse:
    return pause_interview_session(db, current_user, session_id)


@interviews_router.post("/{session_id}/resume", response_model=InterviewStatusResponse)
def resume_interview(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewStatusResponse:
    return resume_interview_session(db, current_user, session_id)


@interviews_router.post("/{session_id}/message", response_model=InterviewTurnResponse)
def post_interview_message(
    session_id: uuid.UUID,
    payload: InterviewMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewTurnResponse:
    return submit_interview_message(db, current_user, session_id, payload)


@interviews_router.get("/{session_id}/history", response_model=InterviewHistoryResponse)
def read_interview_history(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewHistoryResponse:
    return get_interview_history(db, current_user, session_id)


@interviews_router.post("/{session_id}/finish", response_model=InterviewFeedbackResponse)
def finish_interview(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewFeedbackResponse:
    return finish_interview_session(db, current_user, session_id)


@interviews_router.get("/{session_id}/feedback", response_model=InterviewFeedbackResponse)
def read_interview_feedback(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewFeedbackResponse:
    return get_interview_feedback(db, current_user, session_id)


@interviews_router.get("/{session_id}/status", response_model=InterviewStatusResponse)
def read_interview_status(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InterviewStatusResponse:
    return get_interview_status(db, current_user, session_id)
