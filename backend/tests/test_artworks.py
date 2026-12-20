import hashlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import database
from app.auth import Identity, verify_identity
from app.images import MAX_BYTES
from app.main import app
from app.models import Artwork, Base, Profile, Role, UserRole
from app.seed import import_master
from app.settings import StorageSettings
from app.storage import Storage, get_storage

ROOT = "/api/v1/artworks"


def picture(fmt="PNG", size=(32, 21)):
    buf = BytesIO()
    Image.new("RGB", size, "blue").save(buf, format=fmt)
    return buf.getvalue()


PNG = picture()
JPEG = picture("JPEG")
FILE = ("pack.png", PNG, "image/png")


class Bucket:
    def __init__(self):
        self.objects = {}
        self.barrier = None

    def upload(self, path, data, mime):
        assert path not in self.objects
        self.objects[path] = data
        if self.barrier:
            self.barrier.wait(timeout=8)

    def discard(self, path):
        del self.objects[path]

    def sign(self, path):
        if path not in self.objects:
            raise HTTPException(404, "Image unavailable")
        return "https://example.invalid/" + path + "?token=temp"


@pytest.fixture
def workspace(tmp_path, master, monkeypatch):
    db = create_engine(
        "sqlite:///" + (tmp_path / "race.db").as_posix(),
        execution_options={"schema_translate_map": {"packproof": None}},
    )

    @event.listens_for(db, "connect")
    def keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(db)
    import_master(db, master)
    monkeypatch.setattr(database, "get_engine", lambda: db)
    identity = Identity(user_id=uuid4(), email="designer@example.invalid")
    with Session(db) as session, session.begin():
        session.add(Profile(user_id=identity.user_id, display_name="Test designer"))
        session.flush()
        session.add(UserRole(user_id=identity.user_id, role=Role.DESIGNER))
    bucket = Bucket()
    monkeypatch.setitem(app.dependency_overrides, verify_identity, lambda: identity)
    monkeypatch.setitem(app.dependency_overrides, get_storage, lambda: bucket)
    with TestClient(app) as client:
        yield client, bucket, db, identity.user_id
    db.dispose()


def create(client, file=FILE, code="T1"):
    return client.post(ROOT, files={"file": file}, data={"product_code": code})


def revise(client, path, number=1):
    return client.post(
        path + "/versions",
        files={"file": ("new.JPEG", JPEG, "image/jpeg")},
        data={"base_version": number},
    )


def test_versions(workspace):
    client, bucket, _, uid = workspace
    assert client.get(ROOT).json() == []
    result = create(client)
    assert result.status_code == 201
    original = result.json()
    assert original["uploader_id"] == str(uid)
    assert original["uploader_name"] == "Test designer"
    assert original["version_number"] == 1
    assert original["status"] == "uploaded"
    assert original["sha256"] == hashlib.sha256(PNG).hexdigest()
    assert original["size_bytes"] == len(PNG)
    assert (original["width"], original["height"]) == (32, 21)
    assert "object_path" not in original
    path = ROOT + "/" + original["artwork_id"]
    second = revise(client, path)
    assert second.status_code == 201
    assert second.json()["version_number"] == 2
    assert revise(client, path).status_code == 409
    row = client.get(path).json()
    assert row["product_code"] == "T1"
    assert row["current_version"] == second.json()
    assert client.get(ROOT).json() == [row]
    assert client.get(path + "/versions").json() == [second.json(), original]
    version = path + "/versions/" + original["id"]
    assert client.get(version).json() == original
    assert list(bucket.objects.values()) == [PNG, JPEG]
    assert all("pack" not in key and "new" not in key for key in bucket.objects)
    link = client.get(version + "/preview")
    assert link.status_code == 200 and link.json()["expires_in"] == 60
    assert "no-store" in link.headers["cache-control"]
    assert next(iter(bucket.objects)) in link.json()["url"]
    wrong = ROOT + "/" + str(uuid4())
    for route in [
        wrong,
        wrong + "/versions",
        wrong + "/versions/" + original["id"] + "/preview",
        path + "/versions/" + str(uuid4()),
    ]:
        assert client.get(route).status_code == 404
    assert revise(client, wrong).status_code == 404
    bucket.objects.clear()
    assert client.get(version + "/preview").status_code == 404


