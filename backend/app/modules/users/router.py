from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.users.models import User
from app.modules.users.schemas import (
    AchievementResponse,
    UserMeResponse,
    UserProfileResponse,
    UserProfileUpdate,
    UserProgressResponse,
)
from app.modules.users.service import (
    build_user_me_response,
    get_user_achievements,
    get_user_progress,
    update_user_profile,
)

router = APIRouter(prefix="/users", tags=["Users & Dashboard"])


@router.get("/me", response_model=UserMeResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    return build_user_me_response(current_user)


@router.patch("/me/profile", response_model=UserProfileResponse)
def patch_my_profile(
    payload: UserProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserProfileResponse:
    updated = update_user_profile(db, current_user, payload)
    return UserProfileResponse.model_validate(updated)


@router.get("/me/progress", response_model=UserProgressResponse)
def read_my_progress(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserProgressResponse:
    return get_user_progress(db, current_user)


@router.get("/me/achievements", response_model=list[AchievementResponse])
def read_my_achievements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AchievementResponse]:
    return get_user_achievements(db, current_user)
