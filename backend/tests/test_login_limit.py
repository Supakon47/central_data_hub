"""Repeated wrong passwords pause sign-in for that username only."""

from app.services.login_limit import MAX_ATTEMPTS, PAUSE_SECONDS, WINDOW_SECONDS, LoginLimiter

from .conftest import ADMIN_PASSWORD

PASSWORD = "a-long-test-password"


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_pause_starts_after_the_limit_and_ends():
    clock = Clock()
    limiter = LoginLimiter(clock)
    assert [limiter.begin("malee") for _ in range(MAX_ATTEMPTS)] == [0] * MAX_ATTEMPTS
    assert limiter.begin("malee") == PAUSE_SECONDS
    assert limiter.begin("somchai") == 0
    clock.now += PAUSE_SECONDS
    assert limiter.begin("malee") == 0


def test_old_attempts_and_success_do_not_count():
    clock = Clock()
    limiter = LoginLimiter(clock)
    for _ in range(MAX_ATTEMPTS - 1):
        limiter.begin("malee")
    clock.now += WINDOW_SECONDS
    assert limiter.begin("malee") == 0
    assert limiter.begin("malee") == 0
    limiter.succeeded("malee")
    assert [limiter.begin("malee") for _ in range(MAX_ATTEMPTS)] == [0] * MAX_ATTEMPTS


def test_shared_password_login_is_paused(anonymous):
    for _ in range(MAX_ATTEMPTS):
        assert anonymous.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    # Even the right password waits, so a guesser learns nothing.
    response = anonymous.post("/api/admin/login", json={"password": ADMIN_PASSWORD})
    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= PAUSE_SECONDS
    assert "นาที" in response.json()["detail"]


def test_one_account_does_not_pause_another(admin_client):
    for name in ("malee", "somchai"):
        created = admin_client.post("/api/admin/users", json={
            "username": name, "display_name": name, "role": "reviewer", "password": PASSWORD,
        })
        assert created.status_code == 201, created.text
    for _ in range(MAX_ATTEMPTS):
        # Upper case and spaces are the same account, so they share one count.
        wrong = admin_client.post("/api/admin/login", json={"username": " MALEE ", "password": "wrong"})
        assert wrong.status_code == 401
    assert admin_client.post("/api/admin/login", json={"username": "malee", "password": PASSWORD}).status_code == 429
    assert admin_client.post("/api/admin/login", json={"username": "somchai", "password": PASSWORD}).status_code == 200


def test_successful_login_resets_the_count(anonymous):
    for _ in range(3):
        for _ in range(MAX_ATTEMPTS - 1):
            anonymous.post("/api/admin/login", json={"password": "wrong"})
        assert anonymous.post("/api/admin/login", json={"password": ADMIN_PASSWORD}).status_code == 200
