import uuid

from fastapi import BackgroundTasks
import redis

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.logging import logger
from app.modules.code.service import execute_code_submission


@celery_app.task(bind=True, name="code.execute_submission", max_retries=1, default_retry_delay=2)
def execute_code_submission_task(self, submission_id: str) -> None:
    """Celery task to run a coding submission inside an isolated Docker sandbox."""
    try:
        execute_code_submission(uuid.UUID(submission_id))
    except Exception as exc:
        logger.warning("Celery code execution task failed for %s: %s", submission_id, exc)
        raise self.retry(exc=exc)


def dispatch_code_execution(submission_id: uuid.UUID, background_tasks: BackgroundTasks) -> str:
    """Dispatch to Celery+Redis when broker is available; otherwise fall back to BackgroundTasks."""
    try:
        client = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=0.5)
        client.ping()
        execute_code_submission_task.delay(str(submission_id))
        return "celery"
    except Exception:
        logger.info(
            "Redis broker unavailable locally; running code submission %s via BackgroundTasks",
            submission_id,
        )
        background_tasks.add_task(execute_code_submission, submission_id)
        return "background_tasks"
