"""Sync with any Moodle site, through Moodle's official web-service API.

This is the same API the Moodle phone app uses. One token (kept in data/moodle.json on your machine) lets
UniHarness:
- list your courses and map each one to a UniHarness course,
- download new or changed course files (lecture PDFs, homework, past exams) into that course's
  materials/moodle/ folder, then add them to memory,
- collect assignment and quiz deadlines (the homework agent and the deadline list use them).

Getting a token:
- username + password: exchanged once at <site>/login/token.php (service moodle_mobile_app). The password goes
  straight to the Moodle site and is never stored.
- a token pasted from Moodle's Preferences → Security keys page,
- or the moodlemobile://token=… link that the site's single sign-on returns (see the in-app help).
"""

from __future__ import annotations

import base64
import html
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

import httpx

from .store import read_json, slugify, write_json

SERVICE = "moodle_mobile_app"
KEEP_EXT = {".pdf", ".txt", ".md", ".py", ".m", ".ipynb", ".csv", ".tex", ".png", ".jpg", ".jpeg", ".docx", ".pptx", ".xlsx", ".zip", ".c", ".h", ".cpp", ".mat"}
MAX_FILE = 60 * 1024 * 1024


class MoodleError(RuntimeError):
    pass


class BotBlocked(MoodleError):
    """The site's bot protection (e.g. a CAPTCHA gateway) answered instead of Moodle. We don't try to get around it."""


BOT_MARKERS = ("captcha", "perfdrive", "radware", "bot manager", "cf-challenge", "are you a robot")


def _flat(params: dict, prefix: str = "") -> list[tuple[str, str]]:
    """Moodle's REST format: arrays as key[0]=…, dicts as key[name]=…"""
    out = []
    for k, v in params.items():
        key = f"{prefix}[{k}]" if prefix else str(k)
        if isinstance(v, dict):
            out += _flat(v, key)
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                out += _flat({str(i): x}, key) if isinstance(x, (dict, list)) else [(f"{key}[{i}]", str(x))]
        elif isinstance(v, bool):
            out.append((key, "1" if v else "0"))
        elif v is not None:
            out.append((key, str(v)))
    return out


