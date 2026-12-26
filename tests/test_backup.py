"""Google Drive backup against a stand-in Drive: sign-in, upload, retention, encryption, restore."""

import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from uniharness import backup as K
from uniharness.config import Config


class FakeDrive:
    def __init__(self):
        self.files, self.n, self.up, self.granted, self.corrupt, self.revoked = {}, 0, {}, K.SCOPE, False, False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        u, q = str(req.url).split("?")[0], dict(req.url.params)
        J = lambda d, c=200: httpx.Response(c, json=d)  # noqa: E731
        if u == K.TOKEN_URL:
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            if self.revoked:
                return J({"error": "invalid_grant"}, 400)
            if form["grant_type"] == "authorization_code":
                assert form["code"] == "c0de" and form["code_verifier"]
            return J({"access_token": "acc", "refresh_token": "ref", "expires_in": 3600, "scope": self.granted})
        if u == K.REVOKE_URL:
            return J({})
        assert req.headers["authorization"] == "Bearer acc"
        if u.endswith("/about"):
            return J({"user": {"emailAddress": "me@example.test"}})
        if u == f"{K.UPLOAD_URL}/files":
            self.n += 1
            self.up = {"meta": json.loads(req.content), "body": b""}
            return httpx.Response(200, headers={"location": "https://up.test/x"})
        if u == "https://up.test/x":
            self.up["body"] += req.content
            if len(self.up["body"]) < int(req.headers["content-range"].split("/")[1]):
                return httpx.Response(308)
            return J(self.add(self.up["meta"], self.up["body"]))
        fid = u.rsplit("/", 1)[1]
        if fid == "files" and req.method == "POST":
            return J(self.add(json.loads(req.content), b""))
        if fid == "files":
            folders = "mimeType" in q["q"]
            hits = [f for f in self.files.values() if ("mimeType" in f) == folders and not f.get("trashed")]
            return J({"files": sorted(hits, key=lambda f: f["createdTime"], reverse=True)})
        if fid not in self.files:
            return J({"error": {"message": "gone"}}, 404)
        if req.method == "PATCH":
            self.files[fid].update(json.loads(req.content))
            return J(self.files[fid])
        if req.method == "DELETE":
            del self.files[fid]
            return httpx.Response(204)
        return httpx.Response(200, content=self.files[fid]["body"].encode("latin1")) if q.get("alt") else J(self.files[fid])

    def add(self, meta, body):
        fid = f"f{len(self.files)}-{time.time_ns()}"
        self.files[fid] = {**meta, "id": fid, "size": str(len(body)), "body": body.decode("latin1"), "createdTime": f"2026-01-01T00:00:00.{time.time_ns()}Z",
                           "md5Checksum": "bad" if self.corrupt else hashlib.md5(body).hexdigest()}
        return self.files[fid]

    def backups(self):
        return [f for f in self.files.values() if "mimeType" not in f]


def make(tmp_path, drive, name="data"):
    c = Config(data_dir=tmp_path / name)
    c.ensure_dirs()
    return K.DriveBackup(c, httpx.Client(transport=httpx.MockTransport(drive)), lambda: {"client_id": "id", "client_secret": "s"})


def sign_in(b, **answer):
    q = parse_qs(urlsplit(b.connect()).query)
    assert q["scope"] == [K.SCOPE]
    back = q["redirect_uri"][0]
    assert httpx.get(back, params={"state": "forged", "code": "c0de"}).status_code == 404 and not b.connected
    page = httpx.get(back, params={"state": q["state"][0], **(answer or {"code": "c0de"})})
    assert page.status_code == 200
    return page.text


@pytest.fixture
def drive():
    return FakeDrive()


@pytest.fixture
def b(tmp_path, drive):
    b = make(tmp_path, drive)
    d = b.cfg.data_dir
    (d / "learner.json").write_text('{"x": 1}')
    (d / "courses" / "אופטיקה").mkdir()
    (d / "courses" / "אופטיקה" / "notes.md").write_text("hello")
    (d / "moodle.json").write_text('{"token": "SECRET"}')
    (d / "settings.yaml").write_text("agent: codex\n")
    return b


def test_sign_in_and_status_never_show_the_token(b):
    assert "connected" in sign_in(b)
    s = b.status()
    assert s["connected"] and s["account"] == "me@example.test" and "ref" not in s.values()
    assert b.path.stat().st_mode & 0o077 == 0
    b.disconnect()
    assert not b.connected and "ref" not in b.path.read_text()


def test_declined_or_unticked_access_is_explained(b, drive):
    assert "declined" in sign_in(b, error="access_denied") and not b.connected
    drive.granted = "openid"
    assert "unticked" in sign_in(b) and not b.connected


