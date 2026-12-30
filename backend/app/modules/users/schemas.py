import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target_role: str
    experience_level: str
    bio: str | None = None
    skill_progress: dict[str, int]


class UserProfileUpdate(BaseModel):
    target_role: str | None = Field(default=None, max_length=100)
    experience_level: str | None = Field(default=None, max_length=60)
    bio: str | None = Field(default=None, max_length=500)


class UserRewardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    xp: int
    level: str
    next_level: str | None = None
    next_level_xp: int | None = None
    current_streak: int
    longest_streak: int
    last_activity_date: date | None = None


class UserMeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    created_at: datetime
    profile: UserProfileResponse
    rewards: UserRewardResponse


class UserProgressResponse(BaseModel):
    xp: int
    level: str
    next_level: str | None
    next_level_xp: int | None
    level_progress_percent: int
    current_streak: int
    longest_streak: int
    assessments_completed: int = 0
    interviews_completed: int = 0
    skills: dict[str, int]


class AchievementResponse(BaseModel):
    code: str
    title: str
    description: str
    xp_bonus: int
    icon: str
    unlocked: bool
    unlocked_at: datetime | None = None
