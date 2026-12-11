"""Proposing, reporting and recording links between objects and storage locations.

Every row is either an *object row* (from an object register) or a *storage
row* (from a storage-room list):

- When an import profile gave the row's sheet a role, that role decides.
- Otherwise the older whole-source rule applies: a source with at least one
  row that has a location (shelf) value is a storage list, all of it.

Rows are linked only when their normalised registration numbers match, and
only staff decisions turn a proposal into a link. One looser rule: a storage
row numbered as a piece of a set ("99/11310/2565/19" or "99/53/2568(2)") is
proposed for the object row carrying the set's number ("99/11310/2565") when
no storage row has that exact number. These *piece pairs* are proposals too. Source rows are never merged
or edited. A registration number found in storage rows with different
locations is a *location conflict* for staff to resolve.
"""

import re
import unicodedata
from collections import Counter
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import DataSource, LocationMatchReview, Record, SourceSheetConfig
from ..normalization import (
    SHEET_LOCATION_KEY,
    clean_multiline_text,
    clean_text,
    normalise_header,
    normalise_registration_no,
)
from .audit import add_audit
from .cache import cached_for_records
from .records import record_summary

LOCATION_FIELD_ALIASES = ("สถานที่เก็บ", "ที่เก็บ", "ชั้นวาง", "ชั้น")
REGISTRATION_YEAR = re.compile(r"(?<!\d)(2[45]\d\d)(?!\d)")
# The first Buddhist-era year covered by the central register (บัญชีเดินทุ่ง).
REGISTER_START_YEAR = 2564
SHEET_LOCATION_LABEL = "ชื่อชีต"
# A piece of a set: the set's number (running number / Buddhist-era year) then
# "/n" or "(n)" with at most three digits, so "(2498)", an old year, is not a piece.
PIECE_NUMBER = re.compile(r"^(?P<base>\d+/[^/()]+/\d{4})(?:/\d{1,3}|\(\d{1,3}\))$")


def piece_base(key: str | None) -> str | None:
    """The set's registration key when ``key`` numbers one piece of it, else None."""
    match = PIECE_NUMBER.match(key or "")
    return match.group("base") if match else None


def keys_can_pair(object_key: str | None, location_key: str | None) -> bool:
    """Whether a review may link these keys: equal, or the storage row is a piece of the object's set."""
    return bool(object_key) and (object_key == location_key or object_key == piece_base(location_key))


def location_from_raw(raw_data: dict | None) -> dict | None:
    """The first non-empty location column in a source row, with its header.

    When the row has none but its sheet is itself a place (set by an import
    profile, e.g. "นอกชั้น"), that place is returned with field "ชื่อชีต".
    """
    raw_data = raw_data or {}
    for key, value in raw_data.items():
        if normalise_header(key) not in LOCATION_FIELD_ALIASES:
            continue
        location = clean_multiline_text(value)
        if location:
            return {"field": key, "value": location}
    sheet_location = clean_multiline_text(raw_data.get(SHEET_LOCATION_KEY))
    if sheet_location:
        return {"field": SHEET_LOCATION_LABEL, "value": sheet_location}
    return None


def record_location(record: Record) -> dict | None:
    """Return a location value stored in source raw data, with its header.

    Location is intentionally read from the source payload rather than copied
    onto the object record. This preserves the source evidence and supports
    several observations for one registration number.
    """
    return location_from_raw(record.raw_data)


def titles_conflict(object_title: str | None, location_title: str | None) -> bool:
    """Flag clearly different titles as a review aid, never as a rejection."""
    object_title = clean_text(object_title)
    location_title = clean_text(location_title)
    if not object_title or not location_title:
        return False
    left = re.sub(r"\s+", "", unicodedata.normalize("NFKC", object_title)).casefold()
    right = re.sub(r"\s+", "", unicodedata.normalize("NFKC", location_title)).casefold()
    return left not in right and right not in left


def registration_year_bucket(registration_no: str | None) -> str:
    """Group a registration by the Buddhist-era year it carries, if any."""
    years = REGISTRATION_YEAR.findall(registration_no or "")
    if not years:
        return "no_year"
    return "since_register" if int(years[-1]) >= REGISTER_START_YEAR else "before_register"


