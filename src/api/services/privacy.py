"""Found-item photo privacy (M9).

Photos of *found* items can show identifying details (stickers, lock screens, names on ID
cards) that a genuine owner should have to describe, not copy. Public API responses therefore
never carry the original found photo. They carry a server-side blurred, downscaled JPEG
derivative instead — the blur is baked into the pixels, so removing a CSS filter or opening
the data URL directly reveals nothing more.

Who may see the original:
- the reporter who filed the found report (owner),
- staff (``is_admin == "true"``),
- a user whose claim on that found report has been approved,
- the owner of a lost report that has a pending/accepted CandidateMatch to that found report
  (they need the real photo to compare; matches are high-confidence or deliberately created).
The finder's account email is shown to staff only; claimants get only consented, claim-specific details.

Lost-report photos are published by their owner to help finders and are returned unchanged.

Real reports store images as data URLs in the database. ``frontend/public/illustrations`` holds
only homepage illustrations, which are public by design (see docs/PRIVACY.md).
"""
from __future__ import annotations

import base64
import hashlib
import io
from collections import OrderedDict
from threading import Lock
from typing import Optional

from PIL import Image, ImageFilter, ImageOps

from src.api import models

BLUR_PREFIX = "BLURRED_"  # kept for frontend compatibility (badge + styling)
MAX_SIDE = 320            # derivative is downscaled before blurring
BLUR_FRACTION = 0.06      # Gaussian radius as a fraction of the longer side (~19 px at 320)

_cache: "OrderedDict[str, Optional[str]]" = OrderedDict()
_cache_lock = Lock()
_CACHE_MAX = 512


def _load_bytes(ref: str) -> Optional[bytes]:
    from src.api.services.index_sync import image_roots_from_env, resolve_report_image
    data, _ = resolve_report_image(ref, image_roots_from_env())
    return data


def blur_image_bytes(data: bytes) -> bytes:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    radius = max(8.0, BLUR_FRACTION * max(img.size))
    img = img.filter(ImageFilter.GaussianBlur(radius))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=70)
    return out.getvalue()


def blurred_reference(ref: Optional[str]) -> Optional[str]:
    """``BLURRED_data:image/jpeg;base64,...`` of a blurred derivative, or None if undecodable.

    Never falls back to the original: if the image cannot be decoded, no image is returned.
    """
    if not ref:
        return None
    key = hashlib.sha256(ref.encode("utf-8", "ignore")).hexdigest()
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    result = None
    data = _load_bytes(ref)
    if data:
        try:
            result = BLUR_PREFIX + "data:image/jpeg;base64," + base64.b64encode(blur_image_bytes(data)).decode()
        except Exception:
            result = None
    with _cache_lock:
        _cache[key] = result
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)
    return result


MATCH_SHARING_STATUSES = ("pending", "accepted")


def viewer_match(report: models.Report, viewer: Optional[models.User], db=None) -> Optional[models.CandidateMatch]:
    """The candidate match linking one of ``viewer``'s lost reports to this found report, if any.

    Matches only exist for high-confidence auto-matches or matches created deliberately (staff /
    demo), so being "matched" is a much narrower group than "anyone who searched".
    """
    if report.report_type != "found" or viewer is None:
        return None
    if db is None:
        candidates = [m for m in report.found_matches if m.status in MATCH_SHARING_STATUSES]
    else:
        candidates = db.query(models.CandidateMatch).filter(
            models.CandidateMatch.found_report_id == report.report_id,
            models.CandidateMatch.status.in_(MATCH_SHARING_STATUSES)).all()
    for m in candidates:
        lost = m.lost_report
        if lost is not None and lost.user_id == viewer.id and lost.report_type == "lost":
            return m
    return None


def _has_approved_claim(report: models.Report, viewer: models.User, db=None) -> bool:
    claims = report.claims if db is None else db.query(models.Claim).filter(
        models.Claim.report_id == report.report_id).all()
    return any(c.claimer_user_id == viewer.id and c.status == "approved" for c in claims)


def can_view_original(report: models.Report, viewer: Optional[models.User], db=None) -> bool:
    if report.report_type != "found":
        return True
    if viewer is None:
        return False
    if viewer.is_admin == "true" or (report.user_id and report.user_id == viewer.id):
        return True
    # the owner of a lost report the system matched to this item compares against the real photo
    if viewer_match(report, viewer, db) is not None:
        return True
    return _has_approved_claim(report, viewer, db)


def finder_contact(report: models.Report, viewer: Optional[models.User], db=None) -> Optional[dict]:
    """The finder's ACCOUNT name/email, for university staff only.

    Claimants (and matched lost owners) never receive the finder's account details. They get only
    the contact details the finder explicitly chose to share, with consent, after accepting their
    claim: GET /claims/{id}/contact (models.ClaimContact, services/claim_flow.share_contact).
    A system match, a pending claim, an accepted claim without shared details, or a staff approval
    reveals nothing. Never sent to anonymous viewers, searchers, or back to the finder.
    """
    if report.report_type != "found" or viewer is None or not report.user_id or report.user_id == viewer.id:
        return None
    if viewer.is_admin != "true":
        return None
    finder = report.owner if db is None else db.query(models.User).filter(models.User.id == report.user_id).first()
    if finder is None or not finder.email:
        return None
    return {"email": finder.email, "name": finder.display_name}


def image_for_viewer(report: models.Report, viewer: Optional[models.User], db=None) -> tuple[Optional[str], bool]:
    """(image_reference to send, is_blurred)."""
    ref = report.image_reference
    if not ref:
        return None, False
    from src.api.config import settings
    if not settings.FOUND_PHOTO_BLUR:      # blurring switched off everywhere (config.FOUND_PHOTO_BLUR)
        return ref, False
    if can_view_original(report, viewer, db):
        return ref, False
    return blurred_reference(ref), True
