"""Recording object moves, their history, and how they change the Explorer placement."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, ObjectMovement

from .factories import add_record, add_source


@pytest.fixture
def objects(session):
    register = add_source(session, "บัญชีเดินทุ่ง")
    metal = add_source(session, "ห้องโลหะ 1")
    stone = add_source(session, "ห้องหิน")
    rows = {
        "object": add_record(session, register, "99/1/2564", "พระพุทธรูป"),
        "shelf": add_record(session, metal, "99/1/2564", "พระพุทธรูป", shelf="C1-1/7.2"),
        "stone_row": add_record(session, stone, "99/5/2564", "ใบเสมา", shelf="A1-1"),
    }
    session.commit()
    return {"metal": metal, "stone": stone, **rows}


def move(client, record_id, **values):
    return client.post(f"/api/records/{record_id}/movements", json=values)


def placement(client, record_id):
    return client.get(f"/api/records/{record_id}").json()["placement"]


def test_a_move_between_rooms_becomes_the_current_place(admin_client, objects, session):
    response = move(admin_client, objects["stone_row"].id, status="in_storage", room_id=objects["metal"].id,
                    position="C1-9/2.1", document_ref="ใบย้าย 12/2569", note="ย้ายเพื่อจัดชั้นใหม่")
    assert response.status_code == 201, response.text
    history = response.json()
    assert history["current"]["room"] == "ห้องโลหะ 1"
    assert history["current"]["position"] == "C1-9/2.1"
    assert history["current"]["recorded_by"] == "local-admin"

    current = placement(admin_client, objects["stone_row"].id)
    assert current["status"] == "moved"
    assert current["places"] == [{"room_id": objects["metal"].id, "room": "ห้องโลหะ 1", "position": "C1-9/2.1"}]
    assert session.scalars(select(AuditLog.action).where(AuditLog.entity_type == "object_movement")).all() == [
        "record_movement",
    ]


def test_a_loan_needs_a_borrower_and_due_date_and_shows_when_overdue(admin_client, objects):
    shelf = objects["shelf"].id
    assert move(admin_client, shelf, status="loan").status_code == 422
    assert move(admin_client, shelf, status="loan", place_text="พิพิธภัณฑ์ A").status_code == 422
    last_month = date.today() - timedelta(days=40)
    response = move(admin_client, shelf, status="loan", place_text="พิพิธภัณฑ์ A",
                    moved_at=str(last_month), due_date=str(last_month + timedelta(days=7)))
    assert response.status_code == 201, response.text
    assert response.json()["current"]["overdue"] is True

    overdue = admin_client.get("/api/records", params={"movement": "overdue"}).json()
    # The approved-or-not register row is not linked, so only the storage row is on loan.
    assert [item["id"] for item in overdue["items"]] == [shelf]
    assert overdue["items"][0]["placement"]["movement"]["label"] == "ให้ยืม"
    assert admin_client.get("/api/records", params={"movement": "recent"}).json()["total"] == 0


def test_a_move_recorded_on_a_linked_register_row_attaches_to_the_storage_row(admin_client, objects):
    admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": objects["object"].id, "location_record_id": objects["shelf"].id, "decision": "approved",
    }).raise_for_status()
    history = move(admin_client, objects["object"].id, status="exhibition", place_text="ห้องนิทรรศการ 2").json()
    assert history["anchor_record_id"] == objects["shelf"].id
    # Both pages show the same history and the same current place.
    assert admin_client.get(f"/api/records/{objects['shelf'].id}/movements").json()["items"] == history["items"]
    for record in ("object", "shelf"):
        current = placement(admin_client, objects[record].id)
        assert current["status"] == "moved"
        assert current["movement"]["place_text"] == "ห้องนิทรรศการ 2"
        assert current["places"] == []


def test_cancelling_keeps_the_entry_and_restores_the_previous_place(admin_client, objects):
    shelf = objects["shelf"].id
    first = move(admin_client, shelf, status="missing", moved_at=str(date.today() - timedelta(days=1))).json()
    second = move(admin_client, shelf, status="in_storage", room_id=objects["metal"].id, position="C1-2").json()
    wrong = second["current"]["id"]

    assert admin_client.post(f"/api/movements/{wrong}/cancel", json={"reason": " "}).status_code == 422
    assert admin_client.post(f"/api/movements/{wrong}/cancel", json={"reason": "บันทึกผิดชิ้น"}).status_code == 200
    assert admin_client.post(f"/api/movements/{wrong}/cancel", json={"reason": "ซ้ำ"}).status_code == 409

    history = admin_client.get(f"/api/records/{shelf}/movements").json()
    assert [item["cancelled"] for item in history["items"]] == [False, True]
    assert history["current"]["id"] == first["current"]["id"]
    assert placement(admin_client, shelf)["movement"]["status"] == "missing"


def test_moves_are_checked_before_saving(admin_client, objects):
    shelf = objects["shelf"].id
    assert move(admin_client, shelf, status="teleported").status_code == 422
    # A storage move needs a storage room (not the register) and a position.
    assert move(admin_client, shelf, status="in_storage", room_id=objects["metal"].id).status_code == 422
    assert move(admin_client, shelf, status="in_storage", room_id=objects["object"].source_id,
                position="X").status_code == 422
    tomorrow = str(date.today() + timedelta(days=1))
    assert move(admin_client, shelf, status="missing", moved_at=tomorrow).status_code == 422


def test_viewers_and_signed_out_visitors_cannot_record_moves(objects):
    assert move(TestClient(app), objects["shelf"].id, status="missing").status_code == 401


def test_history_survives_when_the_source_row_is_deleted(admin_client, objects, session):
    move(admin_client, objects["stone_row"].id, status="missing").raise_for_status()
    assert admin_client.delete(f"/api/admin/records/{objects['stone_row'].id}").status_code == 200
    kept = session.scalars(select(ObjectMovement)).one()
    session.refresh(kept)
    assert kept.record_id is None
    assert kept.registration_no == "99/5/2564"


def test_options_list_statuses_rooms_and_known_positions(client, objects):
    options = client.get("/api/movement-options").json()
    assert [item["value"] for item in options["statuses"]][:2] == ["in_storage", "exhibition"]
    assert [room["label"] for room in options["rooms"]] == ["ห้องหิน", "ห้องโลหะ 1"]
    positions = client.get(f"/api/rooms/{objects['metal'].id}/positions").json()["positions"]
    assert positions == ["C1-1/7.2"]
    assert client.get(f"/api/rooms/{objects['object'].source_id}/positions").status_code == 404


def test_one_move_for_a_whole_shelf(admin_client, objects, session):
    """Filter a room and position, take every matching id, and record one move for all of them."""
    second = add_record(session, objects["metal"], "99/2/2564", "ฝาภาชนะ", shelf="C1-1/8")
    add_record(session, objects["metal"], "99/3/2564", "ภาชนะ", shelf="C1-10")
    session.commit()
    params = {"room_id": objects["metal"].id, "position": "c1-1", "ids_only": "true"}
    # The unreviewed register row is proposed at this shelf too, so it shows unless staff keep to the list.
    everything = admin_client.get("/api/records", params=params).json()["ids"]
    assert objects["object"].id in everything
    params["placement"] = "listed"
    found = admin_client.get("/api/records", params=params).json()
    assert sorted(found["ids"]) == sorted([objects["shelf"].id, second.id])
    assert found["total"] == 2 and found["limit"] == 500

    response = admin_client.post("/api/movements/bulk", json={
        "record_ids": found["ids"], "status": "in_storage", "room_id": objects["stone"].id, "position": "B2",
        "document_ref": "ใบย้าย 7/2569",
    })
    assert response.status_code == 201, response.text
    assert response.json()["recorded"] == 2
    for record_id in found["ids"]:
        current = placement(admin_client, record_id)
        assert current["status"] == "moved"
        assert current["places"][0]["position"] == "B2"
    # Nothing on the list is at that shelf now; the look-alike C1-10 was never part of it.
    assert admin_client.get("/api/records", params=params).json()["total"] == 0
    del params["placement"]
    assert admin_client.get("/api/records", params=params).json()["ids"] == [objects["object"].id]


def test_a_bulk_move_records_each_object_once_and_checks_everything_first(admin_client, objects, session):
    admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": objects["object"].id, "location_record_id": objects["shelf"].id, "decision": "approved",
    }).raise_for_status()
    both = [objects["object"].id, objects["shelf"].id, objects["stone_row"].id]
    assert admin_client.post("/api/movements/bulk", json={"record_ids": both, "status": "loan"}).status_code == 422
    assert admin_client.post("/api/movements/bulk", json={
        "record_ids": [*both, 999999], "status": "missing",
    }).status_code == 404
    assert session.scalars(select(ObjectMovement)).all() == []

    result = admin_client.post("/api/movements/bulk", json={
        "record_ids": both, "status": "exhibition", "place_text": "นิทรรศการหมุนเวียน",
    }).json()
    # The register row and its storage row are one object, so three records give two entries.
    assert (result["selected"], result["recorded"]) == (3, 2)
    signed_out = TestClient(app).post("/api/movements/bulk", json={"record_ids": both, "status": "missing"})
    assert signed_out.status_code == 401


def test_the_dashboard_counts_overdue_loans(admin_client, objects):
    assert admin_client.get("/api/movement-summary").json() == {"on_loan": 0, "overdue": 0}
    long_ago = date.today() - timedelta(days=30)
    move(admin_client, objects["shelf"].id, status="loan", place_text="พิพิธภัณฑ์ A",
         moved_at=str(long_ago), due_date=str(long_ago + timedelta(days=7))).raise_for_status()
    move(admin_client, objects["stone_row"].id, status="loan", place_text="พิพิธภัณฑ์ B",
         due_date=str(date.today() + timedelta(days=7))).raise_for_status()
    assert admin_client.get("/api/movement-summary").json() == {"on_loan": 2, "overdue": 1}


def test_position_matching_takes_a_shelf_and_what_is_inside_it():
    from app.services.movements import position_matches

    assert position_matches("C1-1/7.2", "C1-1")
    assert position_matches("C1 - 1", "c1-1")
    assert position_matches("C1-1", "C1")
    assert not position_matches("C1-10", "C1-1")
    assert not position_matches(None, "C1-1")
