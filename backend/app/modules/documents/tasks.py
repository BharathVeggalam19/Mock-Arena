import uuid

from fastapi import BackgroundTasks
import redis

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.logging import logger
from app.modules.documents.service import process_document_pipeline


@celery_app.task(bind=True, name="documents.process_document", max_retries=2, default_retry_delay=5)
def process_document_task(self, document_id: str) -> None:
    """Celery task to ingest, OCR, chunk, embed, and extract questions from a document."""
    try:
        process_document_pipeline(uuid.UUID(document_id))
    except Exception as exc:
        logger.warning("Celery task failed for document %s: %s", document_id, exc)
        raise self.retry(exc=exc)


def dispatch_document_processing(document_id: uuid.UUID, background_tasks: BackgroundTasks) -> str:
    """Dispatch to Celery+Redis when broker is available; otherwise fall back to BackgroundTasks."""
    try:
        client = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=0.5)
        client.ping()
        process_document_task.delay(str(document_id))
        return "celery"
    except Exception:
        logger.info(
            "Redis broker unavailable locally; running document %s via FastAPI BackgroundTasks",
            document_id,
        )
        background_tasks.add_task(process_document_pipeline, document_id)
        return "background_tasks"
