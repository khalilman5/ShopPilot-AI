from . import CreativeError
import asyncio
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .advertisements import Shop, Token
from ..schemas.images import ImageRequest, ImageStatus, ImageTicket
from ..services.image_jobs import ImageJob


router = APIRouter(prefix="/api/creative/images", tags=["Creative Studio"])
bearer = HTTPBearer(auto_error=False)


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate(body: ImageRequest, request: Request, response: Response, token: Token,
                   owner: Shop) -> ImageTicket:
    jobs = request.app.state.image_jobs
    approved = await asyncio.to_thread(jobs.reviews.consume, owner, body, token)
    ticket = jobs.submit(approved)
    if ticket is None:
        raise CreativeError(429, "Image queue or temporary storage full. Retry later.")
    response.headers["Cache-Control"] = "no-store"
    return ticket


async def authorized_job(owner: Shop, job_id: UUID, request: Request,
                         auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> ImageJob:
    if auth is None:
        raise CreativeError(401, "Image token required.", headers={"WWW-Authenticate": "Bearer"})
    job = request.app.state.image_jobs.jobs.get(job_id)
    if (not job or job.owner != owner or
            not secrets.compare_digest(job.token.encode(), auth.credentials.encode())):
        raise CreativeError(404, "Image job not found or expired.")
    return job


Job = Annotated[ImageJob, Depends(authorized_job)]


@router.get("/{job_id}")
async def get_status(job: Job, response: Response) -> ImageStatus:
    response.headers["Cache-Control"] = "no-store"
    return job.state


@router.get("/{job_id}/image", response_class=Response,
            responses={200: {"content": {"image/png": {"schema": {"type": "string", "format": "binary"}}}}})
async def get_image(job: Job) -> Response:
    if job.state.status == "failed":
        raise CreativeError(job.state.error_status or 500, job.state.error)
    if job.content is None:
        raise CreativeError(409, "Image not ready.", headers={"Retry-After": "2"})
    return Response(job.content, media_type="image/png", headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'inline; filename="shoppilot_{job.state.job_id.hex}.png"',
    })
