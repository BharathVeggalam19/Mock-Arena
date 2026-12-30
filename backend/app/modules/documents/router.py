import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.ai.schemas import AIJobResponse
from app.modules.auth.dependencies import get_current_user
from app.modules.documents.schemas import (
    ApproveDocumentQuestionsRequest,
    ApproveDocumentQuestionsResponse,
    DocumentQuestionsResponse,
    DocumentStatusResponse,
    DocumentSummaryResponse,
    GenerateSimilarRequest,
)
from app.modules.documents.service import (
    approve_document_questions,
    create_uploaded_document,
    delete_document,
    generate_similar_from_document,
    get_document_questions,
    get_document_status,
    list_documents,
    reembed_document,
    to_document_summary,
)
from app.modules.documents.tasks import dispatch_document_processing
from app.modules.users.models import User

documents_router = APIRouter(prefix="/documents", tags=["Documents & RAG"])


@documents_router.post(
    "/upload",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentSummaryResponse:
    content = await file.read()
    doc = create_uploaded_document(db, current_user, file.filename or "document.txt", content)
    dispatch_document_processing(doc.id, background_tasks)
    return to_document_summary(doc)


@documents_router.get("", response_model=list[DocumentSummaryResponse])
def get_my_documents(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DocumentSummaryResponse]:
    return list_documents(db, current_user, search, status_filter)


@documents_router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def read_document_status(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentStatusResponse:
    return get_document_status(db, current_user, document_id)


@documents_router.get("/{document_id}/questions", response_model=DocumentQuestionsResponse)
def read_document_questions(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentQuestionsResponse:
    return get_document_questions(db, current_user, document_id)


@documents_router.post("/{document_id}/approve", response_model=ApproveDocumentQuestionsResponse)
def approve_extracted_questions(
    document_id: uuid.UUID,
    payload: ApproveDocumentQuestionsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApproveDocumentQuestionsResponse:
    return approve_document_questions(db, current_user, document_id, payload)


@documents_router.post("/{document_id}/generate-similar", response_model=AIJobResponse)
def generate_similar_questions(
    document_id: uuid.UUID,
    payload: GenerateSimilarRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AIJobResponse:
    return generate_similar_from_document(db, current_user, document_id, payload)


@documents_router.post("/{document_id}/reembed", response_model=DocumentSummaryResponse)
def reembed_existing_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentSummaryResponse:
    return reembed_document(db, current_user, document_id)


@documents_router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    delete_document(db, current_user, document_id)
