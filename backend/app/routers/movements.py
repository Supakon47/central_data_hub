"""Object movements: statuses, rooms and positions, history, recording and cancelling."""

from fastapi import APIRouter, HTTPException, status

from ..dependencies import ReviewerDep, SessionDep
from ..models import ObjectMovement, Record
from ..schemas import MovementCancel, MovementCreate
from ..services.movements import (
    MovementError,
    cancel_movement,
    known_positions,
    movement_history,
    record_movement,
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


@router.get("/api/rooms/{room_id}/positions")
def room_positions(room_id: int, session: SessionDep) -> dict:
    if room_id not in storage_rooms(session):
        raise HTTPException(status_code=404, detail="ไม่พบห้องคลังนี้")
    return {"room_id": room_id, "positions": known_positions(session, room_id)}


@router.get("/api/records/{record_id}/movements")
def record_movements(record_id: int, session: SessionDep) -> dict:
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