class LocationIndexRow(NamedTuple):
    id: int
    source_id: int
    source_sheet: str
    registration_no: str | None
    title_description: str | None
    location: dict | None
    key: str | None
    is_storage: bool


class LocationIndex(NamedTuple):
    rows: list[LocationIndexRow]
    # Sources that contain at least one storage row.
    storage_sources: frozenset[int]
    groups: dict[str, list[LocationIndexRow]]
    # Set number -> located storage rows numbered as its pieces, only for set
    # numbers that no located storage row carries exactly.
    pieces: dict[str, list[LocationIndexRow]]


def sheet_roles(session: Session) -> dict[tuple[int, str], str]:
    """Roles given to sheets by import profiles, keyed by (source_id, sheet name)."""
    return {
        (source_id, sheet_name): role
        for source_id, sheet_name, role in session.execute(
            select(SourceSheetConfig.source_id, SourceSheetConfig.sheet_name, SourceSheetConfig.role)
            .where(SourceSheetConfig.role.is_not(None))
        )
    }


def location_index(session: Session) -> LocationIndex:
    """Registration keys, locations and row roles for every record, cached.

    Reading every raw_data payload is the slow part of location matching, so it
    is done once per data version and shared by the review queue and the reports.
    """
    def build() -> LocationIndex:
        roles = sheet_roles(session)
        sources_with_roles = {source_id for source_id, _ in roles}
        raw_rows = [
            (row, location_from_raw(row.raw_data))
            for row in session.execute(select(
                Record.id, Record.source_id, Record.source_sheet, Record.registration_no,
                Record.title_description, Record.raw_data,
            ))
        ]
        # Older sources without sheet roles: one located row makes the whole source a storage list.
        legacy_storage_sources = {
            row.source_id for row, location in raw_rows if location and row.source_id not in sources_with_roles
        }

        def is_storage(source_id: int, sheet: str) -> bool:
            if source_id in sources_with_roles:
                return roles.get((source_id, sheet)) == "location"
            return source_id in legacy_storage_sources

        rows = [
            LocationIndexRow(
                row.id, row.source_id, row.source_sheet, row.registration_no, row.title_description,
                location, normalise_registration_no(row.registration_no), is_storage(row.source_id, row.source_sheet),
            )
            for row, location in raw_rows
        ]
        storage_sources = frozenset(row.source_id for row in rows if row.is_storage)
        groups: dict[str, list[LocationIndexRow]] = {}
        for row in rows:
            if row.key:
                groups.setdefault(row.key, []).append(row)
        exact = {key for key, group in groups.items() if any(row.is_storage and row.location for row in group)}
        pieces: dict[str, list[LocationIndexRow]] = {}
        for row in rows:
            base = piece_base(row.key) if row.is_storage and row.location else None
            if base and base not in exact:
                pieces.setdefault(base, []).append(row)
        return LocationIndex(rows, storage_sources, groups, pieces)

    return cached_for_records(session, "location_index", build)


