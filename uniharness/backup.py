"""Back up your data to your own Google Drive, once a week while the app is open, and bring it back.

- Google's narrowest Drive permission (drive.file): UniHarness only sees files it created itself.
- Sign-in tokens, API keys and agent settings are never put in a backup (the same rule as scripts/backup.sh).
- With a passphrase, the archive is encrypted on this computer before it's uploaded. The passphrase isn't stored;
  the key made from it is, in data/backup.json, so that the weekly backup can run by itself.
- Restoring never overwrites: what you had is moved to data/before-restore-<date>/ at the next start.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import os
import re
import secrets
import shutil
import struct
import tarfile
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from fastapi import HTTPException, Request

from .config import PACKAGE_DIR
from .store import read_json, safe_join, write_json

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_URL = "https://www.googleapis.com/drive/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER = "UniHarness backups"
KEEP = 1  # the new backup replaces the previous one, which goes to Drive's trash
EVERY = 7 * 24 * 3600
CHUNK = 8 * 1024 * 1024  # Drive wants multiples of 256 KB

SKIP = {"agent_work", "server.json", "settings.yaml", "backup.json", ".restore-tmp", ".restore-pending", ".restore-ready"}
SECRET_RE = re.compile(rb'"?([a-z_]*token|api_key)"? *:')


class BackupError(RuntimeError):
    pass


def google_client() -> dict | None:
    """UniHarness's registration with Google: the "Desktop app" JSON file as Google gives it. Google doesn't treat a
    desktop app's client secret as confidential; your own login is a separate token, kept in data/backup.json."""
    for p in (Path.home() / ".config" / "uniharness" / "google_client.json", PACKAGE_DIR / "google_client.json"):
        d = read_json(p, None) if p.exists() else None
        d = (d.get("installed") or d) if isinstance(d, dict) else {}
        if d.get("client_id") and d.get("client_secret"):
            return {"client_id": d["client_id"], "client_secret": d["client_secret"]}
    return None


# ---------------------------------------------------------------------------- the archive

def skipped(p: Path) -> bool:
    """Top-level things that stay on this computer."""
    if p.name in SKIP or p.name.startswith((".tmp-", "before-restore-")) or p.is_symlink():
        return True
    return p.is_file() and bool(SECRET_RE.search(p.read_bytes()))


def make_archive(data: Path, out: Path) -> None:
    with tarfile.open(out, "w:gz", compresslevel=6) as tar:
        for top in sorted(data.iterdir()):
            if skipped(top):
                continue
            for p in sorted(top.rglob("*")) if top.is_dir() else [top]:
                if p.is_symlink() or not p.is_file() or p.name.startswith(".tmp-"):
                    continue
                try:
                    body, mtime = p.read_bytes(), p.stat().st_mtime  # whole, so a file saved meanwhile can't tear
                except FileNotFoundError:
                    continue
                info = tarfile.TarInfo(p.relative_to(data).as_posix())
                info.size, info.mtime, info.mode = len(body), int(mtime), 0o600
                tar.addfile(info, io.BytesIO(body))


def unpack(archive: Path, dest: Path) -> int:
    """Only plain files, only inside dest."""
    n = 0
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar:
                if not m.isfile():
                    continue
                p = safe_join(dest, m.name)
                if p.relative_to(dest.resolve()).parts[0] in SKIP:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(p, "wb") as f:
                    shutil.copyfileobj(src, f)
                os.utime(p, (m.mtime, m.mtime))
                n += 1
    except (tarfile.TarError, EOFError, OSError, ValueError, IndexError) as e:
        raise BackupError(f"This backup can't be read: {e}")
    if not n:
        raise BackupError("This backup is empty.")
    return n


# ---------------------------------------------------------------------------- encryption (AES-256-GCM in 1 MB pieces)

MAGIC = b"UHBK1\n"
PIECE = 1024 * 1024


