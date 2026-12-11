"""Reviewing links between object records and storage-location records."""


from fastapi import APIRouter, HTTPException, Query

from ..dependencies import ReviewerDep, SessionDep
from ..models import LocationMatchReview
from ..schemas import LocationMatchBulkReview, LocationMatchReviewMutation
from ..services import locations
from ..services.audit import add_audit

router = APIRouter(tags=["location matching"])


@router.get("/api/location-match-candidates")
def list_location_match_candidates(
    session: SessionDep,
    source_id: int | None = None,
    location_source_id: int | None = None,
    title: str | None = Query(default=None, pattern="^(match|conflict)$"),
    q: str | None = Query(default=None, max_length=100),
    kind: str | None = Query(default=None, pattern="^(exact|piece)$"),
    evidence: str | None = Query(default=None, pattern="^(agree|category|no_title|differ)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    """Find reviewable links; this endpoint never creates a relationship."""
    return locations.match_candidates(
        session, source_id, limit, offset=offset, location_source_id=location_source_id, title=title, q=q,
        kind=kind, evidence=evidence,
    )


@router.get("/api/admin/location-match-candidates/pairs")
def list_location_match_candidate_pairs(
    session: SessionDep,
    _: ReviewerDep,
    location_source_id: int | None = None,
    title: str | None = Query(default=None, pattern="^(match|conflict)$"),
    q: str | None = Query(default=None, max_length=100),
    kind: str | None = Query(default=None, pattern="^(exact|piece)$"),
    evidence: str | None = Query(default=None, pattern="^(agree|category|no_title|differ)$"),
) -> dict:
    """Ids of every pending pair passing the filters, for selecting them all; decides nothing."""
    return locations.candidate_pair_ids(
        session, location_source_id=location_source_id, title=title, q=q, kind=kind, evidence=evidence,
    )


@router.get("/api/location-match-report")
def location_match_report(session: SessionDep) -> dict:
    """Summarise how storage-location rows match object rows; read-only."""
    return locations.match_report(session)


@router.get("/api/location-conflicts")
def list_location_conflicts(session: SessionDep, limit: int = Query(default=100, ge=1, le=500)) -> dict:
    """Registration numbers recorded at more than one different storage location."""
    return locations.location_conflicts(session, limit)


@router.get("/api/location-match-reviews")
def list_location_match_reviews(session: SessionDep, limit: int = Query(default=200, ge=1, le=1000)) -> dict:
    """Staff decisions already recorded, newest first."""
    return locations.recorded_reviews(session, limit)


@router.post("/api/admin/location-match-reviews")
def review_location_match(payload: LocationMatchReviewMutation, session: SessionDep, user: ReviewerDep) -> dict:
    """Approve or reject one proposed relationship without merging source rows."""
    try:
        review, object_record, location_record = locations.record_review(
            session, payload.object_record_id, payload.location_record_id, payload.decision, payload.note,
            actor=user.username,
        )
    except locations.ReviewError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    session.commit()
    return locations.location_review_summary(review, object_record, location_record)


@router.post("/api/admin/location-match-reviews/bulk")
def review_location_matches(payload: LocationMatchBulkReview, session: SessionDep, user: ReviewerDep) -> dict:
    """Record one decision for many pairs at once; each pair is checked and audited on its own.

    Pairs that cannot be reviewed are listed with the reason; the rest are saved.
    """
    saved, refused = 0, []
    for pair in payload.pairs:
        try:
            # record_review checks the pair before writing, so a refused pair leaves nothing behind.
            locations.record_review(
                session, pair.object_record_id, pair.location_record_id, payload.decision, payload.note,
                actor=user.username,
            )
            saved += 1
        except locations.ReviewError as error:
            refused.append({
                "object_record_id": pair.object_record_id,
                "location_record_id": pair.location_record_id,
                "reason": str(error),
            })
    session.commit()
    return {"decision": payload.decision, "saved": saved, "refused": refused}


@router.delete("/api/admin/location-match-reviews/{review_id}")
def undo_location_match_review(review_id: int, session: SessionDep, user: ReviewerDep) -> dict:
    """Withdraw a recorded decision so the pair returns to the review queue.

    Only the review row is removed; both source records stay untouched and the
    withdrawn decision is kept in the audit log.
    """
    review = session.get(LocationMatchReview, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="ไม่พบผลตรวจการเชื่อมตำแหน่งนี้")
    before = {
        "decision": review.decision,
        "note": review.note,
        "object_record_id": review.object_record_id,
        "location_record_id": review.location_record_id,
        "reviewed_at": review.reviewed_at.isoformat() if review.reviewed_at else None,
    }
    session.delete(review)
    add_audit(
        session, "undo_location_match", review_id, before, None,
        entity_type="location_match_review", actor=user.username,
    )
    session.commit()
    return {"id": review_id, "message": "ยกเลิกผลตรวจแล้ว คู่นี้กลับไปอยู่ในรายการรอตรวจ"}
