"""Process-local draft capabilities. Only an explicit approval issues a one-use image grant."""
import hashlib
import secrets
import time
from dataclasses import dataclass, field, replace
from threading import Lock
from uuid import UUID, uuid4

from api.dependencies import ShopContext
from strategy.business_service import get_business_profile
from ..schemas.advertisements import Ad, Approval, Brief, Copy, Draft, Review, Revision
from copilot.schemas.shop_context import CopilotProfile as BusinessProfile, copilot_profile, saved_catalogue
from ..schemas.claimguard import ClaimGuardResponse
from ..schemas.images import ImageRequest
from .claimguard import analyze_text
from .advertisements import ANGLES, catalogue_matches, flagged, rewrite_claims
from .ollama import OllamaChat, OllamaError, OllamaSettings


class ReviewConflict(Exception):
    pass


class EvidenceRequired(Exception):
    pass


def shop_profile(shop: ShopContext) -> BusinessProfile:
    response = get_business_profile(db_path=shop.db_path, profile_id=shop.profile_id)
    if response.status != "ok" or response.state != "saved" or not response.profile:
        raise ReviewConflict
    return copilot_profile(response.profile.model_dump(), shop.profile_id, saved_catalogue(shop.db_path))


def fingerprint(profile: BusinessProfile) -> bytes:
    return hashlib.sha256(profile.model_dump_json().encode()).digest()


def prompt(brief: Brief, index: int) -> str:
    # Typography and branding are composited locally, never requested from diffusion.
    lights = {"playful": "bright, lively lighting", "professional": "clean studio lighting",
              "friendly": "soft warm lighting"}
    angles = ("front view", "three-quarter view", "slightly elevated view")
    return (f"Photorealistic product photograph. Main subject: {brief.product}. "
            f"Entire product centered in the middle half of the frame, {angles[index % 3]}, "
            f"{lights[brief.tone]}, plain seamless background, ample margins. "
            "Plain unbranded product, smooth blank surfaces, clean unmarked packaging. "
            "No text, logos, lettering, labels, invented brand names, monograms, watermarks, prices, offers, "
            "additional products or extra features.")


@dataclass(eq=False)
class Entry:
    owner: ShopContext
    profile: BusinessProfile
    snapshot: bytes
    brief: Brief
    text: str
    index: int
    batch: UUID
    language: str
    version: UUID
    editor: bytes = field(repr=False)
    expires: float
    analysis: ClaimGuardResponse | None
    grant: bytes | None = field(default=None, repr=False)
    deadline: float = 0


@dataclass(frozen=True)
class ApprovedImage:
    ad_id: UUID
    entry: Entry
    seed: int | None
    deadline: float


