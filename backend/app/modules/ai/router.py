import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.ai.schemas import (
    AIJobPreviewResponse,
    AIJobResponse,
    ApproveJobRequest,
    ApproveJobResponse,
    GenerateQuestionsRequest,
    RegenerateRequest,
)
from app.modules.ai.service import (
    approve_ai_job,
    create_ai_generation_job,
    execute_ai_generation_job,
    get_ai_job_preview,
    get_owned_ai_job,
    prepare_job_regeneration,
    to_job_response,
)
from app.modules.auth.dependencies import get_current_user
from app.modules.users.models import User

ai_router = APIRouter(prefix="/ai", tags=["AI Question Generation"])


@ai_router.post(
    "/generate-questions",
    response_model=AIJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_questions(
    payload: GenerateQuestionsRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AIJobResponse:
    job = create_ai_generation_job(db, current_user, payload)
    background_tasks.add_task(execute_ai_generation_job, job.id)
    return to_job_response(job)


@ai_router.get("/jobs/{job_id}", response_model=AIJobResponse)
def get_job_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AIJobResponse:
    job = get_owned_ai_job(db, current_user, job_id)
    return to_job_response(job)


@ai_router.get("/jobs/{job_id}/preview", response_model=AIJobPreviewResponse)
def preview_job_questions(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AIJobPreviewResponse:
    return get_ai_job_preview(db, current_user, job_id)


@ai_router.post("/jobs/{job_id}/regenerate", response_model=AIJobResponse)
def regenerate_job(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    payload: RegenerateRequest = RegenerateRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AIJobResponse:
    job = prepare_job_regeneration(db, current_user, job_id, payload)
    background_tasks.add_task(execute_ai_generation_job, job.id)
    return to_job_response(job)


@ai_router.post("/jobs/{job_id}/approve", response_model=ApproveJobResponse)
def approve_job(
    job_id: uuid.UUID,
    payload: ApproveJobRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApproveJobResponse:
    return approve_ai_job(db, current_user, job_id, payload)
