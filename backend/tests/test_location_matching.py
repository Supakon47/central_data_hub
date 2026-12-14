"""The review workflow: propose pairs, report them, approve, and undo."""

import pytest
from sqlalchemy import select

from app.models import AuditLog

from .factories import add_record, add_source


@pytest.fixture
def pilot(session):
    """A register with three objects and a storage room with four rows."""
    register = add_source(session, "บัญชีเดินทุ่ง")
    room = add_source(session, "ห้องโลหะ 3")
    records = {
        "object_a": add_record(session, register, "99/1/2564", "พระพุทธรูป"),
        "object_b": add_record(session, register, "99/2/2564", "ตะเกียง"),
        "object_c": add_record(session, register, "99/9/2564", "ถ้วย"),
        "shelf_a": add_record(session, room, "99/1/2564", "พระพุทธรูปสำริด", shelf="A-1"),
        "shelf_b": add_record(session, room, "99/2/2564", "ขันน้ำ", shelf="B-2"),
        # Merged cell: a storage row with a blank shelf is not an object.
        "blank_shelf": add_record(session, room, "99/9/2564", "ถ้วย", shelf=""),
        "old_number": add_record(session, room, "LM.5834/2534", "กระดิ่ง", shelf="C-3"),
        "placeholder": add_record(session, room, "ไม่มีเลข 3", "เศษภาชนะ", shelf="C-4"),
    }
    session.commit()
    return records


def candidate_pairs(client):
    items = client.get("/api/location-match-candidates").json()["items"]
    return {(item["object_record"]["id"], item["location_record"]["id"]): item for item in items}


def test_candidates_pair_objects_with_located_storage_rows(client, pilot):
    pairs = candidate_pairs(client)
    assert set(pairs) == {
        (pilot["object_a"].id, pilot["shelf_a"].id),
        (pilot["object_b"].id, pilot["shelf_b"].id),
    }
    assert pairs[(pilot["object_a"].id, pilot["shelf_a"].id)]["title_conflict"] is False
    assert pairs[(pilot["object_b"].id, pilot["shelf_b"].id)]["title_conflict"] is True
    assert pairs[(pilot["object_a"].id, pilot["shelf_a"].id)]["location_record"]["location"]["value"] == "A-1"


def test_report_counts_storage_rows(client, pilot):
    report = client.get("/api/location-match-report").json()
    assert report["object_records"] == {"rows": 3, "distinct_keys": 3, "keys_with_location": 2}
    [room] = report["location_sources"]
    assert room["source_name"] == "ห้องโลหะ 3"
    assert room["rows"] == 5
    assert room["missing_location"] == 1
    assert room["placeholder_registration"] == 1
    assert room["with_key"] == 4
    assert room["matched"] == 3
    assert room["unmatched"] == 1
    assert room["unmatched_by_year"] == {"before_register": 1, "since_register": 0, "no_year": 0}
    assert (room["pairs"], room["title_conflict_pairs"], room["pending"]) == (2, 1, 2)


def test_approve_then_undo_returns_the_pair_to_the_queue(admin_client, pilot, session):
    object_a, shelf_a = pilot["object_a"], pilot["shelf_a"]
    response = admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": object_a.id, "location_record_id": shelf_a.id, "decision": "approved",
    })
    assert response.status_code == 200, response.text
    review_id = response.json()["id"]

    assert (object_a.id, shelf_a.id) not in candidate_pairs(admin_client)
    detail = admin_client.get(f"/api/records/{object_a.id}").json()
    assert [item["location"]["value"] for item in detail["linked_locations"]] == ["A-1"]
    assert admin_client.get("/api/location-match-report").json()["location_sources"][0]["approved"] == 1

    response = admin_client.delete(f"/api/admin/location-match-reviews/{review_id}")
    assert response.status_code == 200, response.text
    assert (object_a.id, shelf_a.id) in candidate_pairs(admin_client)
    assert admin_client.get(f"/api/records/{object_a.id}").json()["linked_locations"] == []

    actions = session.scalars(select(AuditLog.action).order_by(AuditLog.id)).all()
    assert actions == ["review_location_match", "undo_location_match"]


