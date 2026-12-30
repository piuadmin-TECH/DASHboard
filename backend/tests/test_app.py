import io
import json
import os
import re
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import openpyxl
import pytest
from docx import Document
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))
import areas, auth, backup, db, drafts, google_login, main, move_to_mongodb, rules, seed, summary  # noqa: E402

PW = "sample-password"
# The tests use the MongoDB of MONGODB_URL, or the one on this computer, in databases of their own. They never open "alphanode".
SERVER = db.url()
NAME = f"alphanode_test_{os.getpid()}"
os.environ["MONGODB_URL"] = urlunsplit(urlsplit(SERVER)._replace(path=f"/{NAME}"))


def fresh():
    db.client().drop_database(NAME)
    db.init()


@pytest.fixture(scope="session", autouse=True)
def close_at_the_end():
    yield
    db.client().drop_database(NAME)
    db.close()


SHARED = areas.FIRST


@pytest.fixture(autouse=True)
def no_shared_districts(monkeypatch):
    """Most tests have one form for each district."""
    monkeypatch.setattr(areas, "FIRST", Path("no-such-file"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("ALPHANODE_EXCEL", str(tmp_path / "excel"))
    fresh()
    with db.tx() as c:
        seed.sample(c, PW)

    def login(user, password=PW):
        s = TestClient(main.app, headers={"x-alphanode": "1"})
        s.status = s.post("/api/sign-in", json={"id": user, "password": password}).status_code
        return s
    return login


W = {"period": rules.current_period()}


def form(s, d):
    return s.get(f"/api/forms/{d}", params=W).json()


def approve_points(s, d):
    """Approves each finished topic, as a ZIC or GM has to before the form can go on."""
    f = form(s, d)
    if f["can_edit"] and f["can_mark"]:
        save(s, d, marks={i: "ok" for i, a in enumerate(f["answers"]) if rules.is_done(a) and i not in f["locked"]})


def act(s, d, action, note=""):
    if action in ("accept", "approve"):
        approve_points(s, d)
    return move(s, d, action, note)


def move(s, d, action, note=""):
    return s.post(f"/api/forms/{d}/action", params=W, json={"version": form(s, d)["version"], "action": action, "note": note})


def save(s, d, **body):
    return s.patch(f"/api/forms/{d}", params=W, json={"version": form(s, d)["version"], "topics": len(rules.TOPICS), **body})


def good(d, text="Fine"):
    return {"acs": [rules.ACS[d][0]], "score": -1, "title": "Heading", "details": text, "none": False}


def test_whole_process(world):
    aic, zic, gm = world("AIC-007"), world("ZIC-02"), world("GM-01")
    assert act(aic, "Bundi", "submit").status_code == 422
    assert save(aic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED}).status_code == 200
    assert form(zic, "Bundi")["answers"] is None  # a draft is private
    assert form(zic, "Bundi")["done"] == len(rules.TOPICS)  # but the number of finished topics is shown
    assert act(aic, "Bundi", "submit").json()["stage"] == "zic"
    assert save(aic, "Bundi", answers={0: good("Bundi")}).status_code == 409
    save(zic, "Bundi", remarks={10: "Name the villages."})
    assert "ZIC" not in form(aic, "Bundi")["remarks"].get("10", {})  # not shown until returned
    assert act(zic, "Bundi", "return_aic").status_code == 422  # a remark is needed
    assert act(zic, "Bundi", "return_aic", "Fix 11").json()["stage"] == "returned_aic"
    assert form(aic, "Bundi")["remarks"]["10"]["ZIC"] == "Name the villages."
    act(aic, "Bundi", "submit")
    act(zic, "Bundi", "accept")
    before = form(gm, "Bundi")["answers"][5]
    save(gm, "Bundi", answers={5: good("Bundi", "GM text")})
    after = form(gm, "Bundi")["answers"][5]
    assert after["details"] == "GM text" and after["original"]["details"] == before["details"]
    assert act(gm, "Bundi", "return_zic", "Check").json()["stage"] == "returned_zic"
    act(zic, "Bundi", "accept")
    assert act(gm, "Bundi", "approve").json()["stage"] == "approved"
    row = next(r for r in gm.get("/api/approved", params=W).json() if r["district"] == "Bundi")
    assert (row["filled_by"], row["accepted_by"], row["approved_by"], row["edits"]) == ("AIC-007", "ZIC-02", "GM-01", 1)
    assert act(gm, "Bundi", "reject", "x").status_code == 409


def test_gm_can_reject_and_send_to_aic(world):
    gm = world("GM-01")
    assert act(gm, "Jhalawar", "return_aic", "Redo").json()["stage"] == "returned_aic"
    act(world(form(world("ADM-01"), "Jhalawar")["aic"]), "Jhalawar", "submit")
    act(world("ZIC-02"), "Jhalawar", "accept")
    assert act(gm, "Jhalawar", "reject").status_code == 422
    assert act(gm, "Jhalawar", "reject", "Wrong period").json()["stage"] == "rejected"


def test_people_only_reach_their_own_districts(world):
    aic, zic = world("AIC-007"), world("ZIC-02")
    assert {f["district"] for f in aic.get("/api/forms", params=W).json()} == {"Kota", "Bundi"}
    assert {f["district"] for f in zic.get("/api/forms", params=W).json()} == {"Kota", "Bundi", "Baran", "Jhalawar"}
    assert aic.get("/api/forms/Jaipur", params=W).status_code == 404
    assert zic.patch("/api/forms/Jaipur", params=W, json={"version": 1}).status_code == 404
    assert zic.get("/api/export", params={**W, "format": "xlsx", "district": "Jaipur"}).status_code == 404
    assert {r["district"] for r in zic.get("/api/trend", params=W).json()} <= {"Kota", "Bundi", "Baran", "Jhalawar"}
    assert save(zic, "Jhalawar", answers={0: good("Jhalawar")}).status_code == 409  # the GM has it now
    assert act(zic, "Kota", "approve").status_code == 403
    for path in ("/api/users", "/api/approved"):
        assert aic.get(path, params=W).status_code == 403
    assert aic.get("/api/users").status_code == zic.get("/api/users").status_code == 403


def test_old_copy_cannot_overwrite(world):
    a = world("AIC-007")
    v = form(a, "Bundi")["version"]
    body = {"version": v, "topics": len(rules.TOPICS), "answers": {0: good("Bundi")}}
    assert a.patch("/api/forms/Bundi", params=W, json=body).status_code == 200
    assert a.patch("/api/forms/Bundi", params=W, json=body).status_code == 409


def test_bad_answers_are_refused(world):
    a = world("AIC-007")
    for bad in ({"score": 5}, {"score": True}, {"acs": [1]}, {"change": "x"}, {"details": 4}, {"title": 4}, {"score": [1, 1]}):
        assert save(a, "Bundi", answers={0: {**good("Bundi"), **bad}}).status_code == 422, bad
    assert save(a, "Bundi", answers={99: good("Bundi")}).status_code == 422


def test_sign_in_and_accounts(world):
    assert world("AIC-007", "wrong").status == 401
    assert world("NOBODY").status == 401
    assert TestClient(main.app).post("/api/sign-in", json={"id": "GM-01", "password": PW}).status_code == 403  # no header
    for _ in range(5):
        world("GM-01", "wrong")
    assert world("GM-01").status == 401  # locked
    adm = world("ADM-01")
    made = adm.post("/api/users", json={"id": "aic-900", "role": "AIC"}).json()
    adm.patch("/api/users/AIC-900", json={"districts": ["Kota"]})
    new = world("AIC-900", made["password"])
    assert new.get("/api/forms", params=W).status_code == 403  # temporary password first
    assert new.post("/api/password", json={"current": made["password"], "new": "a-new-password"}).status_code == 200
    assert [f["district"] for f in new.get("/api/forms", params=W).json()] == ["Kota"]
    old = world("AIC-007")
    assert old.get("/api/me").json()["districts"] == ["Bundi"]  # Kota moved
    adm.patch("/api/users/AIC-900", json={"active": False})
    assert new.get("/api/me").status_code == 401
    assert adm.patch("/api/users/ADM-01", json={"active": False}).status_code == 422


def test_downloads(world):
    a = world("AIC-007")
    save(a, "Bundi", answers={0: good("Bundi", "=1+1")})
    q = {**W, "district": "Bundi"}
    x = a.get("/api/export", params={**q, "format": "xlsx"})
    sheet = openpyxl.load_workbook(io.BytesIO(x.content)).active
    assert sheet.max_row == 1 + len(rules.TOPICS) and sheet["K2"].value == "=1+1" and sheet["K2"].data_type == "s"
    w = Document(io.BytesIO(a.get("/api/export", params={**q, "format": "docx"}).content))
    assert len(w.tables[0].rows) == 1 + len(rules.TOPICS) and "बूंदी" in w.paragraphs[0].text
    assert world("ZIC-02").get("/api/export", params={**q, "format": "docx"}).status_code == 404


def test_compared_with_last_time_is_kept_but_not_shown(world):
    a = world("AIC-007")
    save(a, "Bundi", answers={0: {**good("Bundi"), "change": "Worse"}})  # as saved before the question was removed
    assert form(a, "Bundi")["answers"][0]["change"] == "Worse"
    q = {**W, "district": "Bundi"}
    sheet = openpyxl.load_workbook(io.BytesIO(a.get("/api/export", params={**q, "format": "xlsx"}).content)).active
    table = Document(io.BytesIO(a.get("/api/export", params={**q, "format": "docx"}).content)).tables[0]
    shown = [str(v) for row in sheet.values for v in row] + [c.text for row in table.rows for c in row.cells]
    assert not {"पिछली बार से", "बेहतर", "वैसा ही", "बदतर", "Worse"} & set(shown)
    assert sheet.max_column == 12 and len(table.columns) == 6


def test_every_level_can_fill_remark_and_move_on(world):
    aic, zic, gm = world("AIC-007"), world("ZIC-02"), world("GM-01")
    # AIC fills and submits, and cannot write remarks
    assert save(aic, "Bundi", remarks={0: "x"}).status_code == 403
    save(aic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    act(aic, "Bundi", "submit", "Please check")
    assert form(zic, "Bundi")["history"][-1]["note"] == ""
    # ZIC changes an answer, remarks and accepts
    save(zic, "Bundi", answers={9: good("Bundi", "ZIC text")}, remarks={9: "ZIC note"})
    a = form(zic, "Bundi")["answers"][9]
    assert (a["edited_by"], a["original"]["details"]) == ("ZIC", "Fine")
    act(zic, "Bundi", "accept")
    # GM changes it again; the AIC's own words are still the original
    save(gm, "Bundi", answers={9: good("Bundi", "GM text")}, remarks={9: "GM note"})
    a = form(gm, "Bundi")["answers"][9]
    assert (a["edited_by"], a["original"]["details"]) == ("GM", "Fine")
    save(gm, "Bundi", answers={9: good("Bundi")})
    assert "edited_by" not in form(gm, "Bundi")["answers"][9]
    assert act(gm, "Bundi", "approve").json()["stage"] == "approved"
    assert form(aic, "Bundi")["remarks"]["9"] == {"ZIC": "ZIC note", "GM": "GM note"}


def test_zic_and_gm_can_fill_a_form_the_aic_did_not_send(world):
    aic, zic, gm = world("AIC-007"), world("ZIC-02"), world("GM-01")
    assert act(zic, "Bundi", "take").json()["stage"] == "zic"
    assert save(aic, "Bundi", answers={0: good("Bundi")}).status_code == 409
    assert act(zic, "Bundi", "accept").status_code == 422  # not finished yet
    save(zic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    assert "original" not in form(zic, "Bundi")["answers"][9]
    assert act(gm, "Bundi", "take").json()["stage"] == "gm"
    act(gm, "Bundi", "approve")
    row = next(r for r in gm.get("/api/approved", params=W).json() if r["district"] == "Bundi")
    assert row["approved_by"] == "GM-01" and row["filled_by"] and row["edits"] == 3
    other = world("ZIC-01").post("/api/forms/Bundi/action", params=W, json={"version": 1, "action": "take", "note": ""})
    assert other.status_code == 404
    assert act(aic, "Kota", "take").status_code == 403


def test_admin_can_do_everything(world):
    adm, aic, gm = world("ADM-01"), world("AIC-007"), world("GM-01")
    assert len(adm.get("/api/forms", params=W).json()) == len(rules.DISTRICTS)
    assert adm.get("/api/trend", params=W).json() == gm.get("/api/trend", params=W).json()
    # sees and fills the AIC's unsent form, and the AIC sees the change
    assert form(gm, "Bundi")["answers"] is None and form(adm, "Bundi")["answers"]
    save(adm, "Bundi", answers={i: good("Bundi", "Admin text") for i in seed.UNFILLED}, remarks={9: "Admin note"})
    assert form(aic, "Bundi")["answers"][9]["details"] == "Admin text"
    assert "9" not in form(aic, "Bundi")["remarks"] or "Admin" not in form(aic, "Bundi")["remarks"]["9"]
    # every step, one by one
    for action, note, stage in (("submit", "", "zic"), ("accept", "", "gm"), ("return_zic", "x", "returned_zic"),
                                ("return_aic", "x", "returned_aic"), ("submit", "", "zic"), ("reject", "x", "rejected"),
                                ("reopen", "x", "gm"), ("approve", "", "approved")):
        assert act(adm, "Bundi", action, note).json()["stage"] == stage, action
    # reopen an approved form: the old final copy is kept, and it can be approved again
    assert act(gm, "Bundi", "reopen", "x").status_code == 403
    assert act(adm, "Bundi", "reopen").status_code == 422
    act(adm, "Bundi", "reopen", "Wrong number")
    assert not [r for r in adm.get("/api/approved", params=W).json() if r["district"] == "Bundi"]
    with db.tx() as c:
        assert c.reopened_forms.count_documents({"district": "Bundi"}) == 1
    save(adm, "Bundi", answers={0: good("Bundi", "Fixed")})
    assert act(adm, "Bundi", "approve").json()["stage"] == "approved"
    assert form(aic, "Bundi")["remarks"]["9"]["Admin"] == "Admin note"
    # approve straight from the AIC's stage, and add another admin
    assert adm.post("/api/users", json={"id": "ADM-02", "role": "Super Admin"}).status_code == 200


def test_admin_approves_an_unsent_form_only_when_complete(world):
    adm = world("ADM-01")
    assert act(adm, "Bundi", "approve").status_code == 422
    save(adm, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    assert act(adm, "Bundi", "approve").json()["answers"][9]["details"] == "Fine"
    row = next(r for r in adm.get("/api/approved", params=W).json() if r["district"] == "Bundi")
    assert row["filled_by"] and row["approved_by"] == "ADM-01"


def news(s):
    return [(n["district"], n["action"], n["by_id"], n["seen"]) for n in s.get("/api/notifications").json()]


def test_notifications_reach_the_people_on_the_form(world):
    aic, zic, gm, other = world("AIC-007"), world("ZIC-02"), world("GM-01"), world("ZIC-01")
    save(aic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    act(aic, "Bundi", "submit")
    assert news(zic) == [("Bundi", "submit", "AIC-007", 0)] and news(aic) == news(gm) == []
    act(zic, "Bundi", "accept")
    assert news(gm) == [("Bundi", "accept", "ZIC-02", 0)]
    act(gm, "Bundi", "reject", "Wrong period")
    for s in (aic, zic):
        first = s.get("/api/notifications").json()[0]
        assert (first["action"], first["note"], first["period"]) == ("reject", "Wrong period", W["period"])
    assert news(other) == []
    # seen: only your own
    mine = zic.get("/api/notifications").json()
    aic.post("/api/notifications/seen", json={"ids": [n["id"] for n in mine]})
    assert [n["seen"] for n in zic.get("/api/notifications").json()] == [0, 0]
    zic.post("/api/notifications/seen", json={"ids": [n["id"] for n in mine]})
    assert [n["seen"] for n in zic.get("/api/notifications").json()] == [1, 1]


def test_excel_files_follow_the_forms(world, tmp_path):
    aic, zic = world("AIC-007"), world("ZIC-02")
    place = tmp_path / "excel" / W["period"]
    save(aic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    assert not (place / "Bundi.xlsx").exists()
    act(aic, "Bundi", "submit")
    rows = list(openpyxl.load_workbook(place / "Bundi.xlsx").active.values)
    assert len(rows) == 1 + len(rules.TOPICS) and rows[1][4] == "AIC-007" and rows[1][5] and rows[10][9] == "Heading"
    period = openpyxl.load_workbook(place / "all-districts.xlsx").active
    assert "बूंदी" in {r[0] for r in period.values}
    assert act(zic, "Bundi", "remove").status_code == 422
    act(zic, "Bundi", "remove", "Duplicate")
    assert not (place / "Bundi.xlsx").exists()
    assert "बूंदी" not in {r[0] for r in openpyxl.load_workbook(place / "all-districts.xlsx").active.values}


def test_removed_form_can_be_restored(world):
    aic, zic = world("AIC-007"), world("ZIC-02")
    save(zic, "Kota", answers={0: good("Kota", "ZIC text")})
    assert act(aic, "Kota", "remove").status_code == 409  # the ZIC has it
    gone = act(zic, "Kota", "remove", "Wrong").json()
    assert gone["stage"] == "removed" and gone["answers"] is None and gone["sent"] is False
    assert "Kota" not in {r["district"] for r in zic.get("/api/trend", params=W).json() if r["period"] == W["period"]}
    back = act(aic, "Kota", "restore").json()
    assert back["stage"] == "draft" and back["answers"][0]["details"] == "ZIC text"
    assert act(aic, "Kota", "submit").json()["stage"] == "zic"


def test_submissions_page_lists_past_forms(world):
    aic = world("AIC-007")
    past = aic.get("/api/submissions").json()
    assert {f["district"] for f in past} == {"Kota", "Bundi"}
    assert len(past) == 15  # 7 earlier months of two districts, and Kota this month
    assert "answers" not in past[0] and past[0]["period"] == W["period"]
    save(aic, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    act(aic, "Bundi", "submit")
    assert len(aic.get("/api/submissions").json()) == 16
    assert len(world("ADM-01").get("/api/submissions").json()) > 200


def test_admin_adds_a_user_in_one_step(world):
    adm = world("ADM-01")
    body = {"id": "aic-901", "role": "AIC", "districts": ["Bundi", "Tonk"], "password": "first-password"}
    assert adm.post("/api/users", json={**body, "password": "short"}).status_code == 422
    assert adm.post("/api/users", json={**body, "districts": ["Nowhere"]}).status_code == 422
    assert adm.post("/api/users", json={**body, "role": "GM"}).status_code == 422
    assert "AIC-901" not in [u["id"] for u in adm.get("/api/users").json()]
    assert adm.post("/api/users", json=body).json()["password"] == "first-password"
    new = world("AIC-901", "first-password").get("/api/me").json()
    assert new["districts"] == ["Bundi", "Tonk"] and new["must_change"]


def test_months_come_before_old_weeks(world):
    with db.tx() as c:
        c.forms.insert_one(areas.new_form("Kota", W["period"] + "-28", rules.blank_answers(), []))
    periods = world("AIC-007").get("/api/me").json()["periods"]
    assert periods[:2] == [W["period"], W["period"] + "-28"]


def answers(**scores):
    """Finished answers with score 0, except t5=-2 and so on."""
    out = [{**good("Kota"), "score": 0, "title": f"H{i}"} for i in range(len(rules.TOPICS))]
    for k, v in scores.items():
        out[int(k[1:])] = {**out[int(k[1:])], **({"none": True, "score": None} if v is None else {"score": v})}
    return out


def test_summary_follows_its_rules():
    names = summary.NAMES
    logic = (Path(main.__file__).parent.parent / "frontend" / "src" / "logic.js").read_text(encoding="utf-8")
    assert re.findall(r"'([^']+)'", logic.split("METRICS = [")[1].split("].map")[0]) == names
    text = summary.one(answers(t13=-2, t7=-1, t8=-1, t16=-1, t6=2, t5=1, t1=-2, t9=None))
    assert text[1] == names[13] and text[3] == names[6]  # the bold words: worst and best
    s = summary.plain(text)
    assert s.startswith("15 मुद्दों में से 4 राज्य सरकार के लिए नकारात्मक हैं।") and "(−2) है: “H13”।" in s  # a party is not an issue
    assert f"इसके बाद {names[7]} (−1): “H7” और {names[8]} (−1): “H8”।" in s and f"{names[16]} में भी स्कोर शून्य से नीचे है।" in s
    assert "भाजपा −2, कांग्रेस 0" in s and f"{names[9]} में बताने योग्य कुछ नहीं।" in s
    s = summary.plain(summary.one(answers(t13=-2, t7=-1, t8=-1, t16=-1, t6=2, t5=1), short=True))
    assert f"इसके बाद {names[7]} (−1): “H7”। 2 और मुद्दों में स्कोर शून्य से नीचे है।" in s and s.endswith("(+2) है: “H6”।")
    assert "अभी नहीं भरा गया" in summary.plain(summary.one(rules.blank_answers(), short=True))
    assert summary.NO_BAD in summary.plain(summary.one(answers()))
    assert "अभी नहीं भरा गया" in summary.plain(summary.one(rules.blank_answers()))
    kota = {"district": "Kota", "answers": answers(t13=-2, t6=1)}
    bundi = {"district": "Bundi", "answers": answers(t13=-1, t7=-1)}
    s = summary.plain(summary.many([kota, bundi], ["Kota", "Bundi", "Baran"]))
    assert "3 में से 2 ज़िलों ने" in s and "2 ज़िलों में शून्य से नीचे" in s and "(1 ज़िला) है।" in s
    assert "सरकार के लिए सबसे नकारात्मक ज़िला बूंदी है।" in s and "बारां की रिपोर्ट अभी उपलब्ध नहीं है।" in s
    assert summary.many([], ["Kota"]) == ["अभी किसी ज़िले की रिपोर्ट नहीं मिली।"]


def test_summary_page_is_for_gm_and_admin_and_shows_only_sent_text(world):
    aic, zic, gm, adm = world("AIC-007"), world("ZIC-02"), world("GM-01"), world("ADM-01")
    assert aic.get("/api/summary", params=W).status_code == 403
    own = zic.get("/api/summary", params=W).json()  # a ZIC gets only their own districts
    assert set(own["zones"]) == {"Kota"} and own["all"] == own["zones"]["Kota"]
    assert set(own["districts"]) <= set(rules.ZONES["Kota"]) and "Bundi" not in own["districts"]
    for s in (aic, zic):
        assert s.get("/api/report", params={**W, "format": "xlsx", "level": "state"}).status_code == 403
    seen = gm.get("/api/summary", params=W).json()
    assert seen == adm.get("/api/summary", params=W).json()
    assert "Kota" in seen["districts"] and "Bundi" not in seen["districts"]  # Bundi is a draft
    assert set(seen["zones"]) == set(rules.ZONES)
    act(gm, "Jhalawar", "reject", "Wrong")
    assert "Jhalawar" not in gm.get("/api/summary", params=W).json()["districts"]


def test_reports_at_four_levels(world):
    gm = world("GM-01")

    def get(level, name="", format="xlsx"):
        return gm.get("/api/report", params={**W, "format": format, "level": level, "name": name})
    book = lambda r: openpyxl.load_workbook(io.BytesIO(r.content))
    sent = [d for d in gm.get("/api/summary", params=W).json()["districts"]]
    state = book(get("state"))
    assert state.worksheets[0].max_row == 2 + len(rules.DISTRICTS) and state.worksheets[1].max_row == 1 + len(rules.TOPICS) * len(sent)
    kota = book(get("division", "Kota"))
    assert {r[0] for r in list(kota.worksheets[1].values)[1:]} == {rules.HINDI[d] for d in rules.ZONES["Kota"] if d in sent}
    assert "रिपोर्ट नहीं" in [r[3] for r in kota.worksheets[0].values]  # Bundi
    one = book(get("district", "Kota"))
    assert one.worksheets[0].max_row == 2 and one.worksheets[1].max_row == 1 + len(rules.TOPICS)
    assert "समीक्षाधीन" in one.worksheets[0]["D2"].value
    form_ = form(gm, "Kota")
    for ac in rules.ACS["Kota"]:
        named = [i for i, a in enumerate(form_["answers"]) if ac in a["acs"] and not a["none"]]
        r = get("ac", str(ac))
        assert [row[6] for row in list(book(r).worksheets[1].values)[1:]] == [rules.TOPICS[i] for i in named]
        assert get("ac", str(ac), "docx").status_code == 200
    w = Document(io.BytesIO(get("division", "Kota", "docx").content))
    assert w.paragraphs[0].text == "कोटा संभाग रिपोर्ट" and len(w.tables) == 1 + kota.worksheets[1].max_row // len(rules.TOPICS)
    assert get("state", format="docx").status_code == 200
    for level, name in (("ac", "999"), ("ac", ""), ("district", "Nowhere"), ("district", "Bundi"), ("division", "x")):
        assert get(level, name).status_code == 404


def test_online_version_has_one_tester_per_zic_area_and_keeps_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("ALPHANODE_EXCEL", str(tmp_path / "excel"))
    monkeypatch.setenv("DEMO_SECRET", "a-secret-only-for-this-test")
    monkeypatch.setattr(sys, "argv", ["seed.py", "--online"])
    fresh()
    seed.main()

    def login(user):
        s = TestClient(main.app, headers={"x-alphanode": "1"})
        assert s.post("/api/sign-in", json={"id": user, "password": seed.online_password("a-secret-only-for-this-test", user)}).status_code == 200
        return s

    assert len({seed.online_password("a-secret-only-for-this-test", u["id"]) for u in login("ADM-01").get("/api/users").json()}) == 2 + 5 + 2 * 8
    assert sorted(d for ds in seed.TESTERS.values() for d in ds) == rules.DISTRICTS  # each district once
    for n, districts in seed.TESTERS.items():
        aic, zic = login(f"AIC-{n:02d}"), login(f"ZIC-{n:02d}")
        assert aic.get("/api/me").json()["districts"] == zic.get("/api/me").json()["districts"] == sorted(districts)
        d = districts[0]
        assert form(aic, d)["stage"] == "draft" and form(aic, d)["done"] == 0
        assert save(aic, d, answers={i: good(d) for i in range(len(rules.TOPICS))}).status_code == 200
        assert act(aic, d, "submit").json()["stage"] == "zic"
        assert act(zic, d, "accept").json()["stage"] == "gm"
    assert login("DH-05").get("/api/me").json()["role"] == "Super Admin"
    seed.main()  # the next start keeps every report
    assert form(login("GM-01"), "Kota")["answers"][0]["details"] == "Fine"


def test_only_the_online_test_version_says_it_is_a_test(world, monkeypatch):
    client = TestClient(main.app)
    assert 'class="test"' not in client.get("/").text
    monkeypatch.setattr(main, "TEST", True)
    for page in ("/", "/forms/Kota", "/index.html"):
        assert '<html class="test"' in client.get(page).text


def test_sign_in_forgives_small_slips_but_not_wrong_passwords(world):
    with db.tx() as c:
        for user in ("DH-01", "DH-02"):
            c.users.insert_one(auth.new_user(user, "Super Admin", auth.hash_password("lo2m-cwyc-j4ft")))
    for user in ("DH-01", "dh-01 ", "DH-1", "dh 1", "DH01", "DH\u201101"):
        assert world(user, "lo2m-cwyc-j4ft").get("/api/me").json()["id"] == "DH-01"
    for password in (" lo2m-cwyc-j4ft\n", "Lo2m-cwyc-j4ft", "lo2m\u2013cwyc\u2013j4ft", "lo2mcwycj4ft", "lo2m cwyc j4ft", "102m-cwyc-j4ft"):
        assert world("DH-01", password).status == 200, password
    assert world("AIC-007", PW + " ").status == 200
    assert world("AIC-007", PW.upper()).status == 401  # a password someone chose keeps its capitals
    for user, password in (("DH-01", "lo2m-cwyc-j4fu"), ("DH-01", "lo2m-cwyc"), ("DH-01", ""), ("DH", "lo2m-cwyc-j4ft"), ("DH-3", "lo2m-cwyc-j4ft")):
        assert world(user, password).status == 401


def test_a_locked_account_says_so(world):
    s = TestClient(main.app, headers={"x-alphanode": "1"})
    tries = [s.post("/api/sign-in", json={"id": "GM-01", "password": "wrong"}).json()["detail"] for _ in range(5)]
    assert all("username or password is wrong" in t for t in tries)
    assert "locked after 5 wrong tries. Try again in 15 minutes" in s.post("/api/sign-in", json={"id": "gm 1", "password": PW}).json()["detail"]


def test_a_page_from_before_a_new_topic_cannot_save(world):
    aic = world("AIC-007")
    page = {"version": form(aic, "Bundi")["version"], "answers": {10: good("Bundi")}}  # does not say how many topics it knows
    refused = aic.patch("/api/forms/Bundi", params=W, json=page)
    assert refused.status_code == 422 and "Reload this page" in refused.json()["detail"]


def test_zic_and_gm_decide_on_each_topic(world):
    aic, zic, gm = world("AIC-007"), world("ZIC-02"), world("GM-01")
    every = range(len(rules.TOPICS))
    f = form(zic, "Kota")
    assert f["stage"] == "zic" and f["can_mark"] and not f["marks"]
    assert save(aic, "Kota", marks={0: "ok"}).status_code == 403
    assert save(zic, "Kota", marks={0: "maybe"}).status_code == 422 and save(zic, "Kota", marks={99: "ok"}).status_code == 422
    assert "Still to decide: 1, 2" in move(zic, "Kota", "accept").json()["detail"]
    save(zic, "Kota", marks={i: "ok" for i in every})
    save(zic, "Kota", marks={2: "back", 6: "back"})
    assert not any(form(aic, "Kota")["marks"].values())  # still being decided
    assert "point 3, 7" in move(zic, "Kota", "accept").json()["detail"]
    assert "remark on point 3, 7" in move(zic, "Kota", "return_aic").json()["detail"]
    save(zic, "Kota", remarks={2: "Name the block", 6: "Add dates"})
    back = move(zic, "Kota", "return_aic").json()  # the remarks on the topics are enough
    assert back["stage"] == "returned_aic" and back["history"][-1]["note"] == "बिंदु 3, 7"

    f = form(aic, "Kota")
    assert f["fix"] == [2, 6] and f["locked"] == [i for i in every if i not in (2, 6)]
    assert f["marks"]["0"] == {"ZIC": "ok"} and "2" not in f["marks"] and f["remarks"]["2"]["ZIC"] == "Name the block"
    assert "Point 1 was not returned" in save(aic, "Kota", answers={0: good("Kota", "sneaky"), 2: good("Kota")}).json()["detail"]
    assert save(aic, "Kota", answers={2: good("Kota", "corrected")}).status_code == 200
    assert move(aic, "Kota", "submit").json()["fix"] == []
    assert "Still to decide: 3, 7." in move(zic, "Kota", "accept").json()["detail"]  # only what came back
    save(zic, "Kota", marks={2: "ok", 6: "ok"})
    assert move(zic, "Kota", "accept").json()["stage"] == "gm"

    save(gm, "Kota", marks={i: "ok" for i in every if i != 4})
    save(gm, "Kota", marks={4: "back"}, remarks={4: "Check with the block"})
    assert move(gm, "Kota", "return_zic", "Soon").json()["history"][-1]["note"] == "बिंदु 5: Soon"
    f = form(zic, "Kota")
    assert f["fix"] == [4] and 0 in f["locked"] and f["marks"]["0"] == {"ZIC": "ok", "GM": "ok"} and "4" not in f["marks"]
    assert save(zic, "Kota", marks={0: "back"}).status_code == 422
    save(zic, "Kota", answers={4: good("Kota", "ZIC checked")}, marks={4: "ok"})
    assert move(zic, "Kota", "accept").json()["stage"] == "gm"
    assert "Still to decide: 5." in move(gm, "Kota", "approve").json()["detail"]
    save(gm, "Kota", marks={4: "ok"})
    assert move(gm, "Kota", "approve").json()["stage"] == "approved"


def test_a_changed_topic_needs_a_new_decision(world):
    zic, gm, adm = world("ZIC-02"), world("GM-01"), world("ADM-01")
    act(zic, "Kota", "accept")
    approve_points(gm, "Kota")
    move(gm, "Kota", "return_zic", "All of it")
    f = form(zic, "Kota")
    assert f["marks"] == {} and f["locked"] == f["fix"] == []  # the whole form is open again
    approve_points(zic, "Kota")
    save(zic, "Kota", answers={0: good("Kota", "ZIC text")})
    assert form(zic, "Kota")["marks"]["0"] == {"ZIC": "ok"}  # their own change does not undo their own approval
    save(adm, "Kota", answers={1: good("Kota", "Admin text")})
    assert "1" not in form(zic, "Kota")["marks"]
    empty = {**good("Kota"), "title": ""}
    save(zic, "Kota", answers={0: empty})
    assert "0" not in form(zic, "Kota")["marks"]
    assert save(zic, "Kota", marks={0: "ok"}).status_code == 422
    save(adm, "Kota", answers={0: good("Kota")}, marks={3: "back"})
    assert move(adm, "Kota", "approve").status_code == 422  # marked to be returned
    save(adm, "Kota", marks={3: ""})
    assert move(adm, "Kota", "approve").json()["stage"] == "approved"  # the Super Admin need not decide on each topic


# ---------- districts shared by several AICs, and the mapping

def shared(monkeypatch, c):
    """The first mapping of the real app, on the sample data."""
    monkeypatch.setattr(areas, "FIRST", SHARED)
    c.areas.delete_many({})
    areas.start(c)


def areas_of(s, d):
    return s.get("/api/mapping").json()[d]


def remap(s, d, *forms):
    return s.put(f"/api/mapping/{d}", json={"was": areas_of(s, d), "forms": [
        {"name": n, "acs": acs, "AIC": aic, "ZIC": zic} for n, acs, aic, zic in forms]})


def fill(s, d, score=1):
    acs = form(s, d)["acs"]
    r = save(s, d, answers={i: {**good("Kota"), "acs": acs, "score": score} for i in range(len(rules.TOPICS))})
    assert r.status_code == 200, r.text


def test_the_mapping_file_covers_every_constituency_once():
    assert len(rules.DISTRICTS) == 41 and sorted(n for v in rules.ACS.values() for n in v) == list(range(1, 201))
    first = json.loads(SHARED.read_text(encoding="utf-8"))
    for d, forms in first.items():
        areas.check(d, forms)
    assert 41 + sum(len(f) - 1 for f in first.values()) == 57
    assert rules.hindi("Kota 2") == "कोटा (भाग 2)" and rules.zone_of("Kota 2") == "Kota"


def test_each_aic_of_a_shared_district_has_an_own_form(world):
    adm, aic, zic, gm = world("ADM-01"), world("AIC-007"), world("ZIC-02"), world("GM-01")
    a, b = rules.ACS["Bundi"][:1], rules.ACS["Bundi"][1:]
    r = remap(adm, "Bundi", ("Bundi", a, "AIC-007", "ZIC-02"), ("", b, "AIC-011", "ZIC-02"))
    assert r.status_code == 200, r.text
    assert [f["name"] for f in r.json()["Bundi"]] == ["Bundi 1", "Bundi 2"]
    other = world("AIC-011")
    assert form(aic, "Bundi 1")["acs"] == a and form(other, "Bundi 2")["acs"] == b
    for d in ("Bundi 2", "Kota 1"):
        assert aic.get(f"/api/forms/{d}", params=W).status_code == 404
    assert other.get("/api/forms/Bundi 1", params=W).status_code == 404
    assert aic.get("/api/forms/Bundi", params=W).status_code == 404  # replaced by its two parts
    past = {"period": aic.get("/api/me").json()["periods"][1]}  # earlier months have one form, for both
    for s in (aic, other):
        assert s.get("/api/forms/Bundi", params=past).json()["acs"] == rules.ACS["Bundi"]
    assert form(gm, "Kota")["aic"] == "AIC-007" and gm.get("/api/forms/Bundi", params=past).json()["aic"] == "AIC-007, AIC-011"

    assert save(aic, "Bundi 1", answers={0: {**good("Bundi"), "acs": b[:1]}}).status_code == 422  # not on this form
    fill(aic, "Bundi 1", 2)
    fill(other, "Bundi 2", -1)
    assert act(aic, "Bundi 1", "submit").status_code == act(other, "Bundi 2", "submit").status_code == 200
    assert act(zic, "Bundi 1", "accept").status_code == 200  # one goes on, the other stays
    assert act(gm, "Bundi 1", "approve").status_code == 200
    assert [form(gm, d)["stage"] for d in ("Bundi 1", "Bundi 2")] == ["approved", "zic"]

    seen = gm.get("/api/summary", params=W).json()["districts"]
    assert seen["Bundi"]["average"] == .5 and seen["Bundi"]["stage"] == "gm" and seen["Bundi"]["forms"] == ["Bundi 1", "Bundi 2"]
    assert seen["Bundi 1"]["average"] == 2 and "हिंडोली में +2" in "".join(seen["Bundi"]["text"])
    now = [r for r in gm.get("/api/trend", params=W).json() if r["period"] == W["period"] and r["district"].startswith("Bundi")]
    assert [r["district"] for r in now] == ["Bundi"] and set(now[0]["scores"]) == {.5}

    book = lambda **p: openpyxl.load_workbook(io.BytesIO(gm.get("/api/report", params={**W, "format": "xlsx", **p}).content))
    assert book(level="district", name="Bundi").worksheets[1].max_row == 1 + 2 * len(rules.TOPICS)
    assert {r[0] for r in list(book(level="ac", name=str(b[0])).worksheets[1].values)[1:]} == {"बूंदी (भाग 2)"}
    assert gm.get("/api/report", params={**W, "format": "docx", "level": "district", "name": "Bundi"}).status_code == 200
    told = {n["district"] for n in other.get("/api/notifications").json()}
    assert "Bundi 1" not in told


def test_a_district_counts_only_when_all_its_forms_are_in(world):
    adm, zic, other = world("ADM-01"), world("ZIC-02"), world("AIC-007")
    total = len(rules.ZONES["Kota"])
    before = "".join(zic.get("/api/summary", params=W).json()["zones"]["Kota"])
    a, b = rules.ACS["Bundi"][:1], rules.ACS["Bundi"][1:]
    remap(adm, "Bundi", ("Bundi", a, "AIC-007", "ZIC-02"), ("", b, "AIC-007", "ZIC-02"))
    fill(other, "Bundi 1")
    act(other, "Bundi 1", "submit")
    after = "".join(zic.get("/api/summary", params=W).json()["zones"]["Kota"])
    assert "बूंदी (भाग 2)" in after and "बूंदी (भाग 1)" not in after
    assert re.findall(r"\d+", before)[:2] == re.findall(r"\d+", after)[:2] and str(total) in after
    # A district without any form is named once, however many forms it has.
    kota2 = [f["district"] for d in rules.ZONES["Kota"] for f in ([{"district": f"{d} 1"}, {"district": f"{d} 2"}] if d != "Bundi" else [{"district": d}])]
    text = summary.plain(summary.many([{"district": "Bundi", "answers": form(other, "Bundi 1")["answers"]}], kota2))
    assert text.count("कोटा") == 1 and "भाग" not in text


def test_only_admins_change_the_mapping(world):
    adm = world("ADM-01")
    acs = rules.ACS["Bundi"]
    for who in ("AIC-007", "ZIC-02", "GM-01"):
        s = world(who)
        assert s.get("/api/mapping").status_code == 403
        assert s.put("/api/mapping/Bundi", json={"was": [], "forms": []}).status_code == 403
    for bad in ([], [("Bundi", acs[1:], "", "")], [("Bundi", acs, "", ""), ("", acs[:1], "", "")], [("Bundi", acs, "", ""), ("", [], "", "")],
                [("Bundi", acs, "ZIC-02", "")], [("Bundi", acs, "", "AIC-007")], [("Bundi", acs, "Nobody", "")], [("Bundi", acs + rules.ACS["Kota"][:1], "", "")]):
        assert remap(adm, "Bundi", *bad).status_code == 422
    assert adm.put("/api/mapping/Nowhere", json={"was": [], "forms": []}).status_code == 404
    old = areas_of(adm, "Bundi")
    assert remap(adm, "Bundi", ("Bundi", acs, "AIC-011", "ZIC-02")).status_code == 200
    assert adm.put("/api/mapping/Bundi", json={"was": old, "forms": old}).status_code == 409  # someone else was first
    assert areas_of(adm, "Bundi")[0]["AIC"] == "AIC-011"


def test_submitted_reports_stay_and_drafts_follow_the_mapping(world):
    adm, aic = world("ADM-01"), world("AIC-007")
    kota, bundi = rules.ACS["Kota"], rules.ACS["Bundi"]
    before = form(adm, "Kota")
    assert before["stage"] == "zic"
    assert remap(adm, "Kota", ("Kota", kota[:1], "AIC-007", "ZIC-02"), ("", kota[1:], "AIC-011", "ZIC-02")).status_code == 200
    assert {k: v for k, v in form(adm, "Kota").items() if k not in ("aic", "zic")} == {k: v for k, v in before.items() if k not in ("aic", "zic")}
    assert adm.get("/api/forms/Kota 1", params=W).status_code == 404  # its new forms start next month
    assert act(world("ZIC-02"), "Kota", "return_aic", "Again").status_code == 200
    for s in (aic, world("AIC-011")):
        assert form(s, "Kota")["can_edit"]  # whoever has a part can finish the old one

    # A draft: each answer goes to the form that has its constituencies.
    save(aic, "Bundi", answers={0: {**good("Bundi"), "acs": bundi[:1], "title": "first"}, 1: {**good("Bundi"), "acs": bundi[1:], "title": "rest"},
                                2: {**good("Bundi"), "acs": bundi, "title": "both"}, 3: {**good("Bundi"), "acs": [], "title": "none yet"}})
    remap(adm, "Bundi", ("Bundi", bundi[:1], "AIC-007", "ZIC-02"), ("", bundi[1:], "AIC-007", "ZIC-02"))
    titles = lambda d: [a["title"] for a in form(aic, d)["answers"][:4]]
    assert titles("Bundi 1") == ["first", "", "both", "none yet"] and titles("Bundi 2") == ["", "rest", "both", ""]
    assert form(aic, "Bundi 2")["answers"][2]["acs"] == bundi[1:]
    # Back to one form: both texts are kept.
    remap(adm, "Bundi", ("Bundi 1", bundi, "AIC-007", "ZIC-02"))
    assert [f["name"] for f in areas_of(adm, "Bundi")] == ["Bundi"]
    one = form(aic, "Bundi")["answers"]
    assert [a["title"] for a in one[:4]] == ["first", "rest", "both", "none yet"] and one[2]["acs"] == bundi

    # The next month is made from the mapping.
    with db.tx() as c:
        c.forms.delete_many(W)
        main.ensure_period(c)
    assert form(aic, "Kota 1")["acs"] == kota[:1] and form(world("AIC-011"), "Kota 2")["acs"] == kota[1:]
    assert len(adm.get("/api/forms", params=W).json()) == 42


def test_moving_a_constituency_to_a_submitted_form(world):
    adm, aic = world("ADM-01"), world("AIC-007")
    a, b = rules.ACS["Bundi"][:1], rules.ACS["Bundi"][1:]
    remap(adm, "Bundi", ("Bundi", a, "AIC-007", "ZIC-02"), ("", b, "AIC-007", "ZIC-02"))
    fill(aic, "Bundi 1")
    act(aic, "Bundi 1", "submit")
    save(aic, "Bundi 2", answers={0: {**good("Bundi"), "acs": b[:1], "title": "moved"}})
    remap(adm, "Bundi", ("Bundi 1", a + b[:1], "AIC-007", "ZIC-02"), ("Bundi 2", b[1:], "AIC-007", "ZIC-02"))
    assert form(aic, "Bundi 1")["acs"] == a and form(aic, "Bundi 2")["acs"] == b[1:]
    assert form(aic, "Bundi 2")["answers"][0]["title"] == "moved"  # the text is not lost
    remap(adm, "Bundi", ("Bundi 1", a + b, "AIC-007", "ZIC-02"))  # and the open form stays when it has nowhere to go
    assert form(aic, "Bundi 1")["stage"] == "zic"
    assert form(aic, "Bundi")["acs"] == b  # all that is not in a report yet


# ---------- the database

def test_everything_is_saved_or_nothing(world):
    with pytest.raises(ZeroDivisionError), db.tx() as c:
        c.users.delete_many({})
        c.add("history", [{"district": "Kota"}])
        assert not c.users.find_one()
        1 / 0
    with db.tx(read=True) as c:
        assert c.users.find_one() and not c.history.find_one({"period": None})


def test_writers_take_turns(world):
    """Twenty people at once: each reads what the one before saved, and readers do not wait."""
    def one(_):
        with db.tx() as c:
            n = c.areas.find_one({"_id": "Kota"}).get("n", 0)
            time.sleep(.005)
            c.areas.update_one({"_id": "Kota"}, {"$set": {"n": n + 1}})
            c.add("activity", [{"n": n}])
    with db.tx() as c:
        c.areas.update_one({"_id": "Kota"}, {"$set": {"n": 0}})
        with db.tx(read=True) as other:  # sees the last saved state while someone writes
            assert "n" not in other.areas.find_one({"_id": "Kota"})
    with ThreadPoolExecutor(20) as pool:
        list(pool.map(one, range(20)))
    with db.tx(read=True) as c:
        assert c.areas.find_one({"_id": "Kota"})["n"] == 20
        assert [r["n"] for r in c.activity.find().sort("_id")] == list(range(20))


def test_two_saves_of_the_same_copy(world):
    """Two people save at the same moment: exactly one is told to reload."""
    people = [world("ADM-01") for _ in range(6)]
    version = form(people[0], "Bundi")["version"]
    body = {"version": version, "topics": len(rules.TOPICS), "answers": {0: good("Bundi")}}
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda s: s.patch("/api/forms/Bundi", params=W, json=body).status_code, people))
    assert sorted(codes) == [200] + [409] * 5


def test_reports_of_the_old_database_move_over(tmp_path):
    """The columns are those of the last version with SQLite and PostgreSQL."""
    blank, now = json.dumps(rules.blank_answers()[:18]), W["period"]  # it had 18 topics
    con = sqlite3.connect(tmp_path / "old.db")
    con.executescript("""
        CREATE TABLE users(id, role, password, active, must_change, failures, locked_until);
        CREATE TABLE sessions(token_hash, user_id, expires);
        CREATE TABLE areas(name, district, acs);
        CREATE TABLE seats(role, district, user_id);
        CREATE TABLE forms(district, period, stage, draft, sent, remarks, marks, acs, version);
        CREATE TABLE history(id, district, period, user_id, role, action, note, at);
        CREATE TABLE notifications(id, user_id, district, period, action, by_id, by_role, note, at, seen);""")
    con.executemany("INSERT INTO users VALUES(?,?,?,1,0,0,0)", [(i, r, auth.hash_password(PW)) for i, r in (("AIC-007", "AIC"), ("ADM-01", "Super Admin"))])
    con.executemany("INSERT INTO areas VALUES(?,?,?)", [(d, d, json.dumps(rules.ACS[d])) for d in rules.DISTRICTS])
    con.execute("INSERT INTO seats VALUES('AIC','Kota','AIC-007')")
    con.execute("INSERT INTO forms VALUES('Kota',?,'returned_aic',?,?,?,?,?,7)",
                (now, blank, blank, '{"3": {"ZIC": "Which village?"}}', '{"points": {}, "fix": [3]}', json.dumps(rules.ACS["Kota"])))
    con.execute("INSERT INTO history VALUES(41,'Kota',?,'AIC-007','AIC','submit','','2026-12-01T10:00:00+05:30')", (now,))
    con.execute("INSERT INTO notifications VALUES(9,'AIC-007','Kota',?,'return_aic','ZIC-02','ZIC','','2026-12-02T10:00:00+05:30',0)", (now,))
    con.commit()
    con.close()
    fresh()
    assert move_to_mongodb.move(str(tmp_path / "old.db"))["users"] == 2
    s = TestClient(main.app, headers={"x-alphanode": "1"})
    assert s.post("/api/sign-in", json={"id": "AIC-007", "password": PW}).status_code == 200
    f = form(s, "Kota")
    assert (f["version"], f["fix"], f["remarks"], f["acs"]) == (8, [3, 17, 18], {"3": {"ZIC": "Which village?"}}, rules.ACS["Kota"])
    assert save(s, "Kota", answers={3: good("Kota")}).status_code == 200
    assert s.get("/api/notifications").json()[0]["id"] == 9
    with db.tx() as c:
        c.add("history", [{"district": "Kota"}])  # goes on after the last number
        assert c.history.find_one(sort=[("_id", -1)])["_id"] == 42
    with pytest.raises(SystemExit):
        move_to_mongodb.move(str(tmp_path / "old.db"))  # never over other people's work


def test_forms_with_18_topics_get_the_two_new_ones(world):
    old = [{**good("Kota"), "title": f"H{i}"} for i in range(18)]
    with db.tx() as c:
        c.forms.update_one({"district": "Kota", **W}, {"$set": {
            "stage": "returned_aic", "draft": old, "sent": old, "remarks": {"17": {"ZIC": "Where?"}, "3": {"ZIC": "Who?"}},
            "marks": {"points": {"17": {"ZIC": "back"}, "16": {"ZIC": "ok"}}, "fix": [17], "open": [17]}}})
        c.approved_forms.insert_one({"district": "Kota", **W, "answers": old})
        c.add("reopened_forms", [{"district": "Kota", **W, "answers": old}])
    db.init()
    with db.tx(read=True) as c:
        row, saved = c.forms.find_one({"district": "Kota", **W}), c.counters.find_one({"_id": "reopened_forms"})
        new = [row["draft"], row["sent"], c.approved_forms.find_one({"district": "Kota", **W})["answers"], c.reopened_forms.find_one({"_id": saved["n"]})["answers"]]
    for answers_ in new:
        assert answers_ == [*old[:17], *rules.blank_answers()[17:19], old[17]]  # "अन्य" is still the last one
    assert row["remarks"] == {"19": {"ZIC": "Where?"}, "3": {"ZIC": "Who?"}}
    assert row["marks"] == {"points": {"19": {"ZIC": "back"}, "16": {"ZIC": "ok"}}, "fix": [17, 18, 19], "open": [19]}
    db.init()  # the next start changes nothing
    with db.tx(read=True) as c:
        assert c.forms.find_one({"district": "Kota", **W}) == row
    aic = world("AIC-007")  # the new points are not locked, so the returned form can be finished
    assert act(aic, "Kota", "submit").status_code == 422
    assert save(aic, "Kota", answers={i: good("Kota") for i in (17, 18)}).status_code == 200
    assert act(aic, "Kota", "submit").status_code == 200


# ---------- the activity record, passwords, backups

def log(adm):
    return [(r["user_id"], r["action"], r["detail"]) for r in adm.get("/api/activity").json()["rows"]]


def test_activity_record(world):
    adm = world("ADM-01")
    for who in ("AIC-007", "ZIC-02", "GM-01"):
        assert world(who).get("/api/activity").status_code == 403
    new = TestClient(main.app, headers={"x-alphanode": "1"})
    for _ in range(auth.MAX_FAILURES):
        assert new.post("/api/sign-in", json={"id": "gm-01", "password": "not-the-password"}).status_code == 401
    assert new.post("/api/sign-in", json={"id": "gm-01", "password": PW}).status_code != 200  # locked now
    new.post("/api/sign-in", json={"id": "my-secret-password", "password": "x"})
    assert [r[:2] for r in log(adm)[:auth.MAX_FAILURES]] == [("GM-01", "locked")] + [("GM-01", "wrong_password")] * (auth.MAX_FAILURES - 1)
    assert "secret" not in str(log(adm)).lower()
    assert adm.post("/api/users", json={"id": "AIC-900", "role": "AIC", "districts": []}).status_code == 200
    given = adm.post("/api/users/AIC-900/reset-password").json()["password"]
    adm.patch("/api/users/AIC-900", json={"active": False})
    assert log(adm)[:3] == [("ADM-01", "user_off", "AIC-900"), ("ADM-01", "password_reset", "AIC-900"), ("ADM-01", "user_added", "AIC-900, AIC")]
    assert given not in str(log(adm))
    aic = world("AIC-007")
    before = log(adm)
    r = aic.get("/api/export", params={**W, "format": "xlsx", "district": "Kota"})
    assert r.status_code == 200
    assert log(adm)[0][:2] == ("AIC-007", "download") and "Kota" in log(adm)[0][2] and len(log(adm)) == len(before) + 1
    aic.post("/api/sign-out")
    assert log(adm)[0][:2] == ("AIC-007", "sign_out")


def test_activity_comes_in_pages(world, monkeypatch):
    monkeypatch.setattr(main.activity, "PAGE", 2)
    adm = world("ADM-01")
    with db.tx() as c:
        for n in range(5):
            main.activity.add(c, "GM-01", "sign_in", str(n))
    first = adm.get("/api/activity").json()["rows"]
    second = adm.get(f"/api/activity?before={first[-1]['id']}").json()["rows"]
    assert [r["detail"] for r in first + second] == ["4", "3", "2", "1"]


def test_two_changes_to_districts_do_not_undo_each_other(world):
    adm = world("ADM-01")
    has = next(u for u in adm.get("/api/users").json() if u["id"] == "AIC-007")["districts"]
    assert adm.patch("/api/users/AIC-007", json={"districts": has[:1], "was": has}).status_code == 200
    assert adm.patch("/api/users/AIC-007", json={"districts": has[1:], "was": has}).status_code == 409
    assert next(u for u in adm.get("/api/users").json() if u["id"] == "AIC-007")["districts"] == has[:1]


def test_unfinished_admin_remarks_stay_hidden_until_the_form_moves(world):
    adm, others = world("ADM-01"), [world(w) for w in ("AIC-007", "ZIC-02", "GM-01")]
    save(adm, "Bundi", answers={i: good("Bundi") for i in seed.UNFILLED})
    assert act(adm, "Bundi", "submit").status_code == 200
    r = save(adm, "Bundi", remarks={2: "half a sentence"}, marks={2: "back"})
    assert r.status_code == 200 and r.json()["remarks"]["2"]["Admin"] == "half a sentence"
    for s in others:
        assert "Admin" not in form(s, "Bundi")["remarks"].get("2", {}) and "Admin" not in form(s, "Bundi")["marks"].get("2", {})
    assert move(adm, "Bundi", "return_aic", "Please correct").status_code == 200
    assert form(others[0], "Bundi")["remarks"]["2"]["Admin"] == "half a sentence"


def test_backup_is_locked_and_opens_again(world, tmp_path, monkeypatch):
    monkeypatch.setenv("ALPHANODE_BACKUP_KEY", str(tmp_path / "key.txt"))
    disk, other = tmp_path / "disk", tmp_path / "other"
    disk.mkdir()
    with pytest.raises(backup.Problem):
        backup.make([disk])  # no key yet
    key = backup.new_key()
    with pytest.raises(backup.Problem):
        backup.new_key()
    done, problems = backup.make([disk, other])
    assert len(done) == 1 and "other" in problems[0]
    assert [r[1] for r in log(world("ADM-01"))[1:3]] == ["backup_failed", "backup"]
    assert world("ADM-01").get("/api/activity").json()["backup"]
    assert b"AIC-007" not in done[0].read_bytes() and b"PK" != done[0].read_bytes()[:2]
    copy, live = NAME + "_back", {}
    try:
        found = backup.restore(done[0], copy, key.lower().replace("-", " "))
        for name in ("users", "forms", "approved_forms", "history", "seats", "areas"):
            live[name] = list(db.database()[name].find().sort("_id"))
            assert live[name] == list(db.database(copy)[name].find().sort("_id")), name
        assert found == {name: len(live[name]) for name in found} and not db.database(copy).sessions.find_one()
        for name in (copy, NAME):
            with pytest.raises(backup.Problem):
                backup.restore(done[0], name, key)  # not empty
        with pytest.raises(backup.Problem):
            backup.remove(NAME)  # the live one
        backup.remove(copy)
        assert copy not in db.client().list_database_names()
    finally:
        db.client().drop_database(copy)
    with pytest.raises(backup.Problem):
        backup.restore(done[0], copy, "WRONG")
    fresh()  # a new computer: the copy goes into the live database, over the first Super Admin of the setup
    with db.tx() as c:
        c.users.insert_one(auth.new_user("ADM-01", "Super Admin", "-", must_change=True))
    backup.restore(done[0], NAME, key)
    db.init()
    assert save(world("AIC-007"), "Bundi", answers={0: good("Bundi")}).status_code == 200 and log(world("ADM-01"))[0][1] == "sign_in"
    data = bytearray(done[0].read_bytes())
    data[-40] ^= 1
    done[0].write_bytes(data)
    with pytest.raises(backup.Problem):
        backup.restore(done[0], copy, key)


def test_old_backups_are_tidied(tmp_path):
    from datetime import date, timedelta
    (tmp_path / "holiday.jpg").write_text("x")
    for n in range(500):
        day = date(2027, 6, 30) - timedelta(days=n)
        for clock in ("010000", "220000"):
            (tmp_path / f"alphanode-{day}-{clock}.locked").write_text("x")
    backup.tidy(tmp_path)
    left = sorted(f.name for f in tmp_path.iterdir())
    assert "holiday.jpg" in left and all("220000" in f for f in left if f != "holiday.jpg")
    assert len(left) == 1 + 30 + 11  # the copy of 30 June is both a daily and a monthly one


# ---------- summaries that a model drafts and a person approves

def test_merged_summary_shows_where_the_forms_of_a_district_differ():
    acs = rules.ACS["Kota"]

    def part(n, mine, **scores):
        return {"district": f"Kota {n}", "acs": mine, "answers": [{**a, "acs": mine} for a in answers(**scores)]}
    one, two = part(1, acs[:1], t14=-2), part(2, acs[1:], t14=2)
    names = ["Kota 1", "Kota 2"]
    s = summary.plain(summary.district([one, two], names))
    assert f"{rules.AC_NAMES[acs[0]]} में −2" in s and f"{rules.AC_NAMES[acs[-1]]} में +2" in s and "भाग" not in s
    assert "कोटा (भाग 2) की रिपोर्ट अभी उपलब्ध नहीं है।" in summary.plain(summary.district([one], names))
    s = summary.plain(summary.many([one, two], names))  # the average is 0, and the problem is counted all the same
    assert "1 ज़िले में शून्य से नीचे" in s and "कोटा “H14”" in s


def test_checks_refuse_what_is_not_in_the_reports():
    given = [{"form": "Kota", "topic": "जल", "score": -1, "places": "पीपल्दा", "text": "टैंकर से पानी। 12 गाँवों में हैंडपंप सूख गए।"},
             {"form": "Kota", "topic": "कानून", "score": -1, "places": "लाडपुरा", "text": "चोरी बढ़ी।"}]

    def problems(text, sources=(1,)):
        return drafts.check("district", "Kota", given, {"sentences": [{"text": text, "sources": list(sources)}]})
    assert problems("पीपल्दा के १२ गाँवों में हैंडपंप सूख गए।") == [] == problems("कोटा में चोरी बढ़ी।", [2])
    assert "13" in problems("13 गाँवों में हैंडपंप सूख गए।")[0]
    assert "लाडपुरा" in problems("लाडपुरा में हैंडपंप सूख गए।")[0]  # a place of another source
    assert problems("पानी नहीं है।", [3]) and problems("पानी " * 200) and problems("पीने का water नहीं है।") and problems("")
    assert drafts.check("district", "Kota", given, None) and drafts.check("district", "Kota", given, {"sentences": [{"text": 5, "sources": [1]}]})


def test_a_draft_may_not_leave_out_the_worst_topics():
    rows = [{"form": "Kota", "topic": t, "score": n, "places": "", "text": "पानी नहीं आता।"} for t, n in (("जल", -2), ("किसान", -2), ("युवा", -1))]
    draft = lambda *refs: {"sentences": [{"text": "पानी नहीं आता.", "sources": list(refs)}]}
    assert drafts.check("district", "Kota", rows, draft(1, 2)) == []
    assert ["किसान" in p for p in drafts.check("district", "Kota", rows, draft(1, 3))] == [True]
    assert drafts.tidy(draft(1))["sentences"][0]["text"] == "पानी नहीं आता।"


def test_a_draft_is_shown_only_after_approval_and_while_the_reports_are_the_same(world, monkeypatch):
    aic, zic, gm, adm = (world(u) for u in ("AIC-007", "ZIC-02", "GM-01", "ADM-01"))
    model = TestClient(main.app, headers={"x-alphanode": "1", "authorization": "Bearer key-for-this-test"})
    listed = lambda s, level="district", name="Kota": next((w for w in s.get("/api/summaries", params=W).json()["items"] if (w["level"], w["name"]) == (level, name)), None)

    def step(s, w, action, **more):
        return s.post("/api/summaries", params=W, json={"level": w["level"], "name": w["name"], "source": w["source"], "action": action, **more})
    shown = lambda: "".join(gm.get("/api/summary", params=W).json()["districts"]["Kota"]["text"])
    assert model.post("/api/drafts/next", json={}).status_code == 404  # off without a key
    monkeypatch.setenv("ALPHANODE_WORKER_KEY", "key-for-this-test")
    assert gm.post("/api/drafts/next", json={}).status_code == 401
    assert aic.get("/api/summaries", params=W).status_code == 403
    assert listed(zic)["state"] == "waiting"  # the ZIC has not approved the form yet
    act(zic, "Kota", "accept")
    assert listed(zic)["state"] == "empty" and not listed(zic, "state", "") and listed(gm, "state", "")["state"] == "waiting"

    for _ in range(60):
        job = model.post("/api/drafts/next", json={}).json()
        few = min(4, len(re.findall(r"^\[\d+\]", job["messages"][1]["content"], re.M)))
        good = {"sentences": [{"text": "कई जगह स्थिति खराब है।", "sources": list(range(1, few + 1))}]}
        send = lambda draft: model.post("/api/drafts/done", json={**{k: job[k] for k in ("level", "name", "period", "source")}, "model": "m", "draft": draft}).json()
        if job["name"] == "Kota":
            break
        assert send(good) == {"problems": []}
    assert "ADM" not in str(job["messages"]) and "AIC-007" not in str(job["messages"]) and "भाजपा" not in str(job["messages"])
    assert send({"sentences": [{"text": "99999 शिकायतें।", "sources": [1]}]})["problems"]
    again = model.post("/api/drafts/next", json={}).json()
    assert again["name"] == "Kota" and "99999" in again["messages"][1]["content"]  # it is told what was wrong
    before = shown()
    good["sentences"][0]["text"] = "कई जगह [1] स्थिति खराब है। [1, 2]"  # source numbers inside the text are taken out
    assert send(good) == {"problems": []} and listed(zic)["state"] == "draft" and shown() == before
    assert "[" not in str(listed(zic)["draft"][0]["text"]) and "कई जगह स्थिति खराब है।" in str(listed(zic)["draft"])

    w = listed(zic)
    assert step(world("AIC-007"), w, "approve", text="x").status_code == 403
    assert step(zic, w, "approve", text=" ").status_code == 422
    assert step(zic, w, "approve", text="कोटा में 777 शिकायतें।").json()["check"] and shown() == before
    assert step(zic, w, "approve", text="कोटा में कई जगह स्थिति खराब है।").json() == {"ok": True}
    assert shown() == "कोटा में कई जगह स्थिति खराब है।" and listed(gm)["approved_by"] == "ZIC-02"
    assert log(adm)[0][:2] == ("ZIC-02", "summary_approved") and "Kota" in log(adm)[0][2]
    r = gm.get("/api/report", params={**W, "format": "xlsx", "level": "district", "name": "Kota"})
    assert "कोटा में कई जगह स्थिति खराब है।" in [x[4] for x in openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0].values]
    act(gm, "Kota", "approve")
    assert shown() == "कोटा में कई जगह स्थिति खराब है।"  # the report itself did not change
    move(adm, "Kota", "reopen", "Again")
    f = form(adm, "Kota")["answers"]
    f[14] = {**f[14], "details": "A new fact", "score": -2}
    assert save(adm, "Kota", answers={14: f[14]}).status_code == 200
    assert listed(gm)["state"] == "changed" and shown() != "कोटा में कई जगह स्थिति खराब है।"
    assert step(gm, w, "approve", text="पुराना।").status_code == 409


def test_a_division_is_written_from_the_approved_summaries_of_its_districts(world, monkeypatch):
    gm, adm = world("GM-01"), world("ADM-01")
    items = lambda: {(w["level"], w["name"]): w for w in gm.get("/api/summaries", params=W).json()["items"]}
    for w in items().values():
        if w["level"] == "district" and w["state"] == "empty":
            assert gm.post("/api/summaries", params=W, json={"level": "district", "name": w["name"], "source": w["source"], "action": "approve",
                                                              "text": f"{rules.HINDI[w['name']]} की बात।"}).json() == {"ok": True}
    now = items()
    kota = now["division", "Kota"]
    assert kota["state"] == "empty" and "झालावाड़ की बात।" in str(kota["sources"]) and "बूंदी" in kota["sources"][0]["text"]
    assert now["state", ""]["state"] == "empty" and "चिंता" in now["state", ""]["sources"][0]["text"]
    ask = {"level": "division", "name": "Kota", "source": kota["source"], "action": "draft"}
    assert gm.post("/api/summaries", params=W, json=ask).status_code == 422  # drafting is off, writing by hand is not
    assert gm.post("/api/summaries", params=W, json={**ask, "action": "approve", "text": "संभाग की बात।"}).json() == {"ok": True}
    assert gm.get("/api/summary", params=W).json()["zones"]["Kota"] == ["संभाग की बात।"]


# ---------- Sign in with Google

class FakeGoogle:
    """Signs ID tokens with a key of its own, which the server then takes for one of Google's."""

    def __init__(self, monkeypatch):
        import base64 as b64
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        self.key, self.other = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
        self.b64 = lambda raw: b64.urlsafe_b64encode(raw).rstrip(b"=").decode()
        self.hashes, self.padding = hashes, padding
        n = self.key.public_key().public_numbers()
        jwk = {"kty": "RSA", "kid": "k1", "alg": "RS256", "n": self.b64(n.n.to_bytes(256, "big")), "e": self.b64(n.e.to_bytes(3, "big"))}
        monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
        monkeypatch.delenv("GOOGLE_DOMAIN", raising=False)
        monkeypatch.setattr(google_login, "KEYS", google_login._Keys(fetch=lambda: ({"keys": [jwk]}, 3600)))

    def token(self, email="ravi@alphanc.in", key=None, alg="RS256", **claims):
        now = int(time.time())
        body = {"iss": "https://accounts.google.com", "aud": "test-client.apps.googleusercontent.com", "sub": "1", "email": email,
                "email_verified": True, "hd": "alphanc.in", "iat": now, "exp": now + 3600, **claims}
        body = {k: v for k, v in body.items() if v is not None}
        start = f"{self.b64(json.dumps({'alg': alg, 'kid': 'k1', 'typ': 'JWT'}).encode())}.{self.b64(json.dumps(body).encode())}"
        sig = (key or self.key).sign(start.encode(), self.padding.PKCS1v15(), self.hashes.SHA256())
        return f"{start}.{self.b64(sig)}"


def test_google_tokens_are_checked(monkeypatch):
    g = FakeGoogle(monkeypatch)
    assert google_login.check(g.token("Ravi@AlphaNC.in")) == "ravi@alphanc.in"
    refused = {
        "signed by someone else": g.token(key=g.other),
        "for another app": g.token(aud="someone-else"),
        "not by Google": g.token(iss="https://evil.example"),
        "expired": g.token(exp=int(time.time()) - 3600),
        "email not verified": g.token(email_verified=False),
        "a personal Gmail": g.token("ravi@gmail.com", hd=None),
        "another Workspace": g.token("ravi@other.in", hd="other.in"),
        "the domain claimed without its email": g.token("ravi@gmail.com"),
        "no algorithm": g.token(alg="none"),
        "rubbish": "a.b.c",
    }
    for what, token in refused.items():
        try:
            google_login.check(token)
        except google_login.Refused:
            continue
        pytest.fail(f"took a token {what}")
    with pytest.raises(google_login.Refused) as e:
        google_login.check(g.token("ravi@gmail.com", hd=None))
    assert e.value.wrong_domain
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    with pytest.raises(google_login.Refused):
        google_login.check(g.token())


def test_sign_in_with_google(world, monkeypatch):
    g = FakeGoogle(monkeypatch)

    def google(token):
        s = TestClient(main.app, headers={"x-alphanode": "1"})
        s.answer = s.post("/api/sign-in/google", json={"credential": token})
        return s

    assert TestClient(main.app).get("/api/sign-in/options").json() == {"google_client_id": "test-client.apps.googleusercontent.com", "google_domain": "alphanc.in"}
    assert google(g.token()).answer.status_code == 401  # on no account yet
    adm = world("ADM-01")
    assert adm.patch("/api/users/AIC-007", json={"email": "ravi@gmail.com"}).status_code == 422
    assert adm.patch("/api/users/AIC-007", json={"email": " Ravi@alphanc.in "}).status_code == 200
    assert adm.patch("/api/users/GM-01", json={"email": "ravi@alphanc.in"}).status_code == 409  # on one account only
    assert next(u for u in adm.get("/api/users").json() if u["id"] == "AIC-007")["email"] == "ravi@alphanc.in"

    a = google(g.token())
    assert a.answer.status_code == 200 and a.get("/api/me").json()["districts"] == ["Bundi", "Kota"]
    cookie = a.answer.headers["set-cookie"].lower()
    assert f"max-age={6 * 3600}" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    with db.tx(read=True) as c:
        s = c.sessions.find_one({"user_id": "AIC-007", "method": "google"})
        assert s["expires"] - time.time() <= 6 * 3600
    assert google(g.token("ravi@gmail.com", hd=None)).answer.json()["detail"] == "Use your @alphanc.in Google account."
    assert google(g.token(key=g.other)).answer.status_code == 401

    # A temporary password does not hold up someone who signed in with Google
    made = adm.post("/api/users", json={"id": "AIC-901", "role": "AIC", "districts": ["Baran"], "email": "meera@alphanc.in"}).json()
    assert made["id"] == "AIC-901"
    m = google(g.token("meera@alphanc.in"))
    assert m.get("/api/forms", params=W).status_code == 200
    assert world("AIC-901", made["password"]).get("/api/forms", params=W).status_code == 403  # with the password it still does

    # Turned off: the open session stops at the next request, and Google cannot open a new one
    adm.patch("/api/users/AIC-007", json={"active": False})
    assert a.get("/api/me").status_code == 401
    assert google(g.token()).answer.json()["detail"] == "Your account is turned off. Ask the Super Admin."
    adm.patch("/api/users/AIC-007", json={"active": True})
    a = google(g.token())
    assert a.get("/api/me").status_code == 200

    # A new email ends the sessions of the old Google account, not the password ones
    p = world("AIC-007")
    adm.patch("/api/users/AIC-007", json={"email": ""})
    assert a.get("/api/me").status_code == 401 and p.get("/api/me").status_code == 200
    assert google(g.token()).answer.status_code == 401
    acts = [r["action"] for r in adm.get("/api/activity").json()["rows"]]
    assert {"sign_in_google", "google_unknown", "user_email"} <= set(acts)


def test_sessions_last_6_hours_at_most(world):
    assert auth.SESSION_SECONDS <= 6 * 3600
    world("GM-01")
    with db.tx(read=True) as c:
        assert c.sessions.find_one({"user_id": "GM-01"})["expires"] - time.time() <= 6 * 3600
