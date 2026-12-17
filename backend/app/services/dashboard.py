"""Counts for the Dashboard and the duplicate-registration review list."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import DataSource, Record
from ..normalization import normalise_registration_no
from .cache import cached_for_records
from .filters import ATTENTION_STATUS_FIELDS, UNSPECIFIED, is_filled
from .records import record_summary

# Only the summary columns: loading whole records (with raw_data) is slow.
DASHBOARD_COLUMNS = (
    Record.registration_no, Record.title_description, Record.image_url, Record.source_sheet, Record.source_id,
    Record.status_data_check, Record.status_photographed, Record.status_antique, Record.status_storage,
)


def scope_conditions(source_id: int | None, source_sheet: str | None) -> list:
    conditions = []
    if source_id:
        conditions.append(Record.source_id == source_id)
    if source_sheet:
        conditions.append(Record.source_sheet == source_sheet)
    return conditions


def registration_keys(values) -> list[str | None]:
    """The comparable registration number of each value, or None for blanks and stand-ins.

    Stand-ins such as "ไม่มีเลข" are written on many unrelated objects, so they are never
    duplicates of each other; spacing and Thai digits do not make two numbers different.
    """
    seen: dict[str, str | None] = {}
    keys = []
    for value in values:
        if not value:
            keys.append(None)
            continue
        if value not in seen:
            seen[value] = normalise_registration_no(value)
        keys.append(seen[value])
    return keys


def dashboard_summary(session: Session, source_id: int | None, source_sheet: str | None) -> dict:
    records = session.execute(select(*DASHBOARD_COLUMNS).where(*scope_conditions(source_id, source_sheet))).all()
    keys = registration_keys(record.registration_no for record in records)
    registration_counts = Counter(key for key in keys if key)
    duplicate_registration_counts = {
        registration_no: count for registration_no, count in registration_counts.items() if count > 1
    }

    def counter(field: str) -> list[dict]:
        counts = Counter(getattr(record, field) or UNSPECIFIED for record in records)
        return [{"label": label, "count": count} for label, count in counts.most_common()]

    def status_of(record, field: str) -> str:
        return (getattr(record, field) or "").strip()

    def pending_count(field: str, completed_statuses: tuple[str, ...]) -> int:
        """Records whose status is written down and says the work is not done yet."""
        return sum(status_of(record, field) not in ("", *completed_statuses) for record in records)

    source_names = dict(session.execute(select(DataSource.id, DataSource.name)).all())
    source_counts = Counter(record.source_id for record in records)

    return {
        "total_records": len(records),
        # A real number only: stand-ins such as "ไม่มีเลข" fill the column but identify nothing.
        "with_registration_no": sum(bool(key) for key in keys),
        "with_description": sum(bool(record.title_description) for record in records),
        "with_image_url": sum(bool(record.image_url) for record in records),
        "duplicate_registration_groups": len(duplicate_registration_counts),
        "records_in_duplicate_registration_groups": sum(duplicate_registration_counts.values()),
        "follow_up": {
            attention: pending_count(column.key, completed_statuses)
            for attention, (column, completed_statuses) in ATTENTION_STATUS_FIELDS.items()
        },
        # Records with no status at all for each list: unknown, so not counted as work to do.
        "follow_up_unrecorded": {
            attention: sum(not status_of(record, column.key) for record in records)
            for attention, (column, _) in ATTENTION_STATUS_FIELDS.items()
        },
        "by_source": [
            {"id": source_id, "label": source_names.get(source_id, f"แหล่ง #{source_id}"), "count": count}
            for source_id, count in source_counts.most_common()
        ],
        "by_source_sheet": counter("source_sheet"),
        "by_data_check": counter("status_data_check"),
        "by_photo": counter("status_photographed"),
        "by_antique": counter("status_antique"),
        "by_storage": counter("status_storage"),
    }


def _duplicate_key_groups(session: Session, source_id: int | None, source_sheet: str | None) -> list[tuple]:
    """Registration numbers held by more than one record, largest groups first, with their record ids."""
    rows = session.execute(
        select(Record.id, Record.registration_no)
        .where(is_filled(Record.registration_no), *scope_conditions(source_id, source_sheet))
    ).all()
    ids_by_key: dict[str, list[int]] = {}
    for row, key in zip(rows, registration_keys(row.registration_no for row in rows), strict=True):
        if key:
            ids_by_key.setdefault(key, []).append(row.id)
    groups = [(key, tuple(ids)) for key, ids in ids_by_key.items() if len(ids) > 1]
    return sorted(groups, key=lambda group: (-len(group[1]), group[0]))


def duplicate_groups(
    session: Session, source_id: int | None, source_sheet: str | None, limit: int,
    offset: int = 0, q: str | None = None,
) -> dict:
    """Registration numbers shared by several records, for staff review, never for automatic merging."""
    groups = cached_for_records(
        session, f"duplicates:{source_id or ''}:{source_sheet or ''}",
        lambda: _duplicate_key_groups(session, source_id, source_sheet),
    )
    wanted = normalise_registration_no(q) or "".join((q or "").split()).upper()
    if wanted:
        groups = [group for group in groups if wanted in group[0]]
    page = groups[offset:offset + limit]
    wanted_ids = [record_id for _, ids in page for record_id in ids]
    records_by_id = {
        record.id: record
        for record in session.scalars(
            select(Record).options(selectinload(Record.source)).where(Record.id.in_(wanted_ids))
        ).all()
    } if wanted_ids else {}

    def place(record: Record) -> tuple:
        return (record.source.name if record.source else "", record.source_sheet or "", record.source_row_number or 0)

    return {
        "total_groups": len(groups),
        "offset": offset,
        "groups": [{
            "registration_no": key,
            "count": len(ids),
            "records": [
                record_summary(record)
                for record in sorted((records_by_id[i] for i in ids if i in records_by_id), key=place)
            ],
        } for key, ids in page],
    }