def test_reviewing_again_updates_the_same_decision(admin_client, pilot):
    pair = {"object_record_id": pilot["object_b"].id, "location_record_id": pilot["shelf_b"].id}
    first = admin_client.post("/api/admin/location-match-reviews", json={**pair, "decision": "approved"}).json()
    second = admin_client.post("/api/admin/location-match-reviews", json={**pair, "decision": "rejected"}).json()
    assert first["id"] == second["id"]
    reviews = admin_client.get("/api/location-match-reviews").json()
    assert reviews["total"] == 1
    assert reviews["items"][0]["decision"] == "rejected"


def test_pairs_with_different_registrations_are_refused(admin_client, pilot):
    response = admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_b"].id, "decision": "approved",
    })
    assert response.status_code == 422


def test_reviews_need_an_administrator(anonymous, pilot):
    response = anonymous.post("/api/admin/location-match-reviews", json={
        "object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_a"].id, "decision": "approved",
    })
    assert response.status_code == 401
    assert anonymous.delete("/api/admin/location-match-reviews/1").status_code == 401


def test_undoing_an_unknown_review_is_404(admin_client, pilot):
    assert admin_client.delete("/api/admin/location-match-reviews/999").status_code == 404


def test_the_queue_can_be_filtered_and_paged(client, pilot):
    every = client.get("/api/location-match-candidates").json()
    assert every["counts"]["all"] == 2
    assert every["counts"]["title_conflict"] == 1
    [room] = every["counts"]["by_location_source"]
    assert (room["source_name"], room["count"]) == ("ห้องโลหะ 3", 2)

    def numbers(**params):
        items = client.get("/api/location-match-candidates", params=params).json()["items"]
        return [item["registration_no"] for item in items]

    assert numbers(title="match") == ["99/1/2564"]
    assert numbers(title="conflict") == ["99/2/2564"]
    assert numbers(q="2/25") == ["99/2/2564"]
    assert numbers(location_source_id=room["source_id"], limit=1, offset=1) == ["99/2/2564"]
    assert numbers(location_source_id=999) == []


def test_bulk_review_saves_each_pair_and_reports_refusals(admin_client, pilot, session):
    response = admin_client.post("/api/admin/location-match-reviews/bulk", json={
        "decision": "approved",
        "note": "ตรวจตามรายการห้องแล้ว",
        "pairs": [
            {"object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_a"].id},
            {"object_record_id": pilot["object_b"].id, "location_record_id": pilot["shelf_b"].id},
            {"object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_b"].id},  # numbers differ
        ],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["saved"] == 2
    assert [item["reason"] for item in body["refused"]] == [
        "เลขทะเบียนของสองระเบียนไม่ตรงกัน จึงไม่สามารถบันทึกผลการตรวจได้"
    ]
    assert admin_client.get("/api/location-match-candidates").json()["total"] == 0
    reviews = admin_client.get("/api/location-match-reviews").json()["items"]
    assert {item["note"] for item in reviews} == {"ตรวจตามรายการห้องแล้ว"}
    actions = session.scalars(select(AuditLog.action)).all()
    assert actions == ["review_location_match", "review_location_match"]


def test_bulk_review_needs_an_administrator(anonymous, pilot):
    pair = {"object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_a"].id}
    response = anonymous.post("/api/admin/location-match-reviews/bulk", json={"decision": "approved", "pairs": [pair]})
    assert response.status_code == 401


def test_bulk_review_accepts_at_most_200_pairs(admin_client, pilot):
    pair = {"object_record_id": pilot["object_a"].id, "location_record_id": pilot["shelf_a"].id}
    too_many = {"decision": "approved", "pairs": [pair] * 201}
    assert admin_client.post("/api/admin/location-match-reviews/bulk", json=too_many).status_code == 422


@pytest.fixture
def evidence(session):
    """Pairs whose titles agree, differ, or cannot be compared because one is blank."""
    register = add_source(session, "บัญชีเดินทุ่ง")
    room = add_source(session, "ห้องโลหะ 2")
    rows = {
        "agree": add_record(session, register, "99/1/2565", "เงินท้อกน่าน"),
        "differ": add_record(session, register, "99/2/2565", "พระพิมพ์"),
        "blank": add_record(session, register, "99/3/2565", None),
        "agree_shelf": add_record(session, room, "99/1/2565", "เงินท้อกน่าน ทรงกลม", shelf="C2-1/1.1"),
        "differ_shelf": add_record(session, room, "99/2/2565", "กลองเปิงมาง", shelf="C2-1/1.2"),
        "blank_shelf": add_record(session, room, "99/3/2565", "มีด", shelf="C2-1/1.3"),
    }
    session.commit()
    return rows


