"""Explorer placement: which room and position each record points to, and how sure that is."""

import pytest

from .factories import add_record, add_source


@pytest.fixture
def rooms(session):
    register = add_source(session, "บัญชีเดินทุ่ง")
    metal = add_source(session, "ห้องโลหะ 1")
    stone = add_source(session, "ห้องหิน")
    rows = {
        "pending": add_record(session, register, "99/1/2564", "พระพุทธรูป"),
        "confirmed": add_record(session, register, "99/2/2564", "ตะเกียง"),
        "conflict": add_record(session, register, "99/3/2564", "ถ้วย"),
        "unknown": add_record(session, register, "99/4/2564", "ขัน"),
        "shelf_1": add_record(session, metal, "99/1/2564", "พระพุทธรูป", shelf="C1-1/7.2"),
        "shelf_2": add_record(session, metal, "99/2/2564", "ตะเกียง", shelf="C1-2/1.1"),
        "shelf_3a": add_record(session, metal, "99/3/2564", "ถ้วย", shelf="C1-3/2.1"),
        "shelf_3b": add_record(session, stone, "99/3/2564", "ถ้วย", shelf="A1-1"),
    }
    session.commit()
    return {"register": register, "metal": metal, "stone": stone, **rows}


def placements(client, **params):
    items = client.get("/api/records", params={"page_size": 50, **params}).json()["items"]
    return {item["id"]: item["placement"] for item in items}


def test_each_record_gets_a_room_position_and_status(admin_client, rooms):
    admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": rooms["confirmed"].id, "location_record_id": rooms["shelf_2"].id, "decision": "approved",
    }).raise_for_status()
    result = placements(admin_client)

    assert result[rooms["pending"].id]["status"] == "pending"
    assert result[rooms["pending"].id]["places"] == [
        {"room_id": rooms["metal"].id, "room": "ห้องโลหะ 1", "position": "C1-1/7.2"},
    ]
    assert result[rooms["confirmed"].id]["status"] == "confirmed"
    assert result[rooms["confirmed"].id]["label"] == "ยืนยันแล้ว"
    assert result[rooms["unknown"].id] == {"status": "unknown", "label": "ไม่ทราบที่เก็บ", "places": [], "movement": None}
    assert result[rooms["shelf_1"].id]["status"] == "listed"
    # Recorded in two rooms: both the object row and each storage row say so.
    assert result[rooms["conflict"].id]["status"] == "conflict"
    assert {place["room"] for place in result[rooms["conflict"].id]["places"]} == {"ห้องโลหะ 1", "ห้องหิน"}
    assert result[rooms["shelf_3b"].id]["status"] == "conflict"
    assert result[rooms["shelf_3b"].id]["places"][0]["position"] == "A1-1"


def test_a_rejected_pair_no_longer_proposes_that_room(admin_client, rooms):
    admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": rooms["pending"].id, "location_record_id": rooms["shelf_1"].id, "decision": "rejected",
    }).raise_for_status()
    assert placements(admin_client)[rooms["pending"].id]["status"] == "unknown"


def test_filter_by_placement_status_and_room(client, rooms):
    pending = client.get("/api/records", params={"placement": "pending"}).json()
    assert pending["total"] == 2  # 99/1 and 99/2: neither has been reviewed
    assert {item["id"] for item in pending["items"]} == {rooms["pending"].id, rooms["confirmed"].id}

    stone = client.get("/api/records", params={"room_id": rooms["stone"].id, "page_size": 1}).json()
    assert stone["total"] == 3  # the stone-room row and both rows it conflicts with
    assert len(stone["items"]) == 1

    # Together with an ordinary filter, both apply.
    both = client.get("/api/records", params={"placement": "pending", "q": "99/2/2564"}).json()
    assert [item["id"] for item in both["items"]] == [rooms["confirmed"].id]

    assert client.get("/api/records", params={"placement": "teleported"}).status_code == 422


def test_placement_options_count_statuses_and_rooms(client, rooms):
    options = client.get("/api/placement-options").json()
    statuses = {item["value"]: item["count"] for item in options["statuses"]}
    assert statuses == {"confirmed": 0, "listed": 2, "pending": 2, "conflict": 3, "unknown": 1, "moved": 0}
    assert [(room["label"], room["count"]) for room in options["rooms"]] == [("ห้องหิน", 3), ("ห้องโลหะ 1", 7)]


def test_record_detail_includes_placement(client, rooms):
    detail = client.get(f"/api/records/{rooms['pending'].id}").json()
    assert detail["placement"]["status"] == "pending"
