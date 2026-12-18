"""Восемь проверок регистрации и дискреционного доступа на PostgreSQL."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("SECRET_KEY", "automated-tests-only-secret-key-at-least-32-chars")
os.environ.setdefault("ARGON2_TIME_COST", "1")
os.environ.setdefault("ARGON2_MEMORY_COST", "8192")
os.environ.setdefault("ARGON2_PARALLELISM", "1")

from app.database import Base, get_db, settings
from app.main import app, hasher
from app.models import Permission, User

PASSWORD = "StrongPass9!"


@pytest.fixture()
def database():
    # По умолчанию: рабочее имя БД + _test. Рабочие таблицы не затрагиваются.
    source = make_url(settings.database_url)
    url = make_url(os.environ["TEST_DATABASE_URL"]) if os.getenv("TEST_DATABASE_URL") else source.set(database=f"{source.database}_test")
    if url.get_backend_name() != "postgresql" or not (url.database or "").endswith("_test"):
        raise RuntimeError("Для тестов нужна отдельная PostgreSQL-база с именем, оканчивающимся на _test.")
    engine = create_engine(url, hide_parameters=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    try:
        yield factory
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def client(database):
    with TestClient(app) as client:
        yield client


def register(client, login="alice", password=PASSWORD):
    return client.post("/api/register", json={"login": login, "password": password})


def login(client, name):
    response = client.post("/api/login", json={"login": name, "password": PASSWORD})
    assert response.status_code == 200
    return response.json()["id"]


def create_shared_example(client):
    for name in ("alice", "bob", "charlie"):
        assert register(client, name).status_code == 201
    login(client, "alice")
    response = client.post("/api/ideas", json={"text": "Проверить новую идею", "worked": False})
    assert response.status_code == 201
    return response.json()["id"]


def grant(client, idea_id, **rights):
    return client.put(f"/api/ideas/{idea_id}/permissions", json={"login": "bob", **rights})


def test_successful_registration(client, database):
    assert register(client).status_code == 201
    with database() as db:
        user = db.scalar(select(User).where(User.login == "alice"))
        assert user.created_at is not None
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != PASSWORD
        assert hasher.verify(user.password_hash, PASSWORD)


def test_duplicate_login(client):
    assert register(client).status_code == 201
    assert register(client).status_code == 409


def test_weak_password(client):
    response = register(client, password="weak")
    assert response.status_code == 422
    assert "weak" not in response.text


def test_editor_can_read_edit_text_and_toggle_both_ways(client):
    idea = create_shared_example(client)
    assert grant(client, idea, can_read=True, can_update=True).status_code == 200
    login(client, "bob")
    assert client.get(f"/api/ideas/{idea}").status_code == 200
    assert client.patch(f"/api/ideas/{idea}", json={"text": "Идея сработала", "worked": True}).status_code == 204
    data = client.get(f"/api/ideas/{idea}").json()
    assert data["text"] == "Идея сработала" and data["worked"] is True
    assert client.patch(f"/api/ideas/{idea}", json={"worked": False}).status_code == 204
    assert client.get(f"/api/ideas/{idea}").json()["worked"] is False


def test_user_without_permissions_is_denied(client):
    idea = create_shared_example(client)
    login(client, "charlie")
    assert client.get("/api/ideas").json() == []
    assert client.get(f"/api/ideas/{idea}").status_code == 403
    assert client.patch(f"/api/ideas/{idea}", json={"worked": True}).status_code == 403
    assert client.delete(f"/api/ideas/{idea}").status_code == 403


def test_read_only_user_cannot_edit_or_delete(client):
    idea = create_shared_example(client)
    assert grant(client, idea, can_read=True).status_code == 200
    login(client, "bob")
    assert client.get(f"/api/ideas/{idea}").status_code == 200
    assert client.patch(f"/api/ideas/{idea}", json={"text": "Новый текст"}).status_code == 403
    assert client.delete(f"/api/ideas/{idea}").status_code == 403


def test_only_owner_can_manage_and_revoke_permissions(client):
    idea = create_shared_example(client)
    assert grant(client, idea, can_read=True).status_code == 200
    bob_id = login(client, "bob")
    assert grant(client, idea, can_read=True, can_update=True).status_code == 403
    assert client.delete(f"/api/ideas/{idea}/permissions/{bob_id}").status_code == 403
    login(client, "alice")
    assert client.delete(f"/api/ideas/{idea}/permissions/{bob_id}").status_code == 204
    login(client, "bob")
    assert client.get(f"/api/ideas/{idea}").status_code == 403


def test_delete_permission_is_independent_and_removes_permissions(client, database):
    idea = create_shared_example(client)
    assert grant(client, idea, can_delete=True).status_code == 200
    login(client, "bob")
    assert client.get(f"/api/ideas/{idea}").status_code == 403
    assert client.get("/api/ideas").json()[0]["text"] is None
    assert client.delete(f"/api/ideas/{idea}").status_code == 204
    login(client, "alice")
    assert client.get(f"/api/ideas/{idea}").status_code == 404
    with database() as db:
        assert db.scalars(select(Permission)).all() == []