def make_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.scrypt(passphrase.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def encrypt(src: Path, out: Path, key: bytes, salt: bytes) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aes, prefix = AESGCM(key), secrets.token_bytes(8)
    with open(src, "rb") as f, open(out, "wb") as o:
        o.write(MAGIC + salt + prefix)
        piece, i = f.read(PIECE), 0
        while True:
            nxt = f.read(PIECE)
            # the last piece is marked, so a cut-off file can't pass as a whole one
            o.write(aes.encrypt(prefix + struct.pack(">I", i), piece, b"more" if nxt else b"last"))
            if not nxt:
                return
            piece, i = nxt, i + 1


def decrypt(src: Path, out: Path, key_for) -> None:
    """key_for(salt) -> key"""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    with open(src, "rb") as f, open(out, "wb") as o:
        f.read(len(MAGIC))
        salt, prefix = f.read(16), f.read(8)
        aes = AESGCM(key_for(salt))
        piece, i = f.read(PIECE + 16), 0
        while True:
            nxt = f.read(PIECE + 16)
            try:
                o.write(aes.decrypt(prefix + struct.pack(">I", i), piece, b"more" if nxt else b"last"))
            except (InvalidTag, ValueError):
                raise BackupError("Wrong passphrase." if i == 0 else "This backup is damaged.")
            if not nxt:
                return
            piece, i = nxt, i + 1


def is_encrypted(p: Path) -> bool:
    with open(p, "rb") as f:
        return f.read(len(MAGIC)) == MAGIC


# ---------------------------------------------------------------------------- restore, applied at the next start

def apply_restore(data: Path) -> Path | None:
    """Swap a downloaded backup in, before anything has opened the data. Safe to repeat if it was interrupted."""
    pending, ready = data / ".restore-pending", data / ".restore-ready"
    kept = None
    if pending.is_dir():
        kept = data / f"before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
        kept.mkdir(exist_ok=True)
        for p in list(data.iterdir()):
            if not skipped(p):
                shutil.move(str(p), str(kept / p.name))
        pending.rename(ready)
    if ready.is_dir():
        for p in list(ready.iterdir()):
            to = data / p.name
            if to.is_dir() and not any(to.iterdir()):
                to.rmdir()
            if not to.exists():
                shutil.move(str(p), str(to))
        shutil.rmtree(ready)
    return kept


# ---------------------------------------------------------------------------- Google Drive

class DriveBackup:
    def __init__(self, cfg, http: httpx.Client | None = None, client=google_client):
        self.cfg, self.client = cfg, client
        self.path = cfg.data_dir / "backup.json"
        self.http = http or httpx.Client(timeout=60)
        self.lock = threading.Lock()  # one backup or restore at a time
        self.state_lock = threading.Lock()
        self.access: tuple[str, float] = ("", 0)
        self.signin: dict | None = None
        self.doing = ""

    # -- state: private to this computer (write_json makes the file readable only by you)
    @property
    def state(self) -> dict:
        return read_json(self.path, {})

    def _save(self, **kw) -> dict:
        with self.state_lock:
            d = {**self.state, **kw}
            d.setdefault("install", secrets.token_hex(8))
            write_json(self.path, {k: v for k, v in d.items() if v is not None})
            return d

    @property
    def connected(self) -> bool:
        return bool(self.state.get("refresh_token"))

    def status(self) -> dict:
        s = self.state
        return {"available": self.client() is not None, "connected": self.connected, "account": s.get("account", ""),
                "auto": s.get("auto", True), "encrypted": bool(s.get("key")), "last": s.get("last"), "size": s.get("size"),
                "error": s.get("error", ""), "doing": self.doing, "signing_in": bool(self.signin and self.signin["running"]),
                "signin_error": (self.signin or {}).get("error", ""),
                "restore_waiting": (self.cfg.data_dir / ".restore-pending").is_dir()}

    # -- sign in: Google sends the browser back to a one-time address on this computer
    def connect(self) -> str:
        client = self.client()
        if not client:
            raise BackupError("Google Drive backup isn't set up in this copy of UniHarness.")
        self.cancel_connect()
        run = {"running": True, "error": ""}
        verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
        me = self

        class Back(BaseHTTPRequestHandler):
            def do_GET(self):
                q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                if not secrets.compare_digest(q.get("state", "").encode(), state.encode()):  # favicon, or not from our sign-in
                    self.send_error(404)
                    return
                try:
                    if q.get("error") or not q.get("code"):
                        raise BackupError("Google Drive wasn't connected: access was declined.")
                    me._finish(client, q["code"], verifier, redirect)
                    msg = "Google Drive is connected. You can close this tab."
                except (BackupError, httpx.HTTPError, ValueError) as e:
                    run["error"] = msg = str(e) or "Couldn't reach Google. Try again."
                run["running"] = False
                body = f"<!doctype html><meta charset=utf-8><title>UniHarness</title><p style='font:18px system-ui;margin:20vh auto;max-width:30em'>{html.escape(msg)}</p>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):  # the address holds the one-time code
                pass

        srv = HTTPServer(("127.0.0.1", 0), Back)
        srv.timeout = 0.5
        redirect = f"http://127.0.0.1:{srv.server_port}"
        self.signin = run

        def serve():
            end = time.time() + 600
            while run["running"] and time.time() < end:
                srv.handle_request()
            run["running"] = False
            srv.server_close()

        threading.Thread(target=serve, daemon=True).start()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return AUTH_URL + "?" + urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})

    def cancel_connect(self) -> None:
        if self.signin:
            self.signin["running"] = False

    def _finish(self, client: dict, code: str, verifier: str, redirect: str) -> None:
        r = self.http.post(TOKEN_URL, data={**client, "code": code, "code_verifier": verifier, "redirect_uri": redirect,
                                            "grant_type": "authorization_code"})
        d = r.json()
        if r.status_code != 200 or not d.get("refresh_token"):
            raise BackupError(f"Google didn't accept the sign-in ({d.get('error', r.status_code)}). Try again.")
        if SCOPE not in d.get("scope", "").split():
            raise BackupError("Drive access was left unticked on Google's page. Connect again and allow it.")
        self.access = (d["access_token"], time.time() + d.get("expires_in", 3600) - 60)
        r = self.http.get(f"{DRIVE_URL}/about", params={"fields": "user(emailAddress)"}, headers={"Authorization": f"Bearer {d['access_token']}"})
        account = (r.json().get("user") or {}).get("emailAddress", "") if r.status_code == 200 else ""
        self._save(refresh_token=d["refresh_token"], account=account, folder=None, error=None, last_try=None)

    def disconnect(self) -> None:
        tok = self.state.get("refresh_token")
        self._save(refresh_token=None, account=None, folder=None, error=None)
        self.access = ("", 0)
        if tok:
            try:
                self.http.post(REVOKE_URL, data={"token": tok})
            except httpx.HTTPError:
                pass

    def _token(self) -> str:
        if self.access[1] > time.time():
            return self.access[0]
        tok, client = self.state.get("refresh_token"), self.client()
        if not tok or not client:
            raise BackupError("Google Drive isn't connected.")
        r = self.http.post(TOKEN_URL, data={**client, "refresh_token": tok, "grant_type": "refresh_token"})
        d = r.json()
        if r.status_code != 200:
            if d.get("error") == "invalid_grant":
                self._save(refresh_token=None)
                raise BackupError("Google Drive was disconnected. Connect it again.")
            raise BackupError(f"Google Drive sign-in failed ({d.get('error', r.status_code)}).")
        self.access = (d["access_token"], time.time() + d.get("expires_in", 3600) - 60)
        return d["access_token"]

    def _call(self, method: str, url: str, ok=(200,), **kw) -> httpx.Response:
        head = {"Authorization": f"Bearer {self._token()}", **kw.pop("headers", {})}
        r = self.http.request(method, url, headers=head, **kw)
        if r.status_code not in ok:
            try:
                e = r.json()["error"]
                why, msg = (e.get("errors") or [{}])[0].get("reason", ""), e.get("message", "")
            except (ValueError, KeyError, TypeError, AttributeError):
                why, msg = "", ""
            if why == "storageQuotaExceeded":
                raise BackupError("Your Google Drive is full.")
            raise BackupError(f"Google Drive answered {r.status_code}. {msg}".strip()[:300])
        return r

    def _folder(self) -> str:
        fid = self.state.get("folder")
        if fid:
            r = self._call("GET", f"{DRIVE_URL}/files/{fid}", ok=(200, 404), params={"fields": "id,trashed"})
            if r.status_code == 200 and not r.json().get("trashed"):
                return fid
        kind = "application/vnd.google-apps.folder"
        found = self._call("GET", f"{DRIVE_URL}/files", params={
            "q": f"mimeType='{kind}' and name='{FOLDER}' and trashed=false", "fields": "files(id)"}).json().get("files")
        fid = found[0]["id"] if found else self._call("POST", f"{DRIVE_URL}/files", params={"fields": "id"},
                                                      json={"name": FOLDER, "mimeType": kind}).json()["id"]
        self._save(folder=fid)
        return fid

    def list(self) -> list[dict]:
        out, page = [], None
        while True:
            d = self._call("GET", f"{DRIVE_URL}/files", params={
                "q": "appProperties has { key='uniharness' and value='backup' } and trashed=false", "orderBy": "createdTime desc", "pageSize": 100,
                "fields": "nextPageToken,files(id,name,size,createdTime,md5Checksum,appProperties)", **({"pageToken": page} if page else {})}).json()
            out += d.get("files", [])
            page = d.get("nextPageToken")
            if not page:
                break
        mine = self.state.get("install")
        return [{"id": f["id"], "name": f["name"], "size": int(f.get("size", 0)), "created": f["createdTime"], "md5": f.get("md5Checksum"),
                 "encrypted": f["name"].endswith(".enc"), "here": f.get("appProperties", {}).get("install") == mine} for f in out]

    def _upload(self, src: Path, name: str) -> dict:
        size, folder = src.stat().st_size, self._folder()
        meta = {"name": name, "parents": [folder], "appProperties": {"uniharness": "backup", "install": self._save()["install"]}}
        r = self._call("POST", f"{UPLOAD_URL}/files", params={"uploadType": "resumable", "fields": "id,size,md5Checksum"}, json=meta,
                       headers={"X-Upload-Content-Type": "application/octet-stream", "X-Upload-Content-Length": str(size)})
        where, md5, at = r.headers["location"], hashlib.md5(), 0
        with open(src, "rb") as f:
            while True:
                part = f.read(CHUNK)
                md5.update(part)
                r = self._call("PUT", where, ok=(200, 201, 308), content=part,
                               headers={"Content-Range": f"bytes {at}-{at + len(part) - 1}/{size}"})
                at += len(part)
                if r.status_code != 308 or at >= size:
                    break
        d = r.json() if r.status_code in (200, 201) else {}
        if not d.get("id"):
            raise BackupError("The upload didn't finish.")
        if d.get("md5Checksum") != md5.hexdigest():
            self._call("DELETE", f"{DRIVE_URL}/files/{d['id']}", ok=(200, 204, 404))
            raise BackupError("The uploaded copy didn't match. Try again.")
        return d

    def run(self) -> dict:
        """One backup now. Older ones from this data folder go to Drive's trash only after the new one is safely there."""
        if not self.lock.acquire(blocking=False):
            raise BackupError("A backup or restore is already running.")
        self.doing = "Backing up…"
        try:
            self._save(last_try=time.time())
            s = self.state
            with tempfile.TemporaryDirectory(prefix="uh-backup-") as tmp:
                out = Path(tmp) / "a.tar.gz"
                make_archive(self.cfg.data_dir, out)
                name = f"uniharness-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
                if s.get("key"):
                    enc = Path(tmp) / "a.enc"
                    encrypt(out, enc, bytes.fromhex(s["key"]), bytes.fromhex(s["salt"]))
                    out, name = enc, name + ".enc"
                self._upload(out, name)
                size = out.stat().st_size
            self._save(last=time.time(), size=size, error=None)
            for f in [f for f in self.list() if f["here"]][KEEP:]:
                self._call("PATCH", f"{DRIVE_URL}/files/{f['id']}", ok=(200, 404), json={"trashed": True})
            return {"ok": True, "size": size}
        except (BackupError, httpx.HTTPError, OSError, ValueError) as e:
            msg = str(e) if isinstance(e, BackupError) else "Couldn't reach Google Drive." if isinstance(e, httpx.HTTPError) else f"Backup failed: {e}"
            self._save(error=msg)
            raise BackupError(msg)
        finally:
            self.doing = ""
            self.lock.release()

    def due(self) -> bool:
        s = self.state
        now = time.time()
        return bool(s.get("refresh_token") and s.get("auto", True)) and now - (s.get("last") or 0) > EVERY and now - (s.get("last_try") or 0) > 3600

    def set_passphrase(self, text: str) -> None:
        if not text:
            self._save(key=None, salt=None)
            return
        if len(text) < 8:
            raise BackupError("Use at least 8 characters.")
        salt = secrets.token_bytes(16)
        self._save(key=make_key(text, salt).hex(), salt=salt.hex())

    def set_auto(self, on: bool) -> None:
        self._save(auto=bool(on))

    def fetch_restore(self, fid: str, passphrase: str = "") -> int:
        """Download, check and unpack a backup next to your data. It's swapped in at the next start."""
        if not self.lock.acquire(blocking=False):
            raise BackupError("A backup or restore is already running.")
        self.doing = "Downloading…"
        tmpdir = self.cfg.data_dir / ".restore-tmp"
        try:
            f = next((x for x in self.list() if x["id"] == fid), None)
            if not f:
                raise BackupError("That backup isn't in your Drive any more.")
            with tempfile.TemporaryDirectory(prefix="uh-restore-") as tmp:
                got, md5 = Path(tmp) / "got", hashlib.md5()
                with self.http.stream("GET", f"{DRIVE_URL}/files/{fid}", params={"alt": "media"},
                                      headers={"Authorization": f"Bearer {self._token()}"}) as r, open(got, "wb") as o:
                    if r.status_code != 200:
                        raise BackupError(f"Google Drive answered {r.status_code}.")
                    for part in r.iter_bytes():
                        o.write(part)
                        md5.update(part)
                if f["md5"] and md5.hexdigest() != f["md5"]:
                    raise BackupError("The download was damaged. Try again.")
                if is_encrypted(got):
                    s = self.state

                    def key_for(salt: bytes) -> bytes:
                        if passphrase:
                            return make_key(passphrase, salt)
                        if s.get("salt") == salt.hex():
                            return bytes.fromhex(s["key"])
                        raise BackupError("This backup needs its passphrase.")

                    plain = Path(tmp) / "plain"
                    decrypt(got, plain, key_for)
                    got = plain
                shutil.rmtree(tmpdir, ignore_errors=True)
                n = unpack(got, tmpdir)
            pending = self.cfg.data_dir / ".restore-pending"
            shutil.rmtree(pending, ignore_errors=True)
            tmpdir.rename(pending)
            return n
        except httpx.HTTPError:
            raise BackupError("Couldn't reach Google Drive.")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
            self.doing = ""
            self.lock.release()

    def cancel_restore(self) -> None:
        shutil.rmtree(self.cfg.data_dir / ".restore-pending", ignore_errors=True)