def test_pairs_carry_title_evidence_and_can_be_filtered(client, evidence):
    data = client.get("/api/location-match-candidates").json()
    assert data["counts"]["by_evidence"] == {"agree": 1, "category": 0, "no_title": 1, "differ": 1}
    by_object = {item["object_record"]["id"]: item for item in data["items"]}
    assert by_object[evidence["agree"].id]["evidence"] == "agree"
    assert by_object[evidence["blank"].id]["evidence"] == "no_title"
    assert by_object[evidence["blank"].id]["title_conflict"] is False
    assert by_object[evidence["differ"].id]["title_conflict"] is True
    only = client.get("/api/location-match-candidates", params={"evidence": "no_title"}).json()
    assert [item["object_record"]["id"] for item in only["items"]] == [evidence["blank"].id]
    assert client.get("/api/location-match-candidates", params={"evidence": "maybe"}).status_code == 422


def test_every_filtered_pair_can_be_selected_then_approved(admin_client, evidence):
    selected = admin_client.get(
        "/api/admin/location-match-candidates/pairs", params={"evidence": "agree"},
    ).json()
    assert selected["total"] == 1
    assert selected["pairs"] == [
        {"object_record_id": evidence["agree"].id, "location_record_id": evidence["agree_shelf"].id},
    ]
    # Selecting decides nothing; the pair waits until staff approve it.
    assert admin_client.get("/api/location-match-candidates").json()["total"] == 3
    admin_client.post("/api/admin/location-match-reviews/bulk", json={
        "decision": "approved", "pairs": selected["pairs"],
    }).raise_for_status()
    assert admin_client.get("/api/location-match-candidates").json()["counts"]["by_evidence"] == {
        "agree": 0, "category": 0, "no_title": 1, "differ": 1,
    }


def test_selecting_every_filtered_pair_needs_an_administrator(anonymous, evidence):
    assert anonymous.get("/api/admin/location-match-candidates/pairs").status_code in {401, 403}


@pytest.mark.parametrize(("object_title", "location_title", "evidence"), [
    ("เงินท้อกน่าน ทรงกลม หล่อตัน", "เงินโบราณ", "category"),
    ("พดด้วง สมัยอยุธยา", "เงินโบราณ", "category"),
    ("พระพุทธรูปปางมารวิชัย พระพักตร์รูปไข่", "พระมารวิชัย", "category"),
    ("ขวานหินขัด", "เครื่องมือหินขัด", "category"),
    # The category's words must appear on the other side.
    ("พระพิมพ์", "เงินโบราณ", "differ"),
    ("พระพิมพ์", "ไพ่ตอง", "differ"),
    # Works whichever side carries the category.
    ("เหรียญ", "เงินกรุงกัมพูชา", "category"),
    ("เงินโบราณ", "เงินโบราณ", "agree"),
    (None, "เงินโบราณ", "no_title"),
])
def test_category_titles_soften_the_warning_only_when_they_fit(object_title, location_title, evidence):
    from app.services.locations import title_evidence

    assert title_evidence(object_title, location_title) == evidence


def test_category_pairs_have_their_own_filter(client, session):
    register = add_source(session, "บัญชีเดินทุ่ง")
    room = add_source(session, "ห้องโลหะ 2")
    coin = add_record(session, register, "99/7/2565", "เงินเจียง เชียงแสน")
    shelf = add_record(session, room, "99/7/2565", "เงินโบราณ", shelf="C2-1/4.2")
    session.commit()
    data = client.get("/api/location-match-candidates", params={"evidence": "category"}).json()
    assert [(item["object_record"]["id"], item["location_record"]["id"]) for item in data["items"]] == [
        (coin.id, shelf.id),
    ]
    assert data["items"][0]["title_conflict"] is False
    assert data["counts"]["by_evidence"]["category"] == 1
