import os
import tempfile

import pytest

# Settings are read when the app is imported, so the test environment is set first.
# Tests use a temporary SQLite file by default. To run them on MySQL (needed for the
# concurrency tests), point TEST_DATABASE_URL at an EMPTY test database - its tables are dropped:
#   TEST_DATABASE_URL=mysql+pymysql://user:pass@localhost/shoptech_test pytest
_db_file = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_db_file}")
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_EMAIL"] = "admin@example.com"
os.environ["ADMIN_PASSWORD"] = "admin-test-password"

from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import product as product_router  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A fresh database (with the default admin) for every test."""
    Base.metadata.drop_all(bind=engine)
    monkeypatch.setattr(product_router, "UPLOAD_DIR", str(tmp_path))
    with TestClient(app) as c:  # startup creates the tables and the admin
        yield c


def login(client, username, password):
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin_headers(client):
    return login(client, "admin", "admin-test-password")


@pytest.fixture
def user_headers(client):
    r = client.post("/users/register", json={
        "username": "blerina", "email": "blerina@example.com", "password": "secret123"
    })
    assert r.status_code == 201, r.text
    return login(client, "blerina", "secret123")


@pytest.fixture
def product(client, admin_headers):
    r = client.post("/products/", headers=admin_headers, json={
        "name": "Laptop Pro 14", "description": "Fast laptop", "price": 1200,
        "stock": 5, "category": "Laptops & Computers"
    })
    assert r.status_code == 200, r.text
    return r.json()


CHECKOUT = {"full_name": "Blerina K.", "phone": "044123456", "address": "Rruga A", "city": "Prishtine"}