# ---------------------------------------------------------------------------- routes

def register(app, cfg, *, managed: bool, own_page) -> DriveBackup:
    B = DriveBackup(cfg)
    app.state.backup = B

    @app.get("/api/backup")
    def backup_status():
        return B.status()

    @app.get("/api/backup/list")
    def backup_list():
        try:
            return B.list()
        except BackupError as e:
            raise HTTPException(400, str(e))
        except httpx.HTTPError:
            raise HTTPException(400, "Couldn't reach Google Drive.")

    @app.post("/api/backup/{action}")
    def backup_action(action: str, request: Request, body: dict | None = None):
        own_page(request)
        body = body or {}
        try:
            if action == "connect":
                return {"url": B.connect()}
            if action == "cancel":
                B.cancel_connect()
            elif action == "disconnect":
                B.disconnect()
            elif action == "run":
                return B.run()
            elif action == "auto":
                B.set_auto(bool(body.get("on")))
            elif action == "passphrase":
                B.set_passphrase(str(body.get("text") or ""))
            elif action == "restore":
                return {"ok": True, "files": B.fetch_restore(str(body.get("id") or ""), str(body.get("passphrase") or ""))}
            elif action == "cancel-restore":
                B.cancel_restore()
            else:
                raise HTTPException(404, "unknown action")
        except BackupError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    def weekly():
        time.sleep(60)  # let the app start first
        while True:
            try:
                if B.due():
                    B.run()
            except Exception:
                pass  # the reason is kept in the status and shown in the app
            time.sleep(15 * 60)

    if managed:
        threading.Thread(target=weekly, daemon=True).start()
    return B