def normalise_site(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        raise MoodleError("Enter your Moodle site's address first (e.g. https://moodle.example.edu).")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return re.sub(r"/(login|my|course)(/.*)?$", "", url)


def token_from_password(site: str, username: str, password: str, client: httpx.Client | None = None) -> str:
    c = client or httpx.Client(timeout=30, follow_redirects=True)
    r = c.post(f"{normalise_site(site)}/login/token.php", data={"username": username, "password": password, "service": SERVICE},
               headers={"User-Agent": UA})
    d = _json_or_none(r)
    if d is None:
        raise MoodleError("The site didn't answer like a Moodle server: " + describe_page(r))
    if d.get("token"):
        return d["token"]
    err = d.get("error") or d.get("errorcode") or "login failed"
    if d.get("errorcode") in ("enablewsdescription", "servicenotavailable"):
        err = ("This Moodle site has the mobile web services turned off for students, so UniHarness can't connect "
               "directly. Use the Moodle app's token, or download files manually.")
    raise MoodleError(err)


def token_from_sso_link(link: str, site: str | None = None, passport: str | None = None) -> str:
    """moodlemobile://token=BASE64(signature:::token[:::privatetoken]) -> token.

    With the passport we sent, the signature is checked (md5(siteurl + passport)), so a link that didn't come from
    this sign-in can't plant a token."""
    m = re.search(r"token=([A-Za-z0-9+/=_-]+)", link.strip())
    if not m:
        raise MoodleError("That doesn't look like a moodlemobile://token=… link.")
    raw = m.group(1)
    try:
        dec = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode()
    except Exception:
        raise MoodleError("Couldn't decode the token in that link.")
    parts = dec.split(":::")
    if len(parts) < 2 or not parts[1]:
        raise MoodleError("Couldn't find a token in that link.")
    if site and passport:
        import hashlib

        base = normalise_site(site)
        ok = {hashlib.md5((u + passport).encode()).hexdigest() for u in (base, base + "/", base.replace("https://", "http://"))}
        if parts[0] not in ok:
            raise MoodleError("That sign-in link doesn't match the sign-in UniHarness started. Start it again from the app.")
    return parts[1]


# --------------------------------------------------------------------------- one-click SSO on Linux
DESKTOP_NAME = "uniharness-moodle.desktop"


def _q(p: str) -> str:
    """Quote a path for a .desktop Exec line."""
    return '"' + p + '"' if any(c in p for c in " \t'") else p


def install_url_handler(python: str, data_dir: str | None = None) -> dict:
    """Register UniHarness as the handler for moodlemobile:// links (Linux desktops), so the token that Moodle's
    single sign-on hands to "the Moodle app" comes straight back here."""
    import platform
    import shutil
    import subprocess

    if platform.system() != "Linux":
        return {"ok": False, "reason": f"automatic sign-in hand-off isn't set up for {platform.system()} yet: paste the link instead"}
    apps = Path.home() / ".local/share/applications"
    apps.mkdir(parents=True, exist_ok=True)
    (apps / DESKTOP_NAME).write_text(
        "[Desktop Entry]\nType=Application\nName=UniHarness (Moodle sign-in)\n"
        f"Exec={('env UNIHARNESS_DATA=' + _q(str(data_dir)) + ' ') if data_dir else ''}{_q(python)} -m uniharness moodle-callback %u\nMimeType=x-scheme-handler/moodlemobile;\nNoDisplay=true\nTerminal=false\n",
        encoding="utf-8")
    done = []
    for cmd in (["xdg-mime", "default", DESKTOP_NAME, "x-scheme-handler/moodlemobile"], ["update-desktop-database", str(apps)]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, timeout=15, capture_output=True)
                done.append(cmd[0])
            except Exception:
                pass
    return {"ok": "xdg-mime" in done, "reason": "" if "xdg-mime" in done else "xdg-mime not found: paste the link instead"}


UA = "Mozilla/5.0 (Linux) UniHarness MoodleMobile"


def _json_or_none(r):
    try:
        return r.json()
    except ValueError:
        return None


BOT_MSG = ("This Moodle site's bot protection (a CAPTCHA gateway) blocks programs from its data address, so UniHarness can't sync "
           "directly. It won't try to get around that. Add files yourself (+ files, or the watched folder), or ask the Moodle "
           "team whether student app access can be allowed.")


def is_bot_wall(r) -> bool:
    hops = " ".join(str(h.headers.get("location", "")) for h in r.history)
    low = (str(r.url) + " " + str(r.headers.get("location", "")) + " " + hops + " " + r.text[:4000]).lower()
    return any(m in low for m in BOT_MARKERS)


def describe_page(r, token: str = "") -> str:
    """Explain a non-JSON answer: where we ended up, the page title, any redirects (token blanked out)."""
    hide = lambda u: str(u).replace(token, "•••") if token else str(u)  # noqa: E731
    hops = [f"{h.status_code} → {hide(h.headers.get('location', ''))}" for h in r.history]
    m = re.search(r"<title[^>]*>(.*?)</title>", r.text[:20000], re.S | re.I)
    title = html.unescape(m.group(1)).strip()[:80] if m else ""
    final = hide(re.sub(r"wstoken=[^&]+", "wstoken=•••", str(r.url)))
    hint = ""
    low = (final + " " + title + " " + r.text[:3000]).lower()
    if any(k in low for k in ("login", "signin", "sign in", "saml", "microsoftonline", "adfs", "התחבר")):
        hint = " It landed on a sign-in page: the web-service address seems to sit behind the university login."
    elif "maintenance" in low or "תחזוקה" in low:
        hint = " The site looks like it's in maintenance."
    return (f"got a web page instead of data (HTTP {r.status_code}, {r.headers.get('content-type', '?')}, page '{title or 'no title'}', "
            f"at {final}{', redirects: ' + '; '.join(hops) if hops else ''}).{hint}")


class Moodle:
    def __init__(self, site: str, token: str, client: httpx.Client | None = None):
        self.site, self.token = normalise_site(site), token
        self.c = client or httpx.Client(timeout=60, follow_redirects=True)
        self._info: dict | None = None

    def call(self, fn: str, **params):
        pairs = [("wstoken", self.token), ("wsfunction", fn), ("moodlewsrestformat", "json"), *_flat(params)]
        url = f"{self.site}/webservice/rest/server.php"
        r = self.c.post(url, content=urlencode(pairs), headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA})
        d = _json_or_none(r)
        if d is None and is_bot_wall(r):
            raise BotBlocked(BOT_MSG)
        if d is None:  # some gateways mangle POSTs: Moodle accepts the same call as a GET
            r = self.c.get(url, params=pairs, headers={"User-Agent": UA})
            d = _json_or_none(r)
            if d is None and is_bot_wall(r):
                raise BotBlocked(BOT_MSG)
        if d is None:
            raise MoodleError(f"{fn}: {describe_page(r, self.token)}")
        if isinstance(d, dict) and d.get("exception"):
            code = d.get("errorcode", "")
            if code in ("invalidtoken", "accessexception"):
                raise MoodleError("The Moodle token is no longer valid: reconnect.")
            raise MoodleError(f"{fn}: {d.get('message', code)}")
        return d

    def info(self) -> dict:
        if self._info is None:
            self._info = self.call("core_webservice_get_site_info")
        return self._info

    def courses(self) -> list[dict]:
        uid = self.info()["userid"]
        out = self.call("core_enrol_get_users_courses", userid=uid)
        return [{"id": c["id"], "name": html.unescape(c.get("fullname", "")), "short": html.unescape(c.get("shortname", "")),
                 "end": c.get("enddate") or 0, "hidden": bool(c.get("hidden"))} for c in out]

    def files(self, course_id: int) -> list[dict]:
        out = []
        for sec in self.call("core_course_get_contents", courseid=course_id):
            sname = html.unescape(sec.get("name") or f"Section {sec.get('section', '')}")
            for mod in sec.get("modules", []):
                for f in mod.get("contents", []) or []:
                    if f.get("type") != "file" or not f.get("fileurl"):
                        continue
                    out.append({"url": f["fileurl"], "name": f.get("filename", "file"), "section": sname,
                                "module": html.unescape(mod.get("name", "")), "modified": f.get("timemodified") or 0,
                                "size": f.get("filesize") or 0, "path": (f.get("filepath") or "/").strip("/")})
        return out

    def assignments(self, course_ids: list[int]) -> list[dict]:
        if not course_ids:
            return []
        d = self.call("mod_assign_get_assignments", courseids=course_ids)
        out = []
        for c in d.get("courses", []):
            for a in c.get("assignments", []):
                out.append({"id": a["id"], "cmid": a.get("cmid"), "course": c["id"], "name": html.unescape(a.get("name", "")),
                            "due": a.get("duedate") or 0, "intro": strip_html(a.get("intro", "")),
                            "files": [{"url": f["fileurl"], "name": f.get("filename", "file"), "modified": f.get("timemodified") or 0,
                                       "size": f.get("filesize") or 0} for f in a.get("introattachments", []) or [] if f.get("fileurl")]})
        return out

    def upcoming(self, days: int = 60) -> list[dict]:
        now = int(time.time())
        try:
            d = self.call("core_calendar_get_action_events_by_timesort", timesortfrom=now - 86400, timesortto=now + days * 86400, limitnum=50)
        except MoodleError:
            return []
        return [{"name": html.unescape(e.get("name", "")), "due": e.get("timesort") or e.get("timestart") or 0,
                 "course": (e.get("course") or {}).get("id"), "module": e.get("modulename", ""), "url": e.get("url", "")}
                for e in d.get("events", [])]

    def download(self, url: str) -> bytes:
        u = url.replace("/pluginfile.php", "/webservice/pluginfile.php") if "/webservice/pluginfile.php" not in url else url
        sep = "&" if "?" in u else "?"
        with self.c.stream("GET", f"{u}{sep}token={self.token}", headers={"User-Agent": UA}) as r:
            if r.status_code != 200:
                raise MoodleError(f"download failed (HTTP {r.status_code})")
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > MAX_FILE:
                    raise MoodleError("file too large")
        if buf[:1] == b"{" and b'"error' in bytes(buf[:200]):
            raise MoodleError("the site refused the download")
        return bytes(buf)


