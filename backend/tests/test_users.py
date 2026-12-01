"""Staff accounts: roles, sign-in, and who is recorded as making each change."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, LocationMatchReview

from .conftest import ADMIN_PASSWORD
from .factories import add_record, add_source

PASSWORD = "a-long-password-1"


def create_account(admin_client, username, role, password=PASSWORD):
    response = admin_client.post("/api/admin/users", json={
        "username": username, "display_name": username.title(), "role": role, "password": password,
    })
    assert response.status_code == 201, response.text
    return response.json()


def signed_in(username, password=PASSWORD):
    other = TestClient(app)
    response = other.post("/api/admin/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return other


@pytest.fixture
def pair(session):
    register = add_source(session, "บัญชีเดินทุ่ง")
    room = add_source(session, "ห้องโลหะ")
    object_row = add_record(session, register, "99/1/2564", "พระพุทธรูป")
    location_row = add_record(session, room, "99/1/2564", "พระพุทธรูป", shelf="A-1")
    session.commit()
    return {"object_record_id": object_row.id, "location_record_id": location_row.id}


def test_the_shared_password_stops_working_once_an_administrator_account_exists(admin_client):
    create_account(admin_client, "somchai", "admin")
    fresh = TestClient(app)
    assert fresh.post("/api/admin/login", json={"password": ADMIN_PASSWORD}).status_code == 401
    # The old shared-password session is no longer accepted either.
    assert admin_client.get("/api/admin/session").json()["authenticated"] is False
    assert signed_in("somchai").get("/api/admin/session").json()["user"]["role"] == "admin"


def test_a_reviewer_reviews_pairs_but_cannot_edit_records(admin_client, pair, session):
    create_account(admin_client, "somchai", "admin")
    create_account(signed_in("somchai"), "malee", "reviewer")
    reviewer = signed_in("malee")

    response = reviewer.post("/api/admin/location-match-reviews", json={**pair, "decision": "approved"})
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_by"] == "malee"
    record = {"registration_no": "1", "title_description": "x"}
    assert reviewer.post("/api/admin/records", json=record).status_code == 403
    assert reviewer.get("/api/admin/users").status_code == 403

    audit = session.scalars(select(AuditLog).where(AuditLog.action == "review_location_match")).one()
    assert audit.actor == "malee"
    assert session.scalars(select(LocationMatchReview.reviewed_by)).one() == "malee"


def test_a_viewer_can_sign_in_but_not_review(admin_client, pair):
    create_account(admin_client, "somchai", "admin")
    create_account(signed_in("somchai"), "dao", "viewer")
    viewer = signed_in("dao")
    assert viewer.get("/api/admin/session").json()["user"]["role"] == "viewer"
    assert viewer.post("/api/admin/location-match-reviews", json={**pair, "decision": "approved"}).status_code == 403


def test_a_deactivated_account_is_signed_out_at_once(admin_client):
    create_account(admin_client, "somchai", "admin")
    admin = signed_in("somchai")
    malee = create_account(admin, "malee", "reviewer")
    reviewer = signed_in("malee")
    assert admin.patch(f"/api/admin/users/{malee['id']}", json={"is_active": False}).status_code == 200
    assert reviewer.get("/api/admin/session").json()["authenticated"] is False
    response = TestClient(app).post("/api/admin/login", json={"username": "malee", "password": PASSWORD})
    assert response.status_code == 401


def test_the_last_administrator_cannot_be_removed(admin_client):
    account = create_account(admin_client, "somchai", "admin")
    admin = signed_in("somchai")
    assert admin.patch(f"/api/admin/users/{account['id']}", json={"role": "reviewer"}).status_code == 409
    assert admin.patch(f"/api/admin/users/{account['id']}", json={"is_active": False}).status_code == 409


def test_staff_change_their_own_password(admin_client):
    create_account(admin_client, "somchai", "admin")
    admin = signed_in("somchai")
    wrong = admin.post("/api/admin/me/password", json={"current_password": "nope", "new_password": "another-long-one"})
    assert wrong.status_code == 401
    changed = admin.post("/api/admin/me/password",
                         json={"current_password": PASSWORD, "new_password": "another-long-one"})
    assert changed.status_code == 200
    signed_in("somchai", "another-long-one")


def test_account_rules(admin_client):
    create_account(admin_client, "somchai", "admin")
    admin = signed_in("somchai")
    short = admin.post("/api/admin/users", json={
        "username": "kit", "display_name": "Kit", "role": "reviewer", "password": "short",
    })
    assert short.status_code == 422
    bad_name = admin.post("/api/admin/users", json={
        "username": "ชื่อไทย", "display_name": "x", "role": "reviewer", "password": PASSWORD,
    })
    assert bad_name.status_code == 422
    assert admin.post("/api/admin/users", json={
        "username": "SomChai", "display_name": "x", "role": "viewer", "password": PASSWORD,
    }).status_code == 409  # usernames are case-insensitive
    names = [user["username"] for user in admin.get("/api/admin/users").json()["items"]]
    assert names == ["somchai"]
    assert "password_hash" not in admin.get("/api/admin/users").json()["items"][0]
