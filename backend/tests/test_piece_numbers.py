"""Pieces of a set: storage rows numbered "set/n" or "set(n)" proposed for the set's object row."""

import pytest

from app.services.locations import keys_can_pair, piece_base

from .factories import add_record, add_source


@pytest.mark.parametrize(("key", "base"), [
    ("99/11310/2565/19", "99/11310/2565"),
    ("99/53/2568(2)", "99/53/2568"),
    ("99/LL933/2530/3", "99/LL933/2530"),
    # Not pieces: a four-digit old year in brackets, a plain number, an old-style number.
    ("ปพ.10085(2498)", None),
    ("99/292/2500(2498)", None),
    ("99/1/2564", None),
    ("LM.5834/34", None),
    (None, None),
])
def test_piece_base(key, base):
    assert piece_base(key) == base


def test_keys_can_pair():
    assert keys_can_pair("99/1/2564", "99/1/2564")
    assert keys_can_pair("99/1/2564", "99/1/2564/2")
    assert not keys_can_pair("99/1/2564/2", "99/1/2564")
    assert not keys_can_pair("99/1/2564", "99/1/2565/2")
    assert not keys_can_pair(None, None)


@pytest.fixture
def sets(session):
    register = add_source(session, "บัญชีเดินทุ่ง")
    room = add_source(session, "ห้องโลหะ 3")
    rows = {
        "cards": add_record(session, register, "99/10/2565", "ไพ่ตอง"),
        "jar": add_record(session, register, "99/20/2565", "กระปุก"),
        "bowl": add_record(session, register, "99/30/2565", "ถ้วย"),
        "card_1": add_record(session, room, "99/10/2565/1", "ไพ่ตอง", shelf="C1-1/1.1"),
        "card_2": add_record(session, room, "99/10/2565/2", "ไพ่ตอง", shelf="C1-1/2.1"),
        "lid": add_record(session, room, "99/20/2565(2)", "ฝากระปุก", shelf="C2-1/1.1"),
        # The bowl's exact number is on a shelf, so its pieces are not proposed.
        "bowl_shelf": add_record(session, room, "99/30/2565", "ถ้วย", shelf="C3-1/1.1"),
        "bowl_piece": add_record(session, room, "99/30/2565/2", "ถ้วย", shelf="C3-1/2.1"),
    }
    session.commit()
    return {"register": register, "room": room, **rows}


def pairs(client, **params):
    data = client.get("/api/location-match-candidates", params=params).json()
    return data, {(item["object_record"]["id"], item["location_record"]["id"]): item for item in data["items"]}


def test_pieces_are_proposed_only_when_no_exact_number_is_on_a_shelf(client, sets):
    data, found = pairs(client)
    piece_pairs = {key for key, item in found.items() if item["piece"]}
    assert piece_pairs == {
        (sets["cards"].id, sets["card_1"].id),
        (sets["cards"].id, sets["card_2"].id),
        (sets["jar"].id, sets["lid"].id),
    }
    assert (sets["bowl"].id, sets["bowl_shelf"].id) in found
    assert found[(sets["bowl"].id, sets["bowl_shelf"].id)]["piece"] is False
    assert (sets["bowl"].id, sets["bowl_piece"].id) not in found
    assert data["counts"]["piece"] == 3
    assert found[(sets["cards"].id, sets["card_1"].id)]["registration_no"] == "99/10/2565"


def test_filter_by_kind_and_search_by_piece_number(client, sets):
    data, found = pairs(client, kind="piece")
    assert data["total"] == 3 and all(item["piece"] for item in found.values())
    data, found = pairs(client, kind="exact")
    assert set(found) == {(sets["bowl"].id, sets["bowl_shelf"].id)}
    data, found = pairs(client, q="99/20/2565(2)")
    assert set(found) == {(sets["jar"].id, sets["lid"].id)}


def test_a_piece_pair_can_be_approved_and_places_the_set(admin_client, sets):
    admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": sets["jar"].id, "location_record_id": sets["lid"].id, "decision": "approved",
    }).raise_for_status()
    _, found = pairs(admin_client)
    assert (sets["jar"].id, sets["lid"].id) not in found
    items = admin_client.get("/api/records", params={"page_size": 50}).json()["items"]
    placement = {item["id"]: item["placement"] for item in items}
    assert placement[sets["jar"].id]["status"] == "confirmed"
    assert placement[sets["jar"].id]["places"][0]["position"] == "C2-1/1.1"


def test_a_piece_of_another_set_is_refused(admin_client, sets):
    response = admin_client.post("/api/admin/location-match-reviews", json={
        "object_record_id": sets["jar"].id, "location_record_id": sets["card_1"].id, "decision": "approved",
    })
    assert response.status_code == 422


def test_pieces_on_several_shelves_are_pending_not_a_conflict(client, sets):
    items = client.get("/api/records", params={"page_size": 50}).json()["items"]
    placement = {item["id"]: item["placement"] for item in items}
    assert placement[sets["cards"].id]["status"] == "pending"
    assert {place["position"] for place in placement[sets["cards"].id]["places"]} == {"C1-1/1.1", "C1-1/2.1"}
    assert placement[sets["card_1"].id]["status"] == "listed"


def test_report_counts_pieces_as_matched(client, sets):
    report = client.get("/api/location-match-report").json()
    [room] = report["location_sources"]
    assert room["matched"] == 4  # two cards, the lid and the bowl; the bowl's piece has no object row
    assert room["unmatched"] == 1
    assert room["pairs"] == 4
    assert report["object_records"]["keys_with_location"] == 3