def strip_html(s: str) -> str:
    s = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(s)).strip()


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w.\- ()֐-׿]+", "_", name).strip(" ._") or "file"
    return name[:120]


# ============================================================================ local state & sync
class MoodleSync:
    """Connection state in data/moodle.json, plus the sync from Moodle into UniHarness courses."""

    _lock = threading.Lock()

    def __init__(self, cfg, client: httpx.Client | None = None):
        self.cfg = cfg
        self.path = Path(cfg.data_dir) / "moodle.json"
        self.client = client
        self.state = read_json(self.path, {})

    def save(self):
        write_json(self.path, self.state)

    @property
    def connected(self) -> bool:
        return bool(self.state.get("token"))

    def api(self) -> Moodle:
        if not self.connected:
            raise MoodleError("Not connected to Moodle yet.")
        return Moodle(self.state["site"], self.state["token"], self.client)

    def connect(self, site: str, token: str) -> dict:
        m = Moodle(site, token, self.client)
        try:
            info = m.info()
        except BotBlocked:
            self.state["blocked"] = time.time()
            self.save()
            raise
        except MoodleError:
            self.state.setdefault("sso", {})["failed_token"] = token  # kept locally so `uniharness moodle-debug` can check it
            self.state["sso"]["site"] = m.site
            self.save()
            raise
        self.state.pop("sso", None)
        self.state = {"site": m.site, "token": token, "user": info.get("fullname", ""), "sitename": html.unescape(info.get("sitename", "")),
                      "userid": info.get("userid"), "mapping": self.state.get("mapping", {}), "files": self.state.get("files", {}),
                      "connected_at": time.time()}
        self.save()
        return self.status()

    def disconnect(self):
        keep = {k: self.state[k] for k in ("mapping", "files") if k in self.state}
        self.state = keep
        self.save()

    def status(self) -> dict:
        s = self.state
        return {"connected": self.connected, "site": s.get("site", ""), "user": s.get("user", ""), "sitename": s.get("sitename", ""),
                "mapping": s.get("mapping", {}), "last_sync": s.get("last_sync"), "last_result": s.get("last_result"),
                "blocked": bool(s.get("blocked"))}

    def set_mapping(self, mapping: dict) -> None:
        """{moodle_course_id: uniharness_slug or "" (don't sync)}"""
        self.state["mapping"] = {str(k): v for k, v in mapping.items() if v}
        self.save()

    def sync(self, materials, learner, progress=None) -> dict:
        """Pull files and deadlines for every mapped course. Returns {courses: {slug: [new files]}, deadlines, errors}."""
        with self._lock:
            m = self.api()
            try:
                m.info()
            except BotBlocked:
                self.state["blocked"] = time.time()  # no automatic retries against the bot wall
                self.save()
                raise
            mapping = self.state.get("mapping", {})
            seen = self.state.setdefault("files", {})
            result = {"files": {}, "deadlines": 0, "errors": []}
            ids = [int(k) for k in mapping]
            names = {c["id"]: c["name"] for c in m.courses()}
            for n, cid in enumerate(ids):
                slug = mapping[str(cid)]
                if not materials.exists(slug):
                    slug = materials.create(names.get(cid, slug))
                    mapping[str(cid)] = slug
                if progress:
                    progress(n, len(ids), names.get(cid, slug))
                try:
                    items = m.files(cid)
                except MoodleError as e:
                    result["errors"].append(f"{names.get(cid, cid)}: {e}")
                    continue
                for f in items:
                    rel = self._fetch(m, f, slug, ["materials", "moodle", _safe_name(f["section"])], materials, seen, result)
                    if rel:
                        result["files"].setdefault(slug, []).append(rel)
            # deadlines: assignments (with their attachments) and calendar events
            try:
                assigns = m.assignments(ids)
            except MoodleError as e:
                assigns = []
                result["errors"].append(str(e))
            by_course: dict[str, list] = {}
            for a in assigns:
                slug = mapping.get(str(a["course"]))
                if not slug:
                    continue
                files = []
                for f in a["files"]:
                    rel = self._fetch(m, {**f, "section": "assignments"}, slug, ["materials", "moodle", "assignments", _safe_name(a["name"])],
                                      materials, seen, result)
                    if rel:
                        result["files"].setdefault(slug, []).append(rel)
                    files.append(rel or seen.get(f["url"], {}).get("path"))
                by_course.setdefault(slug, []).append({"id": f"moodle-assign-{a['id']}", "kind": "assignment", "title": a["name"],
                                                       "due": a["due"], "text": a["intro"][:4000], "files": [x for x in files if x],
                                                       "url": f"{m.site}/mod/assign/view.php?id={a['cmid']}" if a.get("cmid") else ""})
            for e in m.upcoming():
                slug = mapping.get(str(e["course"]))
                if slug and e["module"] != "assign":
                    by_course.setdefault(slug, []).append({"id": f"moodle-event-{slugify(e['name'])}-{e['due']}", "kind": e["module"] or "event",
                                                           "title": e["name"], "due": e["due"], "text": "", "files": [], "url": e["url"]})
            for slug, items in by_course.items():
                c = learner.course(slug)
                old = {d["id"]: d for d in c.get("deadlines", [])}
                for it in items:
                    keep = old.get(it["id"], {})
                    old[it["id"]] = {**it, "status": keep.get("status", "open"), "homework": keep.get("homework")}
                    result["deadlines"] += 1
                c["deadlines"] = sorted(old.values(), key=lambda d: d.get("due") or 0)
            learner.save()
            self.state["mapping"] = mapping
            self.state["last_sync"] = time.time()
            self.state["last_result"] = {"files": sum(len(v) for v in result["files"].values()), "deadlines": result["deadlines"],
                                         "errors": result["errors"][:5]}
            self.save()
            return result

    def _fetch(self, m: Moodle, f: dict, slug: str, sub: list[str], materials, seen: dict, result: dict) -> str | None:
        """Download a file if it's new or changed; returns its course-relative path if downloaded."""
        name = _safe_name(f["name"])
        if Path(name).suffix.lower() not in KEEP_EXT or (f.get("size") or 0) > MAX_FILE:
            return None
        prev = seen.get(f["url"])
        if prev and prev.get("modified") == f.get("modified") and (materials.root / slug / prev["path"]).exists():
            return None
        dest_dir = materials.root / slug / Path(*sub)
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            data = m.download(f["url"])
        except MoodleError as e:
            result["errors"].append(f"{f['name']}: {e}")
            return None
        (dest_dir / name).write_bytes(data)
        rel = str((dest_dir / name).relative_to(materials.root / slug))
        seen[f["url"]] = {"path": rel, "modified": f.get("modified"), "course": slug}
        return rel


