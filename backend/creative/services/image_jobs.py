"""Short-lived image jobs owned by one FastAPI application event loop."""
import asyncio
import logging
import secrets
from api.dependencies import ShopContext
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from ..schemas.images import ImageStatus, ImageTicket
from .ad_reviews import AdReviews, ApprovedImage, ReviewConflict
from .comfyui import ComfyUIClient, ComfyUIError


@dataclass
class ImageJob:
    owner: ShopContext
    token: str = field(repr=False)
    state: ImageStatus
    content: bytes | None = field(default=None, repr=False)


class ImageJobs:
    max_pending = 4
    max_stored = 24
    retention = 15 * 60

    def __init__(self):
        self.reviews = AdReviews()
        self.client = ComfyUIClient()
        self.jobs: dict[UUID, ImageJob] = {}
        self.tasks: set[asyncio.Task] = set()
        self.cleanup: dict[UUID, asyncio.TimerHandle] = {}
        self.slot = asyncio.Semaphore(1)

    def submit(self, body: ApprovedImage) -> ImageTicket | None:
        if len(self.tasks) >= self.max_pending or len(self.jobs) >= self.max_stored:
            return None
        key = uuid4()
        job = ImageJob(body.entry.owner, secrets.token_urlsafe(32), ImageStatus(job_id=key, status="queued"))
        self.jobs[key] = job
        task = asyncio.create_task(self._run(job, body))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return ImageTicket(job_id=key, access_token=job.token)

    async def _run(self, job: ImageJob, body: ApprovedImage):
        key = job.state.job_id
        try:
            async with self.slot:
                job.state.status = "running"
                prompt = await asyncio.to_thread(self.reviews.queued_prompt, body)
                image = await self.client.generate(prompt, seed=body.seed,
                                                   prefix=f"shoppilot_{key.hex}")
                if len(image.content) > 12 * 1024 * 1024:
                    raise ComfyUIError(502, "Image exceeds storage limit.")
                job.content = image.content
                job.state = ImageStatus(job_id=key, status="ready", seed=image.seed)
        except ReviewConflict:
            job.state = ImageStatus(job_id=key, status="failed", error_status=409,
                                    error="Approval expired or context changed.")
        except ComfyUIError as exc:
            job.state = ImageStatus(job_id=key, status="failed", error_status=exc.status,
                                    error=str(exc))
        except Exception:
            logging.getLogger(__name__).exception("Image job %s failed", key)
            job.state = ImageStatus(job_id=key, status="failed", error_status=500,
                                    error="Image generation failed.")
        self.cleanup[key] = asyncio.get_running_loop().call_later(self.retention, self._expire, key)

    def _expire(self, key: UUID):
        self.jobs.pop(key, None)
        self.cleanup.pop(key, None)

    async def close(self):
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for handle in self.cleanup.values():
            handle.cancel()
        self.cleanup.clear()
        self.jobs.clear()
