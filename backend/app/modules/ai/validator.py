from difflib import SequenceMatcher
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai.schemas import GeneratedQuestionPreview, LLMGeneratedQuestion, ValidationStatus
from app.modules.questions.models import Question

SIMILARITY_THRESHOLD = 0.82
OPTION_MENTION_RE = re.compile(r"\boption\s+([a-d])\s+is\s+(correct|the\s+answer)\b", re.IGNORECASE)


def normalize_for_similarity(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()


def similarity_ratio(a: str, b: str) -> float:
    na = normalize_for_similarity(a)
    nb = normalize_for_similarity(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def validate_single_question(
    item: LLMGeneratedQuestion,
    *,
    topic_id: uuid.UUID,
    topic_name: str,
    existing_questions: list[tuple[str, str]],
    batch_seen_prompts: list[tuple[str, str]],
    temp_id: str,
) -> GeneratedQuestionPreview:
    """Independently validate an LLM-generated question without trusting its correctness."""
    hard_errors: list[str] = []
    warnings: list[str] = []
    duplicate_of_id: str | None = None

    title = item.title.strip()
    prompt = item.prompt.strip()
    explanation = (item.explanation or "").strip()

    if len(title) < 3:
        hard_errors.append("Title is too short or missing.")
    if len(prompt) < 12:
        hard_errors.append("Question prompt is too short or ambiguous.")
    elif len(prompt) < 25:
        warnings.append("Prompt is brief; verify it is not ambiguous.")

    marks = max(1, min(20, int(item.marks or 1)))
    est_time = max(15, min(3600, int(item.estimated_time_seconds or 120)))

    # Type-specific validation
    if item.question_type == "mcq":
        if not item.options or len(item.options) < 2:
            hard_errors.append("MCQ must include at least 2 options.")
        else:
            opt_ids = {o.id for o in item.options}
            opt_texts = [normalize_for_similarity(o.text) for o in item.options]
            if len(set(opt_texts)) != len(opt_texts):
                warnings.append("MCQ contains duplicate or near-duplicate option texts.")
            selected_id = str(item.correct_answer.get("option_id", "")).strip()
            if selected_id not in opt_ids:
                hard_errors.append("MCQ correct_answer.option_id does not match any option.")
            elif explanation:
                match = OPTION_MENTION_RE.search(explanation)
                if match and match.group(1).lower() != selected_id.lower():
                    warnings.append(
                        f"Explanation mentions Option {match.group(1).upper()}, "
                        f"which conflicts with correct_answer.option_id '{selected_id}'."
                    )

    elif item.question_type == "output_prediction":
        if not (item.code_snippet or "").strip():
            warnings.append("Output prediction question is missing code_snippet.")
        if not str(item.correct_answer.get("expected_output", "")).strip():
            hard_errors.append("Output prediction must specify correct_answer.expected_output.")

    elif item.question_type == "debugging":
        if not (item.code_snippet or "").strip():
            warnings.append("Debugging question is missing buggy code_snippet.")
        if not str(item.correct_answer.get("expected_answer", "")).strip():
            hard_errors.append("Debugging question must specify correct_answer.expected_answer.")

    elif item.question_type == "coding":
        expected = str(item.correct_answer.get("expected_answer", "")).strip()
        test_cases = item.correct_answer.get("test_cases")
        if not expected:
            hard_errors.append("Coding question must specify correct_answer.expected_answer.")
        if not isinstance(test_cases, list) or len(test_cases) == 0:
            warnings.append("Coding question has no structured test_cases; review before use.")

    # Explanation check
    if len(explanation) < 15:
        warnings.append("Explanation is missing or too brief for learner review.")

    # Duplicate / high-similarity detection against Question Bank
    for qid, existing_prompt in existing_questions:
        ratio = similarity_ratio(prompt, existing_prompt)
        if ratio >= 0.95:
            hard_errors.append("Exact or near-exact duplicate of an existing Question Bank item.")
            duplicate_of_id = qid
            break
        if ratio >= SIMILARITY_THRESHOLD:
            warnings.append(
                f"High similarity ({int(ratio * 100)}%) to existing Question Bank item."
            )
            duplicate_of_id = qid
            break

    # Duplicate detection within current generated batch
    if duplicate_of_id is None:
        for other_id, other_prompt in batch_seen_prompts:
            ratio = similarity_ratio(prompt, other_prompt)
            if ratio >= SIMILARITY_THRESHOLD:
                warnings.append(
                    f"High similarity ({int(ratio * 100)}%) to another question in this batch."
                )
                duplicate_of_id = other_id
                break

    batch_seen_prompts.append((temp_id, prompt))

    status_val: ValidationStatus
    if hard_errors:
        status_val = "rejected"
    elif warnings:
        status_val = "needs_review"
    else:
        status_val = "valid"

    return GeneratedQuestionPreview(
        temp_id=temp_id,
        topic_id=topic_id,
        topic_name=topic_name,
        title=title or "Untitled Question",
        prompt=prompt,
        question_type=item.question_type,
        difficulty=item.difficulty,
        code_snippet=item.code_snippet,
        options=item.options,
        correct_answer=item.correct_answer,
        explanation=explanation or None,
        marks=marks,
        estimated_time_seconds=est_time,
        validation_status=status_val,
        validation_issues=[*hard_errors, *warnings],
        duplicate_of_id=duplicate_of_id,
    )


def validate_generated_batch(
    db: Session,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
    topic_name: str,
    raw_questions: list[LLMGeneratedQuestion],
) -> list[GeneratedQuestionPreview]:
    existing_rows = db.execute(
        select(Question.id, Question.prompt).where(Question.created_by_user_id == user_id)
    ).all()
    existing_questions = [(str(row[0]), row[1]) for row in existing_rows]

    batch_seen: list[tuple[str, str]] = []
    previews: list[GeneratedQuestionPreview] = []
    for idx, q in enumerate(raw_questions):
        temp_id = f"q-{idx + 1}-{uuid.uuid4().hex[:6]}"
        previews.append(
            validate_single_question(
                q,
                topic_id=topic_id,
                topic_name=topic_name,
                existing_questions=existing_questions,
                batch_seen_prompts=batch_seen,
                temp_id=temp_id,
            )
        )
    return previews
