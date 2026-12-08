"""Where each record's object is kept: room, position, and how sure we are.

A *room* is a storage-room list (one storage source) and a *position* is the
shelf value on its row. Every record gets one placement status:

- ``listed``: the row itself comes from a room list, so the room is a fact of that list.
- ``confirmed``: staff approved a link from this object row to a storage row.
- ``pending``: a storage row with the same registration number (or, failing
  that, storage rows numbered as pieces of the object's set) exists, but no
  one has reviewed the pair yet. Shown as a proposal, never as fact.
- ``conflict``: the registration number is recorded at more than one position.
- ``unknown``: nothing links the row to a room.
- ``moved``: staff recorded a move; the latest one wins over everything above.
  It applies to the record it was attached to and to records linked to it.

Nothing here changes records; it only reads the location index and staff reviews.
"""

from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DataSource, LocationMatchReview
from .cache import cached_for_records
from .locations import (
    LocationIndexRow,
    comparable_location,
    location_candidates,
    location_conflict_groups,
    location_index,
)
from .movements import (
    MOVEMENT_STATUSES,
    LatestMove,
    is_overdue,
    is_recent,
    latest_moves,
    position_matches,
    status_label,
)

STATUS_LABELS = {
    "confirmed": "ยืนยันแล้ว",
    "listed": "ตามบัญชีห้องคลัง",
    "pending": "รอตรวจ",
    "conflict": "พบหลายที่",
    "unknown": "ไม่ทราบที่เก็บ",
    "moved": "ตามการย้ายล่าสุด",
}
# Explorer filter on recorded moves: a movement status, or one of these.
MOVEMENT_FILTERS = ("recent", "overdue")
MOVEMENT_FILTER_LABELS = {"recent": "ย้ายภายใน 30 วัน", "overdue": "ให้ยืมเกินกำหนดคืน"}
STATUSES = tuple(STATUS_LABELS)


class Place(NamedTuple):
    room_id: int
    position: str | None


class Placement(NamedTuple):
    status: str
    places: tuple[Place, ...]
    movement: LatestMove | None = None


UNKNOWN = Placement("unknown", ())


def _place(row: LocationIndexRow) -> Place:
    return Place(row.source_id, row.location["value"] if row.location else None)


def _distinct(places: Iterable[Place]) -> tuple[Place, ...]:
    """Places in order, dropping ones that differ only in spacing or case."""
    seen: dict[tuple[int, str], Place] = {}
    for place in places:
        seen.setdefault((place.room_id, comparable_location(place.position or "")), place)
    return tuple(seen.values())


class _Base(NamedTuple):
    """Placements that depend only on the records, so they can be cached."""
    by_record: dict[int, Placement]
    # Storage rows that could be linked to each object row, for applying reviews.
    candidates: dict[int, tuple[LocationIndexRow, ...]]
    conflict_keys: frozenset[str]
    keys: dict[int, str | None]


def _base_placements(session: Session) -> _Base:
    def build() -> _Base:
        index = location_index(session)
        conflicts = location_conflict_groups(index)
        by_record: dict[int, Placement] = {}
        candidates: dict[int, tuple[LocationIndexRow, ...]] = {}
        for row in index.rows:
            if row.is_storage:
                if row.key in conflicts:
                    others = [_place(other) for other in conflicts[row.key] if other.id != row.id]
                    by_record[row.id] = Placement("conflict", _distinct([_place(row), *others]))
                else:
                    by_record[row.id] = Placement("listed", (_place(row),))
                continue
            # Pieces of a set kept on different shelves are expected, so they are never a conflict.
            located = tuple(location_candidates(index, row.key)[0])
            if not located:
                continue
            candidates[row.id] = located
            by_record[row.id] = Placement(
                "conflict" if row.key in conflicts else "pending", _distinct(_place(other) for other in located),
            )
        keys = {row.id: row.key for row in index.rows}
        return _Base(by_record, candidates, frozenset(conflicts), keys)

    return cached_for_records(session, "placements", build)


