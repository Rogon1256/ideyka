"""Три проверки регистрации на PostgreSQL."""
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
from app.models import User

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