def comparable_location(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def location_conflict_groups(index: LocationIndex) -> dict[str, list[LocationIndexRow]]:
    """Registration numbers recorded at more than one different storage location."""
    conflicts = {}
    for key, group in index.groups.items():
        located = [row for row in group if row.is_storage and row.location]
        places = {comparable_location(row.location["value"]) for row in located}
        if len(places) > 1:
            conflicts[key] = located
    return conflicts


def location_review_summary(review: LocationMatchReview, object_record: Record, location_record: Record) -> dict:
    return {
        "id": review.id,
        "decision": review.decision,
        "note": review.note,
        "reviewed_at": review.reviewed_at,
        "reviewed_by": review.reviewed_by,
        "object_record": record_summary(object_record),
        "location_record": {
            **record_summary(location_record),
            "location": record_location(location_record),
        },
    }


TITLE_FILTERS = ("match", "conflict")
KIND_FILTERS = ("exact", "piece")


def location_candidates(index: LocationIndex, key: str | None) -> tuple[list[LocationIndexRow], bool]:
    """Located storage rows an object row with ``key`` may be linked to, and whether they are pieces."""
    if not key:
        return [], False
    exact = [row for row in index.groups.get(key, []) if row.is_storage and row.location]
    if exact:
        return exact, False
    return list(index.pieces.get(key, [])), True


EVIDENCE_FILTERS = ("agree", "category", "no_title", "differ")
EVIDENCE_LABELS = {
    "agree": "ชื่อตรงกัน", "category": "ชื่อหมวดกว้าง", "no_title": "ไม่มีชื่อให้เทียบ", "differ": "ชื่อต่างกัน",
}
# Storage lists often name an object by its category ("เงินโบราณ") where the
# register describes it ("เงินท้อกน่าน ทรงกลม…"). Each entry is a category
# title and words, at least one of which the other title must contain, so
# "เงินโบราณ" softens the warning for a coin but not for "พระพิมพ์".
# Built from staff reviews (December 2026); add entries as reviews show them.
CATEGORY_TITLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("เงินโบราณ", ("เงิน", "พดด้วง", "เหรียญ", "กษาปณ์", "เบี้ย")),
    ("เงินท็อก", ("เงินท้อก", "เงินท็อก", "เงินท้อค", "เงินท็อค")),
    ("เงินทวารวดี", ("เงิน", "เหรียญ")),
    ("เงินพดด้วง", ("พดด้วง",)),
    ("เหรียญ", ("เหรียญ", "เงิน", "กษาปณ์")),
    ("เครื่องมือหิน", ("หิน",)),
    ("เครื่องมือหินขัด", ("หิน",)),
    ("เครื่องมือหินกะเทาะ", ("หิน",)),
    ("ตะกรัน", ("ตะกรัน", "แร่")),
    ("พระมารวิชัย", ("มารวิชัย",)),
    ("พระสมาธิ", ("สมาธิ",)),
    ("พระยืน", ("ยืน",)),
    ("พระทรงเครื่อง", ("ทรงเครื่อง",)),
    ("เศียรพระ", ("เศียร",)),
    ("เศียรเทวรูป", ("เศียร",)),
    ("เศียรบุคคล", ("เศียร",)),
)


