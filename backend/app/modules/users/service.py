from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.assessments.models import Result
from app.modules.interviews.models import InterviewSession
from app.modules.users.models import Achievement, User, UserAchievement, UserProfile
from app.modules.users.schemas import (
    AchievementResponse,
    UserMeResponse,
    UserProfileResponse,
    UserProfileUpdate,
    UserProgressResponse,
    UserRewardResponse,
)

LEVEL_THRESHOLDS: list[tuple[str, int]] = [
    ("Beginner", 0),
    ("Explorer", 100),
    ("Challenger", 300),
    ("Skilled", 600),
    ("Interview Ready", 1000),
    ("Arena Champion", 1500),
]

DEFAULT_ACHIEVEMENTS = [
    {
        "code": "welcome_arena",
        "title": "Arena Initiate",
        "description": "Created your AI Interview Arena account and started your preparation journey.",
        "xp_bonus": 20,
        "icon": "sparkles",
    },
    {
        "code": "streak_3",
        "title": "Consistent Learner",
        "description": "Maintain a 3-day daily preparation streak.",
        "xp_bonus": 30,
        "icon": "flame",
    },
    {
        "code": "first_assessment",
        "title": "Exam Challenger",
        "description": "Complete your first timed Assessment Arena mock exam.",
        "xp_bonus": 50,
        "icon": "timer",
    },
    {
        "code": "first_interview",
        "title": "Mock Interviewer",
        "description": "Finish a full conversational AI Mock Interview session.",
        "xp_bonus": 100,
        "icon": "mic",
    },
]


def compute_level_details(xp: int) -> tuple[str, str | None, int | None, int]:
    """Return (current_level, next_level, next_level_xp, progress_percent)."""
    current_level = LEVEL_THRESHOLDS[0][0]
    current_threshold = 0
    next_level: str | None = None
    next_threshold: int | None = None

    for idx, (name, threshold) in enumerate(LEVEL_THRESHOLDS):
        if xp >= threshold:
            current_level = name
            current_threshold = threshold
            if idx + 1 < len(LEVEL_THRESHOLDS):
                next_level, next_threshold = LEVEL_THRESHOLDS[idx + 1]
            else:
                next_level, next_threshold = None, None

    if next_threshold is None:
        return current_level, None, None, 100

    span = next_threshold - current_threshold
    gained = xp - current_threshold
    percent = max(0, min(100, int((gained / span) * 100))) if span > 0 else 100
    return current_level, next_level, next_threshold, percent


def ensure_default_achievements(db: Session) -> list[Achievement]:
    """Seed baseline achievements idempotently."""
    existing = {a.code: a for a in db.scalars(select(Achievement)).all()}
    created = False
    for item in DEFAULT_ACHIEVEMENTS:
        if item["code"] not in existing:
            ach = Achievement(**item)
            db.add(ach)
            existing[item["code"]] = ach
            created = True
    if created:
        db.commit()
    return list(existing.values())


def build_user_me_response(user: User) -> UserMeResponse:
    level, next_level, next_xp, _ = compute_level_details(user.rewards.xp)
    return UserMeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        created_at=user.created_at,
        profile=UserProfileResponse.model_validate(user.profile),
        rewards=UserRewardResponse(
            xp=user.rewards.xp,
            level=level,
            next_level=next_level,
            next_level_xp=next_xp,
            current_streak=user.rewards.current_streak,
            longest_streak=user.rewards.longest_streak,
            last_activity_date=user.rewards.last_activity_date,
        ),
    )


def update_user_profile(db: Session, user: User, payload: UserProfileUpdate) -> UserProfile:
    profile = user.profile
    if payload.target_role is not None:
        profile.target_role = payload.target_role
    if payload.experience_level is not None:
        profile.experience_level = payload.experience_level
    if payload.bio is not None:
        profile.bio = payload.bio
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def get_user_progress(db: Session, user: User) -> UserProgressResponse:
    level, next_level, next_xp, pct = compute_level_details(user.rewards.xp)
    skills = user.profile.skill_progress or {}
    assessments_completed = (
        db.scalar(select(func.count(Result.id)).where(Result.user_id == user.id)) or 0
    )
    interviews_completed = (
        db.scalar(
            select(func.count(InterviewSession.id)).where(
                InterviewSession.user_id == user.id,
                InterviewSession.status == "completed",
            )
        )
        or 0
    )

    return UserProgressResponse(
        xp=user.rewards.xp,
        level=level,
        next_level=next_level,
        next_level_xp=next_xp,
        level_progress_percent=pct,
        current_streak=user.rewards.current_streak,
        longest_streak=user.rewards.longest_streak,
        assessments_completed=assessments_completed,
        interviews_completed=interviews_completed,
        skills=skills,
    )


def get_user_achievements(db: Session, user: User) -> list[AchievementResponse]:
    all_achievements = ensure_default_achievements(db)
    unlocked_rows = db.scalars(
        select(UserAchievement).where(UserAchievement.user_id == user.id)
    ).all()
    unlocked_map = {row.achievement_id: row.unlocked_at for row in unlocked_rows}

    return [
        AchievementResponse(
            code=ach.code,
            title=ach.title,
            description=ach.description,
            xp_bonus=ach.xp_bonus,
            icon=ach.icon,
            unlocked=ach.id in unlocked_map,
            unlocked_at=unlocked_map.get(ach.id),
        )
        for ach in all_achievements
    ]
