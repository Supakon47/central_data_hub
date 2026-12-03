"""Recording where objects move, and reading their movement history.

The list of statuses is expected to change as the workplace settles its
process: add or rename one in ``MOVEMENT_STATUSES`` and the API, the form and
the Explorer filter follow. Stored entries keep their status key, so an entry
whose key is later removed still shows (with the key as its label).

A move is attached to one record, its *anchor*: for a register row that staff
linked to exactly one storage row, the storage row (which has the position);
otherwise the record itself. History is read across a record and the records
staff linked to it, so it shows on both pages.
"""

from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import DataSource, LocationMatchReview, ObjectMovement, Record
from ..normalization import clean_multiline_text, clean_text
from .audit import add_audit
from .locations import comparable_location, location_index, record_location

# key: (label, fields the form must fill). "room" means a storage room and position.
MOVEMENT_STATUSES: dict[str, tuple[str, tuple[str, ...]]] = {
    "in_storage": ("อยู่ในคลัง", ("room",)),
    "exhibition": ("จัดแสดง", ("place_text",)),
    "conservation": ("ส่งซ่อม / อนุรักษ์", ("place_text",)),
    "loan": ("ให้ยืม", ("place_text", "due_date")),
    "missing": ("สูญหาย / ไม่พบ", ()),
}
PLACE_TEXT_LABELS = {
    "exhibition": "สถานที่หรือนิทรรศการ",
    "conservation": "หน่วยงานที่รับไป",
    "loan": "ผู้ยืม",
}
RECENT_DAYS = 30
# Most records one bulk move may cover; larger groups are recorded in parts.
BULK_MOVE_MAX = 500


def status_label(status: str) -> str:
    return MOVEMENT_STATUSES.get(status, (status, ()))[0]


def status_options() -> list[dict]:
    return [
        {"value": key, "label": label, "requires": list(requires), "place_text_label": PLACE_TEXT_LABELS.get(key)}
        for key, (label, requires) in MOVEMENT_STATUSES.items()
    ]


