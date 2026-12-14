import pytest

from app import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("AES_SECRET_KEY", raising=False)
    instance = create_app({"DB_PATH": tmp_path / "test.db", "START_SCHEDULER": False, "TESTING": True})
    yield instance
    instance.extensions["sync"].stop()
    instance.extensions["db"].engine.dispose()


@pytest.fixture
def admin_data():
    return {"username": "admin", "email": "admin@example.com", "password": "fixture-password"}


@pytest.fixture
def auth(app, admin_data):
    response = app.test_client().post("/api/setup", json=admin_data)
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json["token"]}
