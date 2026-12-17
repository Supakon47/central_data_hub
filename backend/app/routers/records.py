"""Browsing records: the Explorer list, its filters and the record detail page."""

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select

from ..config import PAGE_SIZE_DEFAULT, PAGE_SIZE_MAX
from ..dependencies import SessionDep
from ..models import Record, RecordImage
from ..normalization import normalise_registration_no
from ..record_images import image_summary
from ..services import filters
from ..services.cache import cached_for_records
from ..services.locations import approved_locations, record_location
from ..services.movements import BULK_MOVE_MAX
from ..services.placement import STATUSES, Placements
from ..services.records import record_summary

router = APIRouter(tags=["records"])


@router.get("/api/records")
def list_records(
    session: SessionDep,
    q: str | None = None,
    source_id: int | None = None,
    source_sheet: str | None = None,
    material: str | None = None,
    period: str | None = None,
    material_group: str | None = None,
    period_group: str | None = None,
    object_group: str | None = Query(default=None, max_length=32),
    status_data_check: str | None = None,
    status_photographed: str | None = None,
    status_antique: str | None = None,
    status_storage: str | None = None,
    registration_year: str | None = Query(default=None, pattern=r"^\d{4}$"),
    attention: str | None = Query(default=None, pattern="^(data_check|photographed|antique|storage)$"),
    has_description: bool | None = None,
    has_image: bool | None = None,
    placement: str | None = Query(default=None, pattern=f"^({'|'.join(STATUSES)})$"),
    room_id: int | None = None,
    movement: str | None = Query(default=None, max_length=32),
    position: str | None = Query(default=None, max_length=255),
    sort_by: str = Query(default="registration", pattern="^(images|registration|source)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=PAGE_SIZE_MAX),
    ids_only: bool = False,
) -> dict:
    """One page of records; with ``ids_only``, every matching id (up to the bulk-move limit) instead."""
    record_filters = filters.RecordFilters(
        q=q, source_id=source_id, source_sheet=source_sheet, material=material, period=period,
        material_group=material_group, period_group=period_group, object_group=object_group,
        status_data_check=status_data_check, status_photographed=status_photographed,
        status_antique=status_antique, status_storage=status_storage,
        registration_year=registration_year, attention=attention,
        has_description=has_description, has_image=has_image,
    )
    statement = filters.apply_record_filters(select(Record).join(Record.source), record_filters)
    # A missing number, or a stand-in such as "***" that would sort before every real one, goes last.
    stand_in_last = or_(Record.registration_no.is_(None), Record.registration_no.like("*%"))
    order_by = {
        "source": (Record.source_sheet, Record.source_row_number, Record.id),
        "registration": (stand_in_last, Record.registration_no, Record.id),
        # Records with a picture first, so the first page shows the objects themselves.
        "images": (filters.is_blank(Record.image_url), stand_in_last, Record.registration_no, Record.id),
    }[sort_by]
    placements = Placements(session)
    offset = (page - 1) * page_size
    position = (position or "").strip() or None
    by_placement = bool(placement or room_id or movement or position)
    if by_placement or ids_only:
        # Placement comes from reviews and storage lists, not columns, so filter the ordered ids here.
        if record_filters == filters.RecordFilters():
            # Sorting every record is the slow part, so the full order is reused until the data changes.
            ordered = cached_for_records(
                session, f"record_order:{sort_by}",
                lambda: tuple(session.scalars(select(Record.id).order_by(*order_by))),
            )
        else:
            ordered = session.scalars(statement.with_only_columns(Record.id).order_by(*order_by))
        ids = [
            record_id for record_id in ordered
            if not by_placement or placements.matches(record_id, placement, room_id, movement, position)
        ]
        total = len(ids)
        if ids_only:
            return {"ids": ids[:BULK_MOVE_MAX], "total": total, "limit": BULK_MOVE_MAX}
        page_ids = ids[offset:offset + page_size]
        by_id = {record.id: record for record in session.scalars(select(Record).where(Record.id.in_(page_ids)))}
        records = [by_id[record_id] for record_id in page_ids]
    else:
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        records = session.scalars(statement.order_by(*order_by).offset(offset).limit(page_size)).all()
    galleries = gallery_urls(session, [record.id for record in records])
    return {
        "items": [
            {
                **record_summary(record),
                "placement": placements.summary(record.id),
                "image_urls": galleries.get(record.id) or ([record.image_url] if record.image_url else []),
            }
            for record in records
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def gallery_urls(session, record_ids: list[int]) -> dict[int, list[str]]:
    """Each record's gallery pictures in order, for the records on one page."""
    galleries: dict[int, list[str]] = {}
    if record_ids:
        for record_id, url in session.execute(
            select(RecordImage.record_id, RecordImage.image_url)
            .where(RecordImage.record_id.in_(record_ids))
            .order_by(RecordImage.record_id, RecordImage.position, RecordImage.id)
        ):
            galleries.setdefault(record_id, []).append(url)
    return galleries


@router.get("/api/placement-options")
def placement_options(session: SessionDep) -> dict:
    """Rooms and placement statuses with how many records each would show."""
    return Placements(session).options(session.scalars(select(Record.id)))


@router.get("/api/filter-options")
def filter_options(session: SessionDep) -> dict:
    return cached_for_records(session, "filter_options", lambda: filters.filter_options(session))


@router.get("/api/records/{record_id}")
def get_record(record_id: int, session: SessionDep) -> dict:
    record = session.get(Record, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="ไม่พบระเบียน")
    duplicates = []
    # A stand-in such as "ไม่มีเลข" is shared by unrelated objects, so it suggests no duplicates.
    if normalise_registration_no(record.registration_no):
        duplicates = session.scalars(select(Record).where(
            Record.registration_no == record.registration_no,
            Record.id != record.id,
        ).limit(20)).all()
    return {
        **record_summary(record),
        "dimensions_text": record.dimensions_text,
        "provenance": record.provenance,
        "image_url": record.image_url,
        "source_url": record.source_url,
        "source_row_number": record.source_row_number,
        "raw_data": record.raw_data,
        "images": [image_summary(image) for image in record.images],
        "duplicate_candidates": [record_summary(candidate) for candidate in duplicates],
        # The record's own storage location when its source is a storage-room list.
        "location": record_location(record),
        "linked_locations": approved_locations(session, record),
        "placement": Placements(session).summary(record.id),
    }