class MovementError(ValueError):
    """A move that cannot be saved; ``status_code`` suits an HTTP reply."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def linked_record_ids(session: Session, record_id: int) -> set[int]:
    """The record and every record staff approved as the same object (either side)."""
    ids = {record_id}
    for object_id, location_id in session.execute(
        select(LocationMatchReview.object_record_id, LocationMatchReview.location_record_id).where(
            LocationMatchReview.decision == "approved",
            or_(LocationMatchReview.object_record_id == record_id, LocationMatchReview.location_record_id == record_id),
        )
    ):
        ids.update((object_id, location_id))
    return ids


def anchor_record(session: Session, record: Record) -> Record:
    """The record a new move is attached to (see module docstring)."""
    approved = session.scalars(
        select(LocationMatchReview.location_record_id).where(
            LocationMatchReview.decision == "approved", LocationMatchReview.object_record_id == record.id,
        )
    ).all()
    if len(set(approved)) == 1:
        return session.get(Record, approved[0]) or record
    return record


def storage_rooms(session: Session) -> dict[int, str]:
    """Storage rooms (storage-room lists) by source id."""
    ids = location_index(session).storage_sources
    return dict(session.execute(select(DataSource.id, DataSource.name).where(DataSource.id.in_(ids))).all())


def known_positions(session: Session, room_id: int) -> list[str]:
    """Positions already used in one room, from its list and from recorded moves."""
    positions = {
        row.location["value"] for row in location_index(session).rows
        if row.source_id == room_id and row.is_storage and row.location
    }
    positions.update(p for p in session.scalars(select(ObjectMovement.position).where(
        ObjectMovement.room_id == room_id, ObjectMovement.position.is_not(None),
    )) if p)
    return sorted(positions)


def _ordered(movements):
    return sorted(movements, key=lambda move: (move.moved_at, move.recorded_at, move.id))


def movement_summary(move: ObjectMovement, rooms: dict[int, str]) -> dict:
    overdue = bool(
        move.status == "loan" and move.due_date and move.due_date < date.today() and move.cancelled_at is None
    )
    return {
        "id": move.id,
        "record_id": move.record_id,
        "registration_no": move.registration_no,
        "status": move.status,
        "label": status_label(move.status),
        "room_id": move.room_id,
        "room": rooms.get(move.room_id, move.room_name) if move.room_id else move.room_name,
        "position": move.position,
        "place_text": move.place_text,
        "due_date": move.due_date,
        "overdue": overdue,
        "moved_at": move.moved_at,
        "note": move.note,
        "document_ref": move.document_ref,
        "recorded_by": move.recorded_by,
        "recorded_at": move.recorded_at,
        "cancelled": move.cancelled_at is not None,
        "cancelled_at": move.cancelled_at,
        "cancelled_by": move.cancelled_by,
        "cancel_reason": move.cancel_reason,
    }


def _naive_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes and PostgreSQL aware ones; compare both as naive UTC.
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def movement_history(session: Session, record: Record) -> dict:
    """Every move of this object, oldest first, with the current one and a source check."""
    ids = linked_record_ids(session, record.id)
    moves = _ordered(session.scalars(select(ObjectMovement).where(ObjectMovement.record_id.in_(ids))).all())
    rooms = dict(session.execute(select(DataSource.id, DataSource.name)).all())
    active = [move for move in moves if move.cancelled_at is None]
    latest = active[-1] if active else None
    anchor = anchor_record(session, record)
    # A storage list re-imported after the last move, with a different position, needs a look.
    source_differs = False
    if latest is not None and latest.status == "in_storage" and latest.record_id == anchor.id:
        listed = record_location(anchor)
        changed_after = bool(anchor.updated_at and _naive_utc(anchor.updated_at) > _naive_utc(latest.recorded_at))
        source_differs = bool(
            listed and changed_after and (
                anchor.source_id != latest.room_id
                or comparable_location(listed["value"]) != comparable_location(latest.position or "")
            )
        )
    return {
        "anchor_record_id": anchor.id,
        "current": movement_summary(latest, rooms) if latest else None,
        "items": [movement_summary(move, rooms) for move in moves],
        "source_differs": source_differs,
    }


def record_movement(session: Session, record: Record, values: dict, actor: str) -> ObjectMovement:
    """Validate and save one move, attached to the record's anchor; the caller commits."""
    return _save_move(session, record, anchor_record(session, record), _checked(session, values), actor)


def record_movements(session: Session, records: list[Record], values: dict, actor: str) -> list[ObjectMovement]:
    """Save the same move for several objects at once (a whole shelf, a group sent to an exhibition).

    Records that are the same object (a register row and its linked storage row)
    share an anchor, so each object gets one entry. The caller commits.
    """
    fields = _checked(session, values)
    moves, anchors = [], set()
    for record in records:
        anchor = anchor_record(session, record)
        if anchor.id in anchors:
            continue
        anchors.add(anchor.id)
        moves.append(_save_move(session, record, anchor, fields, actor))
    return moves


def position_matches(position: str | None, query: str) -> bool:
    """Whether a position is the one asked for or inside it: "C1-1" matches "C1-1/7.2", not "C1-10"."""
    have, want = comparable_location(position or ""), comparable_location(query)
    if not want or not have.startswith(want):
        return False
    return len(have) == len(want) or not have[len(want)].isalnum() or not want[-1].isalnum()