class AdReviews:
    def __init__(self):
        self.entries: dict[UUID, Entry] = {}
        self.lock = Lock()

    def register(self, owner: ShopContext, profile: BusinessProfile, brief: Brief,
                 ads: list[Ad]) -> list[Draft]:
        snapshot = fingerprint(profile)
        if fingerprint(shop_profile(owner)) != snapshot:
            raise ReviewConflict
        now = time.monotonic()
        drafts = []
        batch = uuid4()
        with self.lock:
            self.entries = {k: v for k, v in self.entries.items() if v.expires > now}
            for i, ad in enumerate(ads):
                if len(self.entries) >= 512:
                    self.entries.pop(next(iter(self.entries)))
                key, version, token = uuid4(), uuid4(), secrets.token_urlsafe(32)
                self.entries[key] = Entry(owner, profile, snapshot, brief, ad.text(), i, batch, ad.language, version,
                                          hashlib.sha256(token.encode()).digest(), now + 3600,
                                          ad.analysis)
                drafts.append(Draft(**ad.model_dump(), ad_id=key, version=version, review_token=token))
        return drafts

    def _get(self, owner: ShopContext, body: Revision, token: str, *, image=False) -> Entry:
        entry = self.entries.get(body.ad_id)
        if not entry or entry.owner != owner or entry.version != body.version:
            raise ReviewConflict
        expected = entry.grant if image else entry.editor
        if not expected or not secrets.compare_digest(expected, hashlib.sha256(token.encode()).digest()):
            raise ReviewConflict
        if entry.expires <= time.monotonic():
            raise ReviewConflict
        return entry

    def invalidate(self, owner: ShopContext, body: Revision, token: str):
        with self.lock:
            entry = self._get(owner, body, token)
            entry.analysis = None
            entry.grant = None

    def recheck(self, owner: ShopContext, body: Review, token: str):
        self.invalidate(owner, body, token)
        snapshot = fingerprint(shop_profile(owner))
        with self.lock:
            entry = self._get(owner, body, token)
            if entry.brief != body.brief or snapshot != entry.snapshot:
                raise ReviewConflict
            other_texts = [other.text for other in self.entries.values() if other is not entry
                           and other.batch == entry.batch and other.language == entry.language]
        ad = Copy(title=body.title, body=body.body, cta=body.cta)
        analysis = analyze_text(body.text)
        warning = None
        if flagged(analysis):
            try:
                client = OllamaChat(OllamaSettings.from_environment())
                passages = catalogue_matches(entry.profile, body.brief.product)
                ad, analysis, warning = rewrite_claims(
                    ad, analysis, client=client, profile=entry.profile, brief=entry.brief, passages=passages,
                    language=entry.language, angle=ANGLES[entry.index % entry.brief.count], other_texts=other_texts,
                )
            except OllamaError:
                pass  # Keep the original warning when model or product context is unavailable.
        snapshot = fingerprint(shop_profile(owner))
        with self.lock:
            entry = self._get(owner, body, token)
            if entry.brief != body.brief or snapshot != entry.snapshot:
                raise ReviewConflict
            updated = replace(entry, text=ad.text(), version=uuid4(), analysis=analysis, grant=None, deadline=0)
            self.entries[body.ad_id] = updated
            return {"version": updated.version, "analysis": analysis, "reformulated": ad.text() != body.text,
                    "quality_warning": warning, **ad.model_dump(include={"title", "body", "cta"})}

    def _verify(self, entry: Entry, body: Review, snapshot: bytes):
        if (entry.analysis is None or body.text != entry.text or body.brief != entry.brief
                or snapshot != entry.snapshot):
            entry.grant = None
            entry.analysis = None
            raise ReviewConflict
        return entry.analysis

    def approve(self, owner: ShopContext, body: Approval, token: str) -> str:
        snapshot = fingerprint(shop_profile(owner))
        with self.lock:
            entry = self._get(owner, body, token)
            analysis = self._verify(entry, body, snapshot)
            sensitive = analysis.human_validation_required or analysis.status != "no_claim_detected"
            if sensitive and body.evidence_confirmed_for != entry.version:
                raise EvidenceRequired
            grant = secrets.token_urlsafe(32)
            entry.grant = hashlib.sha256(grant.encode()).digest()
            entry.deadline = min(entry.expires, time.monotonic() + 900)
            return grant

    def consume(self, owner: ShopContext, body: ImageRequest, token: str) -> ApprovedImage:
        snapshot = fingerprint(shop_profile(owner))
        with self.lock:
            entry = self._get(owner, body, token, image=True)
            entry.grant = None
            self._verify(entry, body, snapshot)
            if time.monotonic() >= entry.deadline:
                raise ReviewConflict
            return ApprovedImage(body.ad_id, entry, body.seed, entry.deadline)

    def queued_prompt(self, image: ApprovedImage) -> str:
        entry = image.entry
        snapshot = fingerprint(shop_profile(entry.owner))
        with self.lock:
            if (self.entries.get(image.ad_id) is not entry or entry.analysis is None
                    or snapshot != entry.snapshot or time.monotonic() >= image.deadline):
                raise ReviewConflict
            return prompt(entry.brief, entry.index)