def upcoming_deadlines(learner, days: int = 21, course: str | None = None) -> list[dict]:
    """Open deadlines (from Moodle and from homework you added) in the next `days`, soonest first."""
    now = time.time()
    out = []
    for slug, c in learner.data.get("courses", {}).items():
        if course and slug != course:
            continue
        for d in c.get("deadlines", []):
            due = d.get("due") or 0
            if d.get("status") == "done" or not due or due < now - 86400 or due > now + days * 86400:
                continue
            out.append({**d, "course": slug})
    return sorted(out, key=lambda d: d["due"])


def sso_launch_url(site: str, passport: str | None = None) -> str:
    return f"{normalise_site(site)}/admin/tool/mobile/launch.php?" + urlencode(
        {"service": SERVICE, "passport": passport or str(int(time.time())), "urlscheme": "moodlemobile"})


def parse_query(url: str) -> dict:
    return dict(parse_qsl(urlparse(url).query))


def debug_report(cfg, client: httpx.Client | None = None) -> str:
    """`uniharness moodle-debug`: what does Moodle's web-service address answer? (token blanked out; safe to share)"""
    L = MoodleSync(cfg, client)
    tok = L.state.get("token") or (L.state.get("sso") or {}).get("failed_token")
    site = L.state.get("site") or (L.state.get("sso") or {}).get("site")
    if not site:
        return "No Moodle site set yet: connect from the app first."
    c = client or httpx.Client(timeout=30, follow_redirects=True)
    lines = [f"site: {site}", f"have a key: {'yes' if tok else 'no (sign in from the app first)'}"]
    tests = [("GET", f"{site}/login/token.php?service={SERVICE}", None),
             ("GET", f"{site}/webservice/rest/server.php?wsfunction=core_webservice_get_site_info&moodlewsrestformat=json&wstoken={tok or 'x'}", None),
             ("POST", f"{site}/webservice/rest/server.php", {"wstoken": tok or "x", "wsfunction": "core_webservice_get_site_info", "moodlewsrestformat": "json"}),
             ("GET", f"{site}/lib/ajax/service-nologin.php", None)]
    for method, url, data in tests:
        try:
            r = c.request(method, url, data=data, headers={"User-Agent": UA})
            j = _json_or_none(r)
            shown = re.sub(r"wstoken=[^&]+", "wstoken=•••", url)
            if j is not None:
                j = {k: v for k, v in j.items() if k in ("errorcode", "error", "exception", "message", "sitename", "release", "version")} if isinstance(j, dict) else str(j)[:120]
                lines.append(f"{method} {shown}\n   → HTTP {r.status_code} JSON {j}")
            else:
                lines.append(f"{method} {shown}\n   → {describe_page(r, tok or '')}")
        except Exception as e:
            lines.append(f"{method} {url.split('?')[0]}\n   → failed: {e}")
    return "\n".join(lines)