def _checked(session: Session, values: dict) -> dict:
    """The move's fields, cleaned and checked against what its status needs."""
    status = values["status"]
    if status not in MOVEMENT_STATUSES:
        raise MovementError(422, "ไม่รู้จักสถานะนี้")
    requires = MOVEMENT_STATUSES[status][1]
    room_id = values.get("room_id")
    position = clean_text(values.get("position"))
    place_text = clean_text(values.get("place_text"))
    due_date = values.get("due_date")
    moved_at = values.get("moved_at") or date.today()
    if moved_at > date.today():
        raise MovementError(422, "วันที่ย้ายต้องไม่เป็นวันในอนาคต")
    if "room" in requires:
        if not room_id or room_id not in storage_rooms(session):
            raise MovementError(422, "กรุณาเลือกห้องคลัง")
        if not position:
            raise MovementError(422, "กรุณาระบุตำแหน่ง (รหัสชั้นหรือตู้)")
    else:
        room_id, position = None, None
    if "place_text" in requires and not place_text:
        raise MovementError(422, f"กรุณาระบุ{PLACE_TEXT_LABELS.get(status, 'สถานที่')}")
    if "due_date" in requires:
        if not due_date:
            raise MovementError(422, "กรุณาระบุวันกำหนดคืน")
        if due_date < moved_at:
            raise MovementError(422, "วันกำหนดคืนต้องไม่ก่อนวันที่ย้าย")
    else:
        due_date = None
    if "place_text" not in requires:
        place_text = None
    return {
        "status": status,
        "room_id": room_id,
        "room_name": storage_rooms(session).get(room_id) if room_id else None,
        "position": position,
        "place_text": place_text,
        "due_date": due_date,
        "moved_at": moved_at,
        "note": clean_multiline_text(values.get("note")),
        "document_ref": clean_text(values.get("document_ref")),
    }


def _save_move(session: Session, record: Record, anchor: Record, fields: dict, actor: str) -> ObjectMovement:
    move = ObjectMovement(
        record_id=anchor.id,
        registration_no=anchor.registration_no or record.registration_no,
        **fields,
        recorded_by=actor,
        recorded_at=datetime.now(UTC),
    )
    session.add(move)
    session.flush()
    rooms = storage_rooms(session)
    add_audit(
        session, "record_movement", move.id, None, _audit_values(movement_summary(move, rooms)),
        entity_type="object_movement", actor=actor,
    )
    return move


def cancel_movement(session: Session, move: ObjectMovement, reason: str, actor: str) -> ObjectMovement:
    reason = clean_multiline_text(reason)
    if not reason:
        raise MovementError(422, "กรุณาระบุเหตุผลที่ยกเลิก")
    if move.cancelled_at is not None:
        raise MovementError(409, "รายการนี้ถูกยกเลิกไปแล้ว")
    move.cancelled_at = datetime.now(UTC)
    move.cancelled_by = actor
    move.cancel_reason = reason
    session.flush()
    add_audit(
        session, "cancel_movement", move.id, {"cancelled": False}, {"cancelled": True, "reason": reason},
        entity_type="object_movement", actor=actor,
    )
    return move


def _audit_values(summary: dict) -> dict:
    keys = ("record_id", "registration_no", "status", "room", "position", "place_text", "due_date",
            "moved_at", "document_ref", "note")
    return {key: (str(summary[key]) if isinstance(summary[key], date) else summary[key]) for key in keys}


def detach_movements(session: Session, record_id: int) -> None:
    """Keep the history of a record that is about to be deleted (its registration number stays)."""
    for move in session.scalars(select(ObjectMovement).where(ObjectMovement.record_id == record_id)):
        move.record_id = None


class LatestMove(NamedTuple):
    status: str
    room_id: int | None
    position: str | None
    place_text: str | None
    due_date: date | None
    moved_at: date


def latest_moves(session: Session) -> dict[int, LatestMove]:
    """The latest active move per anchor record, for placements and filters."""
    latest: dict[int, LatestMove] = {}
    rows = session.execute(
        select(
            ObjectMovement.record_id, ObjectMovement.status, ObjectMovement.room_id, ObjectMovement.position,
            ObjectMovement.place_text, ObjectMovement.due_date, ObjectMovement.moved_at,
        )
        .where(ObjectMovement.cancelled_at.is_(None), ObjectMovement.record_id.is_not(None))
        .order_by(ObjectMovement.moved_at, ObjectMovement.recorded_at, ObjectMovement.id)
    )
    for record_id, *values in rows:
        latest[record_id] = LatestMove(*values)
    return latest


def is_recent(move: LatestMove) -> bool:
    return move.moved_at >= date.today() - timedelta(days=RECENT_DAYS)


def is_overdue(move: LatestMove) -> bool:
    return move.status == "loan" and move.due_date is not None and move.due_date < date.today()
