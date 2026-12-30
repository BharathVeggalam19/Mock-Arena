import re
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.assessments.models import AssessmentQuestion
from app.modules.questions.models import Question, QuestionBank, Topic
from app.modules.questions.schemas import QuestionCreate, QuestionResponse, QuestionUpdate, TopicCreate
from app.modules.users.models import User

DEFAULT_TOPICS = [
    ("Python & Backend", "Python language, FastAPI, async programming, and backend fundamentals."),
    ("Data Structures & Algorithms", "Arrays, trees, graphs, dynamic programming, and complexity."),
    ("SQL & Databases", "Relational modeling, joins, indexing, and query optimization."),
    ("Debugging & Output", "Code tracing, output prediction, and bug identification."),
    ("System Design", "Scalability, caching, databases, and distributed architecture."),
]


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "topic"


def ensure_default_topics(db: Session) -> list[Topic]:
    existing = {t.slug: t for t in db.scalars(select(Topic)).all()}
    created = False
    for name, desc in DEFAULT_TOPICS:
        slug = slugify(name)
        if slug not in existing:
            topic = Topic(name=name, slug=slug, description=desc)
            db.add(topic)
            existing[slug] = topic
            created = True
    if created:
        db.commit()
    return list(existing.values())


def get_or_create_default_bank(db: Session, user: User) -> QuestionBank:
    bank = db.scalar(
        select(QuestionBank).where(QuestionBank.user_id == user.id, QuestionBank.is_default.is_(True))
    )
    if not bank:
        bank = QuestionBank(
            user_id=user.id,
            name=f"{user.full_name}'s Question Bank",
            description="Personal curated interview question bank.",
            is_default=True,
        )
        db.add(bank)
        db.commit()
        db.refresh(bank)
    return bank


def list_topics(db: Session) -> list[Topic]:
    ensure_default_topics(db)
    return list(db.scalars(select(Topic).order_by(Topic.name.asc())).all())


def create_topic(db: Session, payload: TopicCreate) -> Topic:
    slug = slugify(payload.name)
    existing = db.scalar(select(Topic).where(or_(Topic.slug == slug, Topic.name == payload.name.strip())))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A topic with this name already exists.",
        )
    topic = Topic(name=payload.name.strip(), slug=slug, description=payload.description)
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def to_question_response(q: Question) -> QuestionResponse:
    return QuestionResponse(
        id=q.id,
        question_bank_id=q.question_bank_id,
        topic_id=q.topic_id,
        topic_name=q.topic.name if q.topic else None,
        created_by_user_id=q.created_by_user_id,
        question_type=q.question_type,
        difficulty=q.difficulty,
        title=q.title,
        prompt=q.prompt,
        code_snippet=q.code_snippet,
        options=q.options,
        correct_answer=q.correct_answer,
        explanation=q.explanation,
        marks=q.marks,
        estimated_time_seconds=q.estimated_time_seconds,
        coding_metadata=q.coding_metadata,
        source_type=q.source_type,
        source_metadata=q.source_metadata,
        created_at=q.created_at,
        updated_at=q.updated_at,
    )


def create_question(db: Session, user: User, payload: QuestionCreate) -> QuestionResponse:
    topic = db.scalar(select(Topic).where(Topic.id == payload.topic_id))
    if not topic:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")

    bank = get_or_create_default_bank(db, user)
    question = Question(
        question_bank_id=bank.id,
        topic_id=topic.id,
        created_by_user_id=user.id,
        question_type=payload.question_type,
        difficulty=payload.difficulty,
        title=payload.title.strip(),
        prompt=payload.prompt.strip(),
        code_snippet=payload.code_snippet,
        options=[opt.model_dump() for opt in payload.options] if payload.options else None,
        correct_answer=payload.correct_answer,
        explanation=payload.explanation,
        marks=payload.marks,
        coding_metadata=payload.coding_metadata,
        source_type="manual",
    )
    db.add(question)
    db.commit()
    db.refresh(question)
    question.topic = topic
    return to_question_response(question)


def list_questions(
    db: Session,
    user: User,
    topic_id: uuid.UUID | None = None,
    question_type: str | None = None,
    difficulty: str | None = None,
    search: str | None = None,
) -> list[QuestionResponse]:
    stmt = (
        select(Question)
        .options(joinedload(Question.topic))
        .where(Question.created_by_user_id == user.id)
        .order_by(Question.created_at.desc())
    )
    if topic_id:
        stmt = stmt.where(Question.topic_id == topic_id)
    if question_type:
        stmt = stmt.where(Question.question_type == question_type)
    if difficulty:
        stmt = stmt.where(Question.difficulty == difficulty)
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Question.title.ilike(term), Question.prompt.ilike(term)))

    questions = db.scalars(stmt).all()
    return [to_question_response(q) for q in questions]


def get_owned_question(db: Session, user: User, question_id: uuid.UUID) -> Question:
    question = db.scalar(
        select(Question).options(joinedload(Question.topic)).where(Question.id == question_id)
    )
    if not question:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found.")
    if question.created_by_user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this question.",
        )
    return question


def update_question(
    db: Session, user: User, question_id: uuid.UUID, payload: QuestionUpdate
) -> QuestionResponse:
    question = get_owned_question(db, user, question_id)

    if payload.topic_id is not None:
        topic = db.scalar(select(Topic).where(Topic.id == payload.topic_id))
        if not topic:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found.")
        question.topic_id = topic.id
        question.topic = topic

    if payload.question_type is not None:
        question.question_type = payload.question_type
    if payload.difficulty is not None:
        question.difficulty = payload.difficulty
    if payload.title is not None:
        question.title = payload.title.strip()
    if payload.prompt is not None:
        question.prompt = payload.prompt.strip()
    if payload.code_snippet is not None:
        question.code_snippet = payload.code_snippet
    if payload.options is not None:
        question.options = [opt.model_dump() for opt in payload.options]
    if payload.correct_answer is not None:
        question.correct_answer = payload.correct_answer
    if payload.explanation is not None:
        question.explanation = payload.explanation
    if payload.marks is not None:
        question.marks = payload.marks
    if payload.coding_metadata is not None:
        question.coding_metadata = payload.coding_metadata

    # Validate merged state
    QuestionCreate(
        topic_id=question.topic_id,
        question_type=question.question_type,  # type: ignore[arg-type]
        difficulty=question.difficulty,  # type: ignore[arg-type]
        title=question.title,
        prompt=question.prompt,
        code_snippet=question.code_snippet,
        options=question.options,  # type: ignore[arg-type]
        correct_answer=question.correct_answer,
        explanation=question.explanation,
        marks=question.marks,
    )

    db.add(question)
    db.commit()
    db.refresh(question)
    return to_question_response(question)


def delete_question(db: Session, user: User, question_id: uuid.UUID) -> None:
    question = get_owned_question(db, user, question_id)
    ref_count = (
        db.scalar(
            select(func.count(AssessmentQuestion.id)).where(
                AssessmentQuestion.question_id == question.id
            )
        )
        or 0
    )
    if ref_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete this question because it is referenced by {ref_count} "
                "existing assessment(s). Removing it would corrupt assessment totals."
            ),
        )
    db.delete(question)
    db.commit()
