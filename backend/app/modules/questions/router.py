import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.questions.schemas import (
    QuestionCreate,
    QuestionResponse,
    QuestionUpdate,
    TopicCreate,
    TopicResponse,
)
from app.modules.questions.service import (
    create_question,
    create_topic,
    delete_question,
    list_questions,
    list_topics,
    to_question_response,
    get_owned_question,
    update_question,
)
from app.modules.users.models import User

topics_router = APIRouter(prefix="/topics", tags=["Topics"])
questions_router = APIRouter(prefix="/questions", tags=["Question Bank"])


@topics_router.get("", response_model=list[TopicResponse])
def get_topics(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[TopicResponse]:
    return [TopicResponse.model_validate(t) for t in list_topics(db)]


@topics_router.post("", response_model=TopicResponse, status_code=status.HTTP_201_CREATED)
def add_topic(
    payload: TopicCreate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> TopicResponse:
    return TopicResponse.model_validate(create_topic(db, payload))


@questions_router.get("", response_model=list[QuestionResponse])
def get_questions(
    topic_id: uuid.UUID | None = Query(default=None),
    question_type: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[QuestionResponse]:
    return list_questions(db, current_user, topic_id, question_type, difficulty, search)


@questions_router.post("", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED)
def add_question(
    payload: QuestionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QuestionResponse:
    return create_question(db, current_user, payload)


@questions_router.get("/{question_id}", response_model=QuestionResponse)
def get_question(
    question_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QuestionResponse:
    return to_question_response(get_owned_question(db, current_user, question_id))


@questions_router.put("/{question_id}", response_model=QuestionResponse)
def edit_question(
    question_id: uuid.UUID,
    payload: QuestionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QuestionResponse:
    return update_question(db, current_user, question_id, payload)


@questions_router.delete("/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_question(
    question_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    delete_question(db, current_user, question_id)
