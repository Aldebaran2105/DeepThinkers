
from app.core.security import hash_password
from app.modules.models import Branch, Region, Role, User

ORIGIN = "http://localhost:3000"


def make_admin(session_factory):
    with session_factory() as db:
        user = User(email="admin@example.com", full_name="Test Admin",
                    password_hash=hash_password("test-password-long-enough"), role=Role.ADMIN)
        db.add(user)
        db.commit()
        return user.id


def test_login_me_refresh_rotation_and_reuse_revokes_sessions(client):
    api, factory = client
    make_admin(factory)
    login = api.post("/api/v1/auth/login", json={"email": "admin@example.com",
                     "password": "test-password-long-enough"})
    assert login.status_code == 200
    first_refresh = login.cookies["oportunia_refresh"]
    access = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {access}"}
    assert api.get("/api/v1/auth/me", headers=headers).json()["role"] == "ADMIN"

    rotated = api.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN})
    assert rotated.status_code == 200
    second_refresh = rotated.cookies["oportunia_refresh"]
    assert second_refresh != first_refresh

    api.cookies.set("oportunia_refresh", first_refresh)
    replay = api.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN})
    assert replay.status_code == 401
    api.cookies.set("oportunia_refresh", second_refresh)
    after_replay = api.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN})
    assert after_replay.status_code == 401


def test_admin_can_create_user_and_query_branch(client):
    api, factory = client
    make_admin(factory)
    with factory() as db:
        region = Region(name="Test Region")
        db.add(region)
        db.flush()
        db.add(Branch(code="TEST-1", name="Test Branch", address="Lima", region_id=region.id,
                      capacity=20, opportunity_score=0.5, is_simulated=True))
        db.commit()
    login = api.post("/api/v1/auth/login", json={"email": "admin@example.com",
                     "password": "test-password-long-enough"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = api.post("/api/v1/users", headers=headers, json={
        "email": "analyst@example.com", "full_name": "Demo Analyst",
        "password": "another-long-demo-password", "role": "ANALYST",
    })
    assert created.status_code == 201
    assert created.json()["role"] == "ANALYST"
    branches = api.get("/api/v1/branches", headers=headers)
    assert branches.status_code == 200
    assert branches.json()[0]["source"] == "simulated"


def test_refresh_requires_allowed_origin(client):
    api, factory = client
    make_admin(factory)
    login = api.post("/api/v1/auth/login", json={"email": "admin@example.com",
                     "password": "test-password-long-enough"})
    assert login.status_code == 200
    response = api.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_wildcard_cors_never_allows_cookie_refresh(client, monkeypatch):
    from app.core.config import settings

    api, factory = client
    make_admin(factory)
    login = api.post("/api/v1/auth/login", json={"email": "admin@example.com",
                      "password": "test-password-long-enough"})
    assert login.status_code == 200
    monkeypatch.setattr(settings, "cors_origins", ["*"])
    response = api.post("/api/v1/auth/refresh", headers={"Origin": "https://frontend.example"})
    assert response.status_code == 403
