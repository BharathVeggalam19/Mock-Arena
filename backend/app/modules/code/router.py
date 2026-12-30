import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.code.schemas import (
    CodeRunRequest,
    CodeSubmissionResponse,
    CodeSubmitRequest,
    CodingQuestionPublicResponse,
)
from app.modules.code.service import (
    create_code_run,
    create_code_submit,
    get_coding_question_public,
    get_owned_submission,
    list_submission_history,
    to_submission_response,
)
from app.modules.code.tasks import dispatch_code_execution
from app.modules.users.models import User

code_router = APIRouter(prefix="/code", tags=["Secure Coding Engine"])


@code_router.post(
    "/run",
    response_model=CodeSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_code(
    payload: CodeRunRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CodeSubmissionResponse:
    sub = create_code_run(db, current_user, payload)
    dispatch_code_execution(sub.id, background_tasks)
    return to_submission_response(sub)


@code_router.post(
    "/submit",
    response_model=CodeSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_code(
    payload: CodeSubmitRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CodeSubmissionResponse:
    sub = create_code_submit(db, current_user, payload)
    dispatch_code_execution(sub.id, background_tasks)
    return to_submission_response(sub)


@code_router.get("/submissions/history", response_model=list[CodeSubmissionResponse])
def get_submission_history(
    question_id: uuid.UUID | None = Query(default=None),
    attempt_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[CodeSubmissionResponse]:
    return list_submission_history(db, current_user, question_id, attempt_id)


@code_router.get("/submissions/{submission_id}", response_model=CodeSubmissionResponse)
def get_submission_status(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CodeSubmissionResponse:
    sub = get_owned_submission(db, current_user, submission_id)
    return to_submission_response(sub)


@code_router.get("/questions/{question_id}", response_model=CodingQuestionPublicResponse)
def get_coding_question(
    question_id: uuid.UUID,
    attempt_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CodingQuestionPublicResponse:
    return get_coding_question_public(db, current_user, question_id, attempt_id)