@pytest.mark.parametrize(
    ("file", "status"),
    [
        (("../pack.png", PNG, "image/png"), 422),
        ((r"dir\pack.png", PNG, "image/png"), 422),
        (("file.png", PNG, "application/octet-stream"), 415),
        (("file.gif", picture("GIF"), "image/gif"), 415),
        (("file.jpg", PNG, "image/jpeg"), 415),
        (("file.png", b"MZ" + PNG, "image/png"), 422),
        (("file.png", PNG[:30], "image/png"), 422),
        (("file.jpg", JPEG[:-3], "image/jpeg"), 422),
        (("file.png", b"", "image/png"), 422),
        (("file.png", picture(size=(10001, 1)), "image/png"), 422),
        (("file.png", b"x" * (MAX_BYTES + 1), "image/png"), 413),
        (("file.png", b"x" * (MAX_BYTES + 70000), "image/png"), 413),
    ],
    ids=[
        "parent",
        "slash",
        "mime",
        "gif",
        "mismatch",
        "renamed",
        "corrupt",
        "truncated",
        "empty",
        "dimensions",
        "size",
        "request",
    ],
)
def test_invalid(workspace, file, status):
    client, bucket, _, _ = workspace
    assert create(client, file).status_code == status
    assert not bucket.objects


def test_inputs_and_access(workspace, monkeypatch):
    client, bucket, db, uid = workspace
    assert create(client, code="missing").status_code == 404
    assert client.post(ROOT, data={"product_code": "T1"}).status_code == 422
    path = ROOT + "/" + create(client).json()["artwork_id"]
    for role in Role:
        if role == Role.DESIGNER:
            continue
        with Session(db) as session, session.begin():
            session.get(UserRole, uid).role = role
        assert create(client).status_code == 403
        assert revise(client, path).status_code == 403
        assert client.get(path).status_code == 200
    monkeypatch.delitem(app.dependency_overrides, verify_identity)
    assert create(client).status_code == 401
    assert client.get(ROOT).status_code == 401
    assert (
        client.get(path + "/versions/" + str(uuid4()) + "/preview").status_code == 401
    )
    assert len(bucket.objects) == 1


def test_racing_revisions(workspace):
    client, bucket, _, _ = workspace
    path = ROOT + "/" + create(client).json()["artwork_id"]
    bucket.barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: revise(client, path).status_code, range(2)))
    assert sorted(results) == [201, 409]
    assert len(bucket.objects) == 2
    assert [v["version_number"] for v in client.get(path + "/versions").json()] == [
        2,
        1,
    ]


def test_storage_down(workspace, monkeypatch):
    client, bucket, _, _ = workspace

    def offline(*args):
        raise HTTPException(503, "Storage unavailable")

    monkeypatch.setattr(bucket, "upload", offline)
    assert create(client).status_code == 503
    assert client.get(ROOT).json() == []


@pytest.mark.parametrize("failure", ["insert", "commit"])
def test_database_down(workspace, failure):
    client, bucket, db, _ = workspace
    path = ROOT + "/" + create(client).json()["artwork_id"]

    def fail(*args):
        raise OperationalError("private", {}, Exception("secret"))

    if failure == "insert":

        @event.listens_for(db, "before_cursor_execute")
        def fail_insert(conn, cursor, sql, *args):
            if sql.startswith("INSERT"):
                fail()
    else:
        event.listen(db, "commit", fail)
    response = revise(client, path)
    assert response.status_code == 503 and "secret" not in response.text
    assert list(bucket.objects.values()) == (
        [PNG] if failure == "insert" else [PNG, JPEG]
    )
    with Session(db) as session:
        assert session.scalar(select(Artwork)) is not None
    assert len(client.get(path + "/versions").json()) == 1


def test_storage_contract(monkeypatch):
    settings = StorageSettings(
        _env_file=None,
        supabase_url="https://test.supabase.co",
        supabase_secret_key="synthetic",
        supabase_storage_bucket="artworks",
    )
    storage = Storage(settings)
    responses = iter(
        [
            httpx.Response(200),
            httpx.Response(
                200, json={"signedURL": "/object/sign/artworks/a/b.png?token=temp"}
            ),
            httpx.Response(400, text="Object not found"),
            httpx.Response(200, json={"signedURL": "https://example.invalid"}),
            httpx.Response(500, text="secret"),
        ]
    )

    def handle(client, method, route, **kwargs):
        if method == "POST" and route.startswith("object/artworks"):
            assert kwargs["headers"]["x-upsert"] == "false"
            assert kwargs["content"] == PNG
        return next(responses)

    monkeypatch.setattr(httpx.Client, "request", handle)
    storage.upload("a/b.png", PNG, "image/png")
    assert storage.sign("a/b.png").startswith(storage.base + "/object/sign/")
    for code in [404, 502, 502]:
        with pytest.raises(HTTPException) as error:
            storage.sign("a/b.png")
        assert error.value.status_code == code
        assert "secret" not in error.value.detail

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("secret")

    monkeypatch.setattr(httpx.Client, "request", timeout)
    with pytest.raises(HTTPException) as error:
        storage.upload("a/b.png", PNG, "image/png")
    assert error.value.status_code == 503
