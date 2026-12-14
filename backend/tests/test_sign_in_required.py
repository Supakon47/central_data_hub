"""Only the sign-in page is open; records, images and API docs need an account."""

import pytest
from sqlalchemy import select

from app.access import is_public
from app.config import IMAGE_STORAGE_DIR
from app.main import app
from app.models import User

OPEN_ROUTES = {
    ("GET", "/"), ("GET", "/api/health"), ("GET", "/api/admin/session"),
    ("POST", "/api/admin/login"), ("POST", "/api/admin/logout"),
}


def api_operations():
    """Every documented operation, so a newly added endpoint is checked too."""
    return sorted(
        (method.upper(), path) for path, methods in app.openapi()["paths"].items() for method in methods
    )


def test_the_open_routes_are_exactly_the_sign_in_ones():
    operations = api_operations()
    assert len(operations) > 30
    assert {(method, path) for method, path in operations if is_public(path)} == OPEN_ROUTES


@pytest.mark.parametrize(("method", "path"), [item for item in api_operations() if item not in OPEN_ROUTES])
def test_every_other_route_refuses_a_visitor(anonymous, method, path):
    url = path
    while "{" in url:
        url = url[:url.index("{")] + "1" + url[url.index("}") + 1:]
    response = anonymous.request(method, url)
    assert response.status_code == 401, url
    assert response.json() == {"detail": "ต้องเข้าสู่ระบบ"}


@pytest.mark.parametrize("path", ["/docs", "/openapi.json", "/redoc", "/api/unknown", "/api/records/", "//api/records"])
def test_docs_and_unknown_paths_are_closed(anonymous, path):
    assert anonymous.get(f"http://testserver{path}").status_code == 401


def test_the_page_and_its_files_load_without_an_account(anonymous):
    assert 'data-session="checking"' in anonymous.get("/").text
    assert anonymous.get("/assets/js/views/login.js").status_code == 200


def test_images_need_an_account(anonymous, client):
    image = IMAGE_STORAGE_DIR / "sign-in-test.txt"
    image.write_text("picture", encoding="utf-8")
    try:
        assert anonymous.get("/media/sign-in-test.txt").status_code == 401
        assert anonymous.get("/assets/../media/sign-in-test.txt").status_code in {401, 404}
        assert anonymous.get("/assets/%2e%2e/media/sign-in-test.txt").status_code in {401, 404}
        response = client.get("/media/sign-in-test.txt")
        assert (response.status_code, response.text) == (200, "picture")
        assert response.headers["cache-control"] == "private, no-cache"
    finally:
        image.unlink()


def test_a_viewer_reads_until_the_account_is_closed(client, session):
    response = client.get("/api/records")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    session.scalars(select(User)).one().is_active = False
    session.commit()
    assert client.get("/api/records").status_code == 401


def test_a_forged_session_is_refused(anonymous):
    anonymous.cookies.set("admin_session", "1.9999999999.forged")
    assert anonymous.get("/api/records").status_code == 401