@pytest.mark.parametrize("passphrase", ["", "correct horse"])
def test_backup_then_restore_on_a_new_computer(tmp_path, b, drive, passphrase, monkeypatch):
    monkeypatch.setattr(K, "PIECE", 100)
    sign_in(b)
    b.set_passphrase(passphrase)
    b.run()
    stored = drive.backups()[0]["body"].encode("latin1")
    assert (stored[:2] == b"\x1f\x8b") == (not passphrase)
    new = make(tmp_path, drive, "new")
    sign_in(new)
    (new.cfg.data_dir / "learner.json").write_text("mine")
    (new.cfg.data_dir / "moodle.json").write_text('{"token": "LOCAL"}')
    [f] = new.list()
    assert not f["here"]
    if passphrase:
        with pytest.raises(K.BackupError, match="needs its passphrase"):
            new.fetch_restore(f["id"])
        with pytest.raises(K.BackupError, match="Wrong passphrase"):
            new.fetch_restore(f["id"], "wrong one!")
    new.fetch_restore(f["id"], passphrase)
    d = new.cfg.data_dir
    assert (d / "learner.json").read_text() == "mine" and new.status()["restore_waiting"]  # nothing changes until the restart
    kept = K.apply_restore(d)
    assert (d / "learner.json").read_text() == '{"x": 1}' and (d / "courses" / "אופטיקה" / "notes.md").read_text() == "hello"
    assert (kept / "learner.json").read_text() == "mine"
    assert "LOCAL" in (d / "moodle.json").read_text() and new.connected  # this computer's own sign-ins stay
    assert not (d / "settings.yaml").exists() and K.apply_restore(d) is None


def test_interrupted_restore_finishes_next_time(b):
    d = b.cfg.data_dir
    (d / ".restore-ready" / "courses").mkdir(parents=True)
    (d / ".restore-ready" / "learner.json").write_text("new")
    (d / "learner.json").unlink()
    K.apply_restore(d)
    assert (d / "learner.json").read_text() == "new" and not (d / ".restore-ready").exists()


def test_secrets_stay_out_of_the_archive(b, tmp_path):
    K.make_archive(b.cfg.data_dir, tmp_path / "a.tgz")
    K.unpack(tmp_path / "a.tgz", tmp_path / "out")
    assert {p.name for p in (tmp_path / "out").iterdir()} == {"learner.json", "courses"}


def test_retention_only_touches_this_copy_and_only_after_success(tmp_path, b, drive):
    sign_in(b)
    other = make(tmp_path, drive, "other")
    (other.cfg.data_dir / "learner.json").write_text("o")
    sign_in(other)
    other.run()
    for _ in range(K.KEEP + 2):
        b.run()
    assert [f["here"] for f in b.list()].count(True) == K.KEEP and len(other.list()) == K.KEEP + 1
    assert sum(bool(f.get("trashed")) for f in drive.backups()) == 2  # recoverable, not deleted
    drive.corrupt = True
    before = {f["id"] for f in b.list()}
    with pytest.raises(K.BackupError, match="didn't match"):
        b.run()
    assert {f["id"] for f in b.list()} == before and "didn't match" in b.status()["error"]


def test_big_upload_goes_in_parts(b, drive, monkeypatch):
    monkeypatch.setattr(K, "CHUNK", 64)
    sign_in(b)
    b.run()
    assert len(drive.backups()[0]["body"]) > 64


def test_weekly_schedule_and_lost_access(b, drive):
    assert not b.due()
    sign_in(b)
    assert b.due()
    b.run()
    assert not b.due()
    b._save(last=time.time() - K.EVERY + 60, last_try=0)
    assert not b.due()  # not a week yet
    b._save(last=time.time() - 2 * K.EVERY, last_try=time.time())
    assert not b.due()  # tried within the hour
    b._save(last_try=0)
    assert b.due()
    b.set_auto(False)
    assert not b.due()
    drive.revoked, b.access = True, ("", 0)
    with pytest.raises(K.BackupError, match="Connect it again"):
        b.run()
    assert not b.connected and b.status()["error"]


def test_damaged_encrypted_file_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "PIECE", 10)
    a, e, o = tmp_path / "a", tmp_path / "e", tmp_path / "o"
    a.write_bytes(b"x" * 35)
    key = b"k" * 32
    K.encrypt(a, e, key, b"s" * 16)
    K.decrypt(e, o, lambda s: key)
    assert o.read_bytes() == a.read_bytes()
    e.write_bytes(e.read_bytes()[:-21])  # the last piece is missing
    with pytest.raises(K.BackupError, match="damaged"):
        K.decrypt(e, o, lambda s: key)


def test_routes(tmp_path, drive, monkeypatch):
    from fastapi.testclient import TestClient

    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    b = make(tmp_path, drive)
    monkeypatch.setattr(K, "DriveBackup", lambda cfg: b)
    c = TestClient(create_app(b.cfg, lambda: FakeLLM([]), managed=True))
    assert c.post("/api/backup/connect", json={}, headers={"origin": "https://evil.test"}).status_code == 403
    assert c.post("/api/backup/run", json={}).status_code == 400  # not connected yet
    q = parse_qs(urlsplit(c.post("/api/backup/connect", json={}).json()["url"]).query)
    httpx.get(q["redirect_uri"][0], params={"state": q["state"][0], "code": "c0de"})
    (b.cfg.data_dir / "learner.json").write_text("{}")
    assert c.post("/api/backup/passphrase", json={"text": "short"}).status_code == 400
    assert c.post("/api/backup/run", json={}).json()["ok"]
    [f] = c.get("/api/backup/list").json()
    assert c.post("/api/backup/restore", json={"id": f["id"]}).json()["ok"]
    assert c.get("/api/backup").json()["restore_waiting"]
    assert "ref" not in c.get("/api/backup").text.replace("restore", "")