class Placements:
    """Placement of every record, with staff reviews applied on top of the cached base."""

    def __init__(self, session: Session):
        self._base = _base_placements(session)
        self._index = {row.id: row for row in location_index(session).rows}
        approved: dict[int, list[int]] = {}
        rejected: set[tuple[int, int]] = set()
        for object_id, location_id, decision in session.execute(select(
            LocationMatchReview.object_record_id, LocationMatchReview.location_record_id, LocationMatchReview.decision,
        )):
            if decision == "approved":
                approved.setdefault(object_id, []).append(location_id)
            else:
                rejected.add((object_id, location_id))
        self._overrides: dict[int, Placement] = {}
        for object_id, location_ids in approved.items():
            rows = [self._index[location_id] for location_id in location_ids if location_id in self._index]
            places = _distinct(_place(row) for row in rows)
            if places:
                self._overrides[object_id] = Placement("confirmed" if len(places) == 1 else "conflict", places)
        for object_id in {object_id for object_id, _ in rejected} - set(self._overrides):
            remaining = [
                row for row in self._base.candidates.get(object_id, ()) if (object_id, row.id) not in rejected
            ]
            if not remaining:
                self._overrides[object_id] = UNKNOWN
            else:
                status = "conflict" if self._base.keys.get(object_id) in self._base.conflict_keys else "pending"
                self._overrides[object_id] = Placement(status, _distinct(_place(row) for row in remaining))
        # The latest recorded move applies to its record and to records staff linked to it.
        moves = latest_moves(session)
        linked: dict[int, list[int]] = {}
        for object_id, location_ids in approved.items():
            for location_id in location_ids:
                linked.setdefault(object_id, []).append(location_id)
                linked.setdefault(location_id, []).append(object_id)
        targets = set(moves)
        for record_id in moves:
            targets.update(linked.get(record_id, ()))
        for record_id in targets:
            candidates = [moves[i] for i in (record_id, *linked.get(record_id, ())) if i in moves]
            if candidates:
                move = max(candidates, key=lambda item: item.moved_at)
                places = (Place(move.room_id, move.position),) if move.room_id else ()
                self._overrides[record_id] = Placement("moved", places, move)
        self.room_names = dict(session.execute(
            select(DataSource.id, DataSource.name).where(DataSource.id.in_(location_index(session).storage_sources))
        ).all())

    def get(self, record_id: int) -> Placement:
        return self._overrides.get(record_id) or self._base.by_record.get(record_id) or UNKNOWN

    def matches(
        self, record_id: int, status: str | None, room_id: int | None, movement: str | None = None,
        position: str | None = None,
    ) -> bool:
        placement = self.get(record_id)
        if status and placement.status != status:
            return False
        if movement:
            move = placement.movement
            if move is None:
                return False
            if movement == "recent" and not is_recent(move):
                return False
            if movement == "overdue" and not is_overdue(move):
                return False
            if movement not in MOVEMENT_FILTERS and move.status != movement:
                return False
        # With both, one place must be in that room and at that position.
        return not (room_id or position) or any(
            (not room_id or place.room_id == room_id) and (not position or position_matches(place.position, position))
            for place in placement.places
        )

    def summary(self, record_id: int) -> dict:
        placement = self.get(record_id)
        move = placement.movement
        return {
            "status": placement.status,
            "label": STATUS_LABELS[placement.status],
            "places": [
                {"room_id": place.room_id, "room": self.room_names.get(place.room_id), "position": place.position}
                for place in placement.places
            ],
            "movement": None if move is None else {
                "status": move.status,
                "label": status_label(move.status),
                "place_text": move.place_text,
                "moved_at": move.moved_at,
                "due_date": move.due_date,
                "overdue": is_overdue(move),
            },
        }

    def options(self, record_ids: Iterable[int]) -> dict:
        """Counts per status and per room, for the Explorer's filter menus."""
        statuses = dict.fromkeys(STATUSES, 0)
        rooms = dict.fromkeys(self.room_names, 0)
        movements = dict.fromkeys((*MOVEMENT_FILTERS, *MOVEMENT_STATUSES), 0)
        for record_id in record_ids:
            placement = self.get(record_id)
            statuses[placement.status] += 1
            if placement.movement:
                move = placement.movement
                movements[move.status] = movements.get(move.status, 0) + 1
                movements["recent"] += is_recent(move)
                movements["overdue"] += is_overdue(move)
            for room_id in {place.room_id for place in placement.places}:
                rooms[room_id] = rooms.get(room_id, 0) + 1
        return {
            "statuses": [
                {"value": status, "label": STATUS_LABELS[status], "count": count} for status, count in statuses.items()
            ],
            "rooms": [
                {"value": room_id, "label": self.room_names.get(room_id), "count": count}
                for room_id, count in sorted(rooms.items(), key=lambda item: self.room_names.get(item[0]) or "")
            ],
            "movements": [
                {"value": key, "label": MOVEMENT_FILTER_LABELS.get(key) or status_label(key), "count": count}
                for key, count in movements.items()
            ],
        }
