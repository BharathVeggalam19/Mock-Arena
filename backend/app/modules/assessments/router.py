import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.assessments.schemas import (
    AssessmentCreate,
    AssessmentSummaryResponse,
    AttemptStateResponse,
    ResultResponse,
    SaveAnswersRequest,
    SaveAnswersResponse,
)
from app.modules.assessments.service import (
    create_assessment,
    get_attempt_result,
    get_attempt_state,
    get_owned_assessment,
    list_assessments,
    save_attempt_answers,
    start_assessment,
    submit_attempt,
)
from app.modules.auth.dependencies import get_current_user
from app.modules.users.models import User

assessments_router = APIRouter(prefix="/assessments", tags=["Assessments"])
attempts_router = APIRouter(prefix="/attempts", tags=["Assessment Attempts"])


@assessments_router.get("", response_model=list[AssessmentSummaryResponse])
def get_my_assessments(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AssessmentSummaryResponse]:
    return list_assessments(db, current_user)


@assessments_router.post("", response_model=AssessmentSummaryResponse, status_code=status.HTTP_201_CREATED)
def create_new_assessment(
    payload: AssessmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AssessmentSummaryResponse:
    return create_assessment(db, current_user, payload)


@assessments_router.get("/{assessment_id}", response_model=AssessmentSummaryResponse)
def get_assessment_detail(
    assessment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AssessmentSummaryResponse:
    return AssessmentSummaryResponse.model_validate(
        get_owned_assessment(db, current_user, assessment_id)
    )


@assessments_router.post("/{assessment_id}/start", response_model=AttemptStateResponse)
def start_assessment_attempt(
    assessment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AttemptStateResponse:
    return start_assessment(db, current_user, assessment_id)


@attempts_router.get("/{attempt_id}", response_model=AttemptStateResponse)
def read_attempt(
    attempt_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AttemptStateResponse:
    return get_attempt_state(db, current_user, attempt_id)


@attempts_router.put("/{attempt_id}/answers", response_model=SaveAnswersResponse)
def upsert_attempt_answers(
    attempt_id: uuid.UUID,
    payload: SaveAnswersRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SaveAnswersResponse:
    return save_attempt_answers(db, current_user, attempt_id, payload)


@attempts_router.post("/{attempt_id}/submit", response_model=ResultResponse)
def submit_assessment_attempt(
    attempt_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ResultResponse:
    return submit_attempt(db, current_user, attempt_id)


@attempts_router.get("/{attempt_id}/result", response_model=ResultResponse)
def read_attempt_result(
    attempt_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ResultResponse:
    return get_attempt_result(db, current_user, attempt_id)