def _comparable_title(title: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", title)).casefold()


_CATEGORY_WORDS = {
    _comparable_title(category): tuple(_comparable_title(word) for word in words)
    for category, words in CATEGORY_TITLES
}


def is_category_pair(object_title: str, location_title: str) -> bool:
    """One title is a listed category and the other contains one of its words."""
    left, right = _comparable_title(object_title), _comparable_title(location_title)
    for category, other in ((right, left), (left, right)):
        words = _CATEGORY_WORDS.get(category)
        if words and any(word in other for word in words):
            return True
    return False
# Most pairs one call may select for a bulk decision.
MAX_SELECTABLE_PAIRS = 10000


def title_evidence(object_title: str | None, location_title: str | None) -> str:
    """What the two titles say about a pair: agree, one is a category of the other, one is blank, or differ."""
    if not clean_text(object_title) or not clean_text(location_title):
        return "no_title"
    if not titles_conflict(object_title, location_title):
        return "agree"
    return "category" if is_category_pair(object_title, location_title) else "differ"


class PendingPair(NamedTuple):
    registration_no: str
    object_row: LocationIndexRow
    location_row: LocationIndexRow
    evidence: str
    piece: bool


def _pending_pairs(
    session: Session,
    source_id: int | None = None,
    location_source_id: int | None = None,
    title: str | None = None,
    q: str | None = None,
    kind: str | None = None,
    evidence: str | None = None,
) -> tuple[list[PendingPair], list[PendingPair]]:
    """Every unreviewed pair, and those passing the filters (see ``match_candidates``)."""
    index = location_index(session)
    reviewed_pairs = set(session.execute(
        select(LocationMatchReview.object_record_id, LocationMatchReview.location_record_id)
    ).tuples())
    pairs: list[PendingPair] = []

    def add(registration_no: str, object_rows: list, location_rows: list, piece: bool) -> None:
        for object_row in object_rows:
            for location_row in location_rows:
                if (object_row.id, location_row.id) not in reviewed_pairs:
                    pairs.append(PendingPair(
                        registration_no, object_row, location_row,
                        title_evidence(object_row.title_description, location_row.title_description), piece,
                    ))

    for registration_no, group in sorted(index.groups.items()):
        candidates = [row for row in group if row.source_id == source_id] if source_id else group
        location_rows = [row for row in candidates if row.is_storage and row.location]
        if location_rows:
            # A storage-list row with a blank shelf is still a storage row, never an object row.
            add(registration_no, [row for row in candidates if not row.is_storage], location_rows, False)
    for registration_no, piece_rows in sorted(index.pieces.items()):
        object_rows = [
            row for row in index.groups.get(registration_no, [])
            if not row.is_storage and (not source_id or row.source_id == source_id)
        ]
        add(registration_no, object_rows, [row for row in piece_rows if not source_id or row.source_id == source_id],
            True)

    query = re.sub(r"\s+", "", q or "").upper()
    filtered = [
        pair for pair in pairs
        if (not location_source_id or pair.location_row.source_id == location_source_id)
        and (title != "match" or pair.evidence != "differ")
        and (title != "conflict" or pair.evidence == "differ")
        and (not evidence or pair.evidence == evidence)
        and (kind != "exact" or not pair.piece)
        and (kind != "piece" or pair.piece)
        and (not query or query in pair.registration_no or query in (pair.location_row.key or ""))
    ]
    return pairs, filtered


def match_candidates(
    session: Session,
    source_id: int | None,
    limit: int,
    offset: int = 0,
    location_source_id: int | None = None,
    title: str | None = None,
    q: str | None = None,
    kind: str | None = None,
    evidence: str | None = None,
) -> dict:
    """Pairs with matching registration numbers that no one has reviewed yet.

    ``source_id`` keeps only rows of one source on both sides (older behaviour);
    ``location_source_id`` keeps pairs whose storage row comes from that source;
    ``title`` is "match" or "conflict" (older filter); ``evidence`` is "agree",
    "category" (one title is a listed category of the other, see ``CATEGORY_TITLES``),
    "no_title" (one side has no title, so only the number links them) or "differ";
    ``q`` matches part of the registration;
    ``kind`` is "exact" (same number) or "piece" (a piece of the object's set).
    ``counts`` describe every pending pair before these filters, so the
    page can show how many pairs each choice would give.
    """
    pairs, filtered = _pending_pairs(session, source_id, location_source_id, title, q, kind, evidence)
    by_source = Counter(pair.location_row.source_id for pair in pairs)
    names = dict(session.execute(select(DataSource.id, DataSource.name)).all()) if by_source else {}
    by_evidence = Counter(pair.evidence for pair in pairs)
    counts = {
        "all": len(pairs),
        "title_conflict": by_evidence["differ"],
        "piece": sum(pair.piece for pair in pairs),
        "by_evidence": {key: by_evidence[key] for key in EVIDENCE_FILTERS},
        "by_location_source": [
            {"source_id": source, "source_name": names.get(source), "count": count}
            for source, count in sorted(by_source.items(), key=lambda item: names.get(item[0]) or "")
        ],
    }

    shown = filtered[offset:offset + limit]
    record_ids = {row.id for pair in shown for row in (pair.object_row, pair.location_row)}
    records = {
        record.id: record
        for record in session.scalars(
            select(Record).where(Record.id.in_(record_ids)).options(selectinload(Record.source))
        )
    } if record_ids else {}
    items = [
        {
            "registration_no": pair.registration_no,
            "object_record": record_summary(records[pair.object_row.id]),
            "location_record": {
                **record_summary(records[pair.location_row.id]), "location": pair.location_row.location,
            },
            "title_conflict": pair.evidence == "differ",
            "evidence": pair.evidence,
            "piece": pair.piece,
            "requires_review": True,
        }
        for pair in shown
    ]
    return {
        "total": len(filtered),
        "offset": offset,
        "items": items,
        "counts": counts,
        "message": "รายการนี้เป็นเพียงข้อเสนอการจับคู่ ยังไม่เปลี่ยนข้อมูลตำแหน่งของวัตถุ",
    }


def candidate_pair_ids(
    session: Session,
    location_source_id: int | None = None,
    title: str | None = None,
    q: str | None = None,
    kind: str | None = None,
    evidence: str | None = None,
) -> dict:
    """Every pending pair passing the filters, as ids, so staff can select them all at once.

    Selecting is not deciding: each pair is still saved by a staff decision.
    """
    _, filtered = _pending_pairs(
        session, location_source_id=location_source_id, title=title, q=q, kind=kind, evidence=evidence,
    )
    return {
        "total": len(filtered),
        "limit": MAX_SELECTABLE_PAIRS,
        "pairs": [
            {"object_record_id": pair.object_row.id, "location_record_id": pair.location_row.id}
            for pair in filtered[:MAX_SELECTABLE_PAIRS]
        ],
    }


class ReviewError(ValueError):
    """A pair that cannot be reviewed; ``status_code`` suits an HTTP reply."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def record_review(
    session: Session, object_record_id: int, location_record_id: int, decision: str, note: str | None,
    actor: str,
) -> tuple[LocationMatchReview, Record, Record]:
    """Save one staff decision about a pair and audit it; the caller commits.

    Deciding again on the same pair updates the earlier decision.
    """
    object_record = session.get(Record, object_record_id)
    location_record = session.get(Record, location_record_id)
    if object_record is None or location_record is None:
        raise ReviewError(404, "ไม่พบระเบียนที่ใช้ตรวจการจับคู่")
    if not keys_can_pair(
        normalise_registration_no(object_record.registration_no),
        normalise_registration_no(location_record.registration_no),
    ):
        raise ReviewError(422, "เลขทะเบียนของสองระเบียนไม่ตรงกัน จึงไม่สามารถบันทึกผลการตรวจได้")
    if record_location(location_record) is None:
        raise ReviewError(422, "ระเบียนที่เลือกไม่มีข้อมูลตำแหน่งจากต้นทาง")

    review = session.scalar(select(LocationMatchReview).where(
        LocationMatchReview.object_record_id == object_record.id,
        LocationMatchReview.location_record_id == location_record.id,
    ))
    before = None
    if review is None:
        review = LocationMatchReview(object_record_id=object_record.id, location_record_id=location_record.id)
        session.add(review)
        session.flush()
    else:
        before = {"decision": review.decision, "note": review.note}
    review.decision = decision
    review.note = clean_multiline_text(note)
    review.reviewed_at = datetime.now()
    review.reviewed_by = actor
    session.flush()
    add_audit(session, "review_location_match", review.id, before, {
        "decision": review.decision,
        "note": review.note,
        "object_record_id": object_record.id,
        "location_record_id": location_record.id,
        "registration_no": object_record.registration_no,
    }, entity_type="location_match_review", actor=actor)
    return review, object_record, location_record


def _empty_source_summary(source_id: int, source_name: str | None) -> dict:
    return {
        "source_id": source_id,
        "source_name": source_name,
        "rows": 0, "missing_location": 0,
        "missing_registration": 0, "placeholder_registration": 0, "with_key": 0,
        "matched": 0, "unmatched": 0,
        "unmatched_by_year": {"before_register": 0, "since_register": 0, "no_year": 0},
        "duplicate_keys": 0, "duplicate_rows": 0,
        "pairs": 0, "title_conflict_pairs": 0, "approved": 0, "rejected": 0, "pending": 0,
        "location_conflict_keys": 0,
    }


def match_report(session: Session) -> dict:
    """Summarise how storage rows match object rows, per storage source.

    A storage row counts as "matched" when its normalised registration number
    also appears on at least one object row, or it is a piece proposed for the
    object row carrying its set's number. It is a measure of what *could* be
    linked, not of what staff have approved.
    """
    source_names = dict(session.execute(select(DataSource.id, DataSource.name)).all())
    index = location_index(session)

    object_rows_by_key: dict[str, list[LocationIndexRow]] = {}
    storage_rows = []
    object_total = 0
    for row in index.rows:
        if row.is_storage:
            storage_rows.append(row)
            continue
        object_total += 1
        if row.key:
            object_rows_by_key.setdefault(row.key, []).append(row)

    decisions = {
        (object_id, location_id): decision
        for object_id, location_id, decision in session.execute(select(
            LocationMatchReview.object_record_id, LocationMatchReview.location_record_id, LocationMatchReview.decision,
        ))
    }

    piece_rows = {row.id: base for base, rows in index.pieces.items() for row in rows}
    sources: dict[int, dict] = {}
    keys_by_source: dict[int, Counter] = {}
    matched_object_keys: set[str] = set()
    for row in storage_rows:
        summary = sources.get(row.source_id)
        if summary is None:
            summary = sources[row.source_id] = _empty_source_summary(row.source_id, source_names.get(row.source_id))
        summary["rows"] += 1
        if not row.location:
            summary["missing_location"] += 1
        if not clean_text(row.registration_no):
            summary["missing_registration"] += 1
            continue
        if not row.key:
            summary["placeholder_registration"] += 1
            continue
        summary["with_key"] += 1
        keys_by_source.setdefault(row.source_id, Counter())[row.key] += 1
        object_key = row.key
        objects = object_rows_by_key.get(object_key)
        if not objects and row.id in piece_rows:
            object_key = piece_rows[row.id]
            objects = object_rows_by_key.get(object_key)
        if not objects:
            summary["unmatched"] += 1
            summary["unmatched_by_year"][registration_year_bucket(row.key)] += 1
            continue
        summary["matched"] += 1
        if not row.location:
            # Registered object, but this row has no shelf to propose.
            continue
        matched_object_keys.add(object_key)
        for object_row in objects:
            summary["pairs"] += 1
            if titles_conflict(object_row.title_description, row.title_description):
                summary["title_conflict_pairs"] += 1
            summary[decisions.get((object_row.id, row.id), "pending")] += 1

    for source_id, counter in keys_by_source.items():
        duplicates = [count for count in counter.values() if count > 1]
        sources[source_id]["duplicate_keys"] = len(duplicates)
        sources[source_id]["duplicate_rows"] = sum(duplicates)

    conflicts = location_conflict_groups(index)
    for rows in conflicts.values():
        for source_id in {row.source_id for row in rows}:
            sources[source_id]["location_conflict_keys"] += 1

    return {
        "register_start_year": REGISTER_START_YEAR,
        "object_records": {
            "rows": object_total,
            "distinct_keys": len(object_rows_by_key),
            "keys_with_location": len(matched_object_keys),
        },
        "location_conflicts": len(conflicts),
        "location_sources": sorted(sources.values(), key=lambda item: item["source_name"] or ""),
        "message": "รายงานนี้นับจากเลขทะเบียนที่ตรงกันเท่านั้น ไม่ใช่ผลยืนยันว่าเป็นวัตถุชิ้นเดียวกัน",
    }


def location_conflicts(session: Session, limit: int) -> dict:
    """Registration numbers recorded at different storage locations, with every row."""
    conflicts = location_conflict_groups(location_index(session))
    shown = sorted(conflicts.items())[:limit]
    record_ids = {row.id for _, rows in shown for row in rows}
    records = {
        record.id: record
        for record in session.scalars(
            select(Record).where(Record.id.in_(record_ids)).options(selectinload(Record.source))
        )
    } if record_ids else {}
    return {
        "total": len(conflicts),
        "items": [
            {
                "registration_no": key,
                "rows": [{**record_summary(records[row.id]), "location": row.location} for row in rows],
            }
            for key, rows in shown
        ],
        "message": "เลขทะเบียนเดียวกันถูกบันทึกไว้หลายตำแหน่ง ต้องให้เจ้าหน้าที่ตรวจว่าวัตถุอยู่ที่ใดจริง",
    }


def recorded_reviews(session: Session, limit: int) -> dict:
    """Staff decisions already recorded, newest first."""
    reviews = session.scalars(
        select(LocationMatchReview).order_by(LocationMatchReview.reviewed_at.desc()).limit(limit)
    ).all()
    items = []
    for review in reviews:
        object_record = session.get(Record, review.object_record_id)
        location_record = session.get(Record, review.location_record_id)
        if object_record and location_record:
            items.append(location_review_summary(review, object_record, location_record))
    total = session.scalar(select(func.count()).select_from(LocationMatchReview)) or 0
    return {"total": total, "items": items}


def approved_locations(session: Session, record: Record) -> list[dict]:
    """Storage locations staff approved for this record, from either side of the link."""
    reviews = session.scalars(
        select(LocationMatchReview).where(
            LocationMatchReview.decision == "approved",
            or_(
                LocationMatchReview.object_record_id == record.id,
                LocationMatchReview.location_record_id == record.id,
            ),
        )
    ).all()
    locations = []
    for review in reviews:
        location_record = session.get(Record, review.location_record_id)
        if location_record is None:
            continue
        locations.append({
            "review_id": review.id,
            "note": review.note,
            "reviewed_at": review.reviewed_at,
            "location": record_location(location_record),
            "source": record_summary(location_record),
        })
    return locations
