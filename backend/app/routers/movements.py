"""Object movements: statuses, rooms and positions, history, recording and cancelling."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..dependencies import ReviewerDep, SessionDep
from ..models import ObjectMovement, Record
from ..schemas import MovementBulkCreate, MovementCancel, MovementCreate
from ..services.movements import (
    MovementError,
    cancel_movement,
    is_overdue,
    known_positions,
    latest_moves,
    movement_history,
    record_movement,
    record_movements,
    status_options,
    storage_rooms,
)

router = APIRouter(tags=["movements"])


def record_or_404(session, record_id: int) -> Record:
    record = session.get(Record, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="ไม่พบระเบียน")
    return record


@router.get("/api/movement-options")
def movement_options(session: SessionDep) -> dict:
    """Statuses (with the fields each needs) and storage rooms, for the move form."""
    rooms = storage_rooms(session)
    return {
        "statuses": status_options(),
        "rooms": [{"value": room_id, "label": name} for room_id, name in sorted(rooms.items(), key=lambda i: i[1])],
    }


@router.get("/api/movement-summary")
def movement_summary_counts(session: SessionDep) -> dict:
    """How many objects are out on loan now, and how many of those are past their return date."""
    current = latest_moves(session).values()
    loans = [move for move in current if move.status == "loan"]
    return {"on_loan": len(loans), "overdue": sum(is_overdue(move) for move in loans)}


@router.get("/api/rooms/{room_id}/positions")
def room_positions(room_id: int, session: SessionDep) -> dict:
    if room_id not in storage_rooms(session):
        raise HTTPException(status_code=404, detail="ไม่พบห้องคลังนี้")
    return {"room_id": room_id, "positions": known_positions(session, room_id)}


@router.get("/api/records/{record_id}/movements")
def get_record_movements(record_id: int, session: SessionDep) -> dict:
    return movement_history(session, record_or_404(session, record_id))


@router.post("/api/records/{record_id}/movements", status_code=status.HTTP_201_CREATED)
def create_movement(record_id: int, payload: MovementCreate, session: SessionDep, user: ReviewerDep) -> dict:
    record = record_or_404(session, record_id)
    try:
        record_movement(session, record, payload.model_dump(), actor=user.username)
    except MovementError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    session.commit()
    return movement_history(session, record)


@router.post("/api/movements/bulk", status_code=status.HTTP_201_CREATED)
def create_movements(payload: MovementBulkCreate, session: SessionDep, user: ReviewerDep) -> dict:
    """Record one move for several objects (all or nothing)."""
    wanted = list(dict.fromkeys(payload.record_ids))
    by_id = {record.id: record for record in session.scalars(select(Record).where(Record.id.in_(wanted)))}
    missing = [record_id for record_id in wanted if record_id not in by_id]
    if missing:
        raise HTTPException(status_code=404, detail=f"ไม่พบระเบียน {len(missing):,} รายการ กรุณาโหลดหน้าใหม่แล้วเลือกอีกครั้ง")
    values = payload.model_dump(exclude={"record_ids"})
    try:
        moves = record_movements(session, [by_id[record_id] for record_id in wanted], values, actor=user.username)
    except MovementError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    session.commit()
    return {"selected": len(wanted), "recorded": len(moves), "movement_ids": [move.id for move in moves]}


@router.post("/api/movements/{movement_id}/cancel")
def cancel(movement_id: int, payload: MovementCancel, session: SessionDep, user: ReviewerDep) -> dict:
    move = session.get(ObjectMovement, movement_id)
    if move is None:
        raise HTTPException(status_code=404, detail="ไม่พบรายการย้ายนี้")
    try:
        cancel_movement(session, move, payload.reason, actor=user.username)
    except MovementError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    session.commit()
    return {"cancelled": True, "id": move.id}
