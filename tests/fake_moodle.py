"""A tiny fake Moodle (web services + token.php + pluginfile) for tests."""

import base64
import time

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, Response

NOW = int(time.time())
FILES = {
    "/webservice/pluginfile.php/11/mod_resource/content/1/lecture1.pdf": b"%PDF-1.4 fake lecture about Fourier series",
    "/webservice/pluginfile.php/12/mod_resource/content/3/hw1.pdf": b"%PDF-1.4 fake homework 1",
    "/webservice/pluginfile.php/13/mod_assign/intro/hw2.pdf": b"%PDF-1.4 fake homework 2 attachment",
}


def make_fake_moodle(state=None):
    st = state if state is not None else {"modified": 100}
    app = FastAPI()

    @app.post("/login/token.php")
    def token(username: str = Form(...), password: str = Form(...), service: str = Form(...)):
        if username == "student" and password == "pw" and service == "moodle_mobile_app":
            return {"token": "TOKEN123", "privatetoken": None}
        return {"error": "Invalid login, please try again", "errorcode": "invalidlogin"}

    @app.post("/webservice/rest/server.php")
    async def rest(request: Request):
        form = dict(await request.form())
        if form.get("wstoken") != "TOKEN123":
            return {"exception": "moodle_exception", "errorcode": "invalidtoken", "message": "Invalid token"}
        fn = form["wsfunction"]
        base = str(request.base_url).rstrip("/")
        if fn == "core_webservice_get_site_info":
            return {"userid": 7, "fullname": "Test Student", "sitename": "Moodle &amp; co"}
        if fn == "core_enrol_get_users_courses":
            return [{"id": 101, "fullname": "Signals and Systems", "shortname": "83-312"},
                    {"id": 102, "fullname": "Electronics 1", "shortname": "83-221"}]
        if fn == "core_course_get_contents":
            if form["courseid"] != "101":
                return []
            return [{"name": "Week 1", "section": 1, "modules": [
                {"name": "Lecture 1", "contents": [{"type": "file", "filename": "lecture1.pdf", "fileurl": base + "/webservice/pluginfile.php/11/mod_resource/content/1/lecture1.pdf", "timemodified": st["modified"], "filesize": 40}]},
                {"name": "HW 1", "contents": [{"type": "file", "filename": "hw1.pdf", "fileurl": base + "/webservice/pluginfile.php/12/mod_resource/content/3/hw1.pdf", "timemodified": 100, "filesize": 30}]},
                {"name": "Zoom link", "contents": [{"type": "url", "filename": "zoom", "fileurl": "https://zoom.us/x"}]},
                {"name": "Recording", "contents": [{"type": "file", "filename": "rec.mp4", "fileurl": base + "/webservice/pluginfile.php/14/x/rec.mp4", "timemodified": 1, "filesize": 10}]},
            ]}]
        if fn == "mod_assign_get_assignments":
            return {"courses": [{"id": 101, "assignments": [{"id": 5, "cmid": 55, "name": "HW 2: Convolution", "duedate": NOW + 3 * 86400,
                     "intro": "<p>Solve problems <b>1-4</b>.</p>", "introattachments": [{"filename": "hw2.pdf", "fileurl": base + "/webservice/pluginfile.php/13/mod_assign/intro/hw2.pdf", "timemodified": 100, "filesize": 30}]}]}]}
        if fn == "core_calendar_get_action_events_by_timesort":
            return {"events": [{"name": "Quiz 1 closes", "timesort": NOW + 5 * 86400, "course": {"id": 101}, "modulename": "quiz", "url": base + "/mod/quiz/view.php?id=9"},
                               {"name": "HW 2: Convolution is due", "timesort": NOW + 3 * 86400, "course": {"id": 101}, "modulename": "assign"}]}
        return {"exception": "x", "errorcode": "nofn", "message": f"unknown {fn}"}

    @app.get("/webservice/pluginfile.php/{rest:path}")
    def pluginfile(rest: str, token: str = ""):
        if token != "TOKEN123":
            return JSONResponse({"error": "bad token"}, 403)
        data = FILES.get("/webservice/pluginfile.php/" + rest)
        return Response(data, media_type="application/pdf") if data else Response(status_code=404)

    return app


def sso_link(token="TOKEN123"):
    return "moodlemobile://token=" + base64.b64encode(f"sig:::{token}:::priv".encode()).decode()
