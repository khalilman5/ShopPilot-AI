from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..schemas.business import BusinessProfile, ProfileInput
from ..services.profiles import ProfileService

router = APIRouter(prefix="/api/business/profile", tags=["Business profiles"])


def get_service(request: Request) -> ProfileService:
    return ProfileService(request.app.state.database_path)


Profiles = Annotated[ProfileService, Depends(get_service)]


def require_profile(profile: BusinessProfile | None) -> BusinessProfile:
    if profile is None:
        raise HTTPException(status_code=404, detail="Business profile not found.")
    return profile


@router.post("", status_code=status.HTTP_201_CREATED)
def create_profile(profile: ProfileInput, profiles: Profiles) -> BusinessProfile:
    return profiles.create(profile)


@router.get("/{profile_id}")
def read_profile(profile_id: UUID, profiles: Profiles) -> BusinessProfile:
    return require_profile(profiles.get(profile_id))


@router.put("/{profile_id}")
def update_profile(
    profile_id: UUID, profile: ProfileInput, profiles: Profiles
) -> BusinessProfile:
    return require_profile(profiles.update(profile_id, profile))
