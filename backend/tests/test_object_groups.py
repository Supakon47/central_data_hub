"""Explorer object groups: matched on the start of the title, with counts and a filter."""

import pytest

from app.services.filters import OBJECT_FILTER_GROUPS, object_groups_of

from .factories import add_record, add_source


@pytest.mark.parametrize(("title", "groups"), [
    ("พระพุทธรูปปางมารวิชัย ลักษณะพระพักตร์รูปไข่", ["buddha"]),
    ("  เหรียญกษาปณ์อเมริกา ด้านหน้ามีรูปนกอินทรี", ["money"]),
    ("กําไลสําริด", ["jewelry"]),  # "ำ" written as "ํ" + "า"
    ("กำไลสำริด", ["jewelry"]),
    ("หมวกสาน", ["textile", "basketry"]),
    # Only the start counts: a coin whose description mentions a kettle is not a vessel.
    ("เหรียญที่ระลึก กาน้ำ", ["money"]),
    # Words chosen so look-alikes stay out.
    ("ซองพลู", ["vessel"]),
    ("ซอด้วง", ["music"]),
    ("ม้านั่ง", ["furniture"]),
    ("กบไสไม้", ["tool"]),
    ("งบน้ำอ้อย", ["other"]),
    ("", ["none"]),
    (None, ["none"]),
    ("   ", ["none"]),
])
def test_object_groups_of(title, groups):
    assert object_groups_of(title) == groups


def test_group_values_are_unique():
    values = [value for value, _, _ in OBJECT_FILTER_GROUPS]
    assert len(values) == len(set(values))


@pytest.fixture
def objects(session):
    source = add_source(session, "บัญชีเดินทุ่ง")
    rows = {
        "buddha": add_record(session, source, "99/1/2565", "พระพุทธรูปปางสมาธิ"),
        "coin": add_record(session, source, "99/2/2565", "เหรียญที่ระลึก กาน้ำ"),
        "bracelet": add_record(session, source, "99/3/2565", "กําไลสําริด"),
        "hat": add_record(session, source, "99/4/2565", "หมวกสาน"),
        "other": add_record(session, source, "99/5/2565", "งบน้ำอ้อย"),
        "blank": add_record(session, source, "99/6/2565", None),
    }
    session.commit()
    return rows


def ids(client, group):
    items = client.get("/api/records", params={"object_group": group, "page_size": 50}).json()["items"]
    return {item["id"] for item in items}


def test_filter_options_count_object_groups(client, objects):
    groups = {item["value"]: item["count"] for item in client.get("/api/filter-options").json()["object_groups"]}
    assert groups == {
        "money": 1, "buddha": 1, "textile": 1, "jewelry": 1, "basketry": 1, "other": 1, "none": 1,
    }


@pytest.mark.parametrize(("group", "expected"), [
    ("buddha", {"buddha"}),
    ("money", {"coin"}),
    ("vessel", set()),
    ("jewelry", {"bracelet"}),
    ("basketry", {"hat"}),
    ("textile", {"hat"}),
    ("other", {"other"}),
    ("none", {"blank"}),
])
def test_records_filter_by_object_group_agrees_with_the_counts(client, objects, group, expected):
    assert ids(client, group) == {objects[name].id for name in expected}


def test_an_unknown_object_group_is_refused(client, objects):
    assert client.get("/api/records", params={"object_group": "spaceships"}).status_code == 422
