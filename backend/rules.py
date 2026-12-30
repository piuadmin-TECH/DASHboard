"""Topics, stages and the checks every form must pass. No database code here."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

GEO = json.loads((Path(__file__).parent / "data" / "geography.json").read_text(encoding="utf-8"))
ZONES = GEO["zones"]
DISTRICTS = sorted(d for ds in ZONES.values() for d in ds)
ACS = {d: [a["no"] for a in GEO["constituencies"] if a["district"] == d] for d in DISTRICTS}
AC_NAMES = {a["no"]: a["hindi"] for a in GEO["constituencies"]}
HINDI = GEO["hindi"]  # district and zone names as shown on screen

# A district shared by several AICs has one form for each of them, named "Kota 1", "Kota 2" and so on, with only that
# AIC's constituencies. Everywhere else a form has the name of its district. Which forms there are is in the table areas
# and can be changed at any time (areas.py), so each saved form also keeps its own list of constituencies.
def district_of(name):
    """The district of a form."""
    whole = re.sub(r" \d+$", "", name)
    return whole if whole in ACS else name


def hindi(name):
    """The name of a form, district or zone as shown on screen."""
    d = district_of(name)
    return HINDI[d] if d == name else f"{HINDI[d]} (भाग {name[len(d) + 1:]})"


TOPICS = [  # as shown on the form; the short English names for charts are in frontend/src/logic.js
    "कानून-व्यवस्था",
    "भारतीय जनता पार्टी (भाजपा)",
    "भारतीय राष्ट्रीय कांग्रेस (कांग्रेस)",
    "राष्ट्रीय लोकतांत्रिक पार्टी (आरएलपी)",
    "तीसरा मोर्चा",
    "प्रशासनिक सेवा वितरण",
    "सामाजिक स्थिति एवं सौहार्द",
    "युवा एवं रोजगार",
    "किसान एवं सिंचाई",
    "जनजातीय यथास्थिति, मुद्दे एवं रुझान",
    "अनुसूचित जनजाति (एसटी): यथास्थिति, मुद्दे एवं रुझान",
    "महिला सुरक्षा एवं कल्याण",
    "अन्य पिछड़ा वर्ग (ओबीसी): गुर्जर एवं जाट समुदाय के रुझान तथा मुद्दे",
    "सामान्य वर्ग के रुझान एवं मुद्दे",
    "जल संबंधी मुद्दे",
    "वर्तमान विधायक की सक्रियता एवं गतिविधियाँ",
    "नवीनतम राजनीतिक घटनाक्रम",
    "भ्रष्टाचार",
    "पर्यावरण",
    "अन्य",
]

STAGES = {
    "draft": "With AIC", "zic": "With ZIC", "gm": "With GM", "returned_aic": "Returned to AIC",
    "returned_zic": "Returned to ZIC", "approved": "Approved", "rejected": "Rejected", "removed": "Removed",
}
STAGES_HINDI = {  # used in the Excel and Word files
    "draft": "AIC के पास", "zic": "ZIC के पास", "gm": "GM के पास", "returned_aic": "AIC को वापस",
    "returned_zic": "ZIC को वापस", "approved": "स्वीकृत", "rejected": "अस्वीकृत", "removed": "हटाया गया",
}
# "Compared with last time" is no longer asked or shown. Answers saved earlier keep it in the database.
CHANGES = ("", "Better", "Same", "Worse")

# (role, action): (stages it is allowed from, stage it leads to, is a remark required)
ACTIONS = {
    ("AIC", "submit"): (("draft", "returned_aic"), "zic", False),
    ("ZIC", "take"): (("draft", "returned_aic"), "zic", False),
    ("ZIC", "accept"): (("zic", "returned_zic"), "gm", False),
    ("ZIC", "return_aic"): (("zic", "returned_zic"), "returned_aic", True),
    ("GM", "take"): (("draft", "returned_aic", "zic", "returned_zic"), "gm", False),
    ("GM", "approve"): (("gm",), "approved", False),
    ("GM", "return_zic"): (("gm",), "returned_zic", True),
    ("GM", "return_aic"): (("gm",), "returned_aic", True),
    ("GM", "reject"): (("gm",), "rejected", True),
    # Removing keeps everything that was written. Restoring gives it back to the AIC.
    ("AIC", "remove"): (("draft", "returned_aic"), "removed", False),
    ("ZIC", "remove"): (("zic", "returned_zic"), "removed", True),
    ("GM", "remove"): (("gm",), "removed", True),
    **{(role, "restore"): (("removed",), "draft", False) for role in ("AIC", "ZIC", "GM", "Super Admin")},
}
AIC_HAS, ZIC_HAS = ("draft", "returned_aic"), ("zic", "returned_zic")
OPEN = AIC_HAS + ZIC_HAS + ("gm",)
# The Super Admin can work on a form at every stage without taking it from anyone.
ACTIONS |= {("Super Admin", action): rule for action, rule in {
    "submit": (AIC_HAS, "zic", False),
    "accept": (ZIC_HAS, "gm", False),
    "approve": (OPEN, "approved", False),
    "return_zic": (("gm",), "returned_zic", True),
    "return_aic": (ZIC_HAS + ("gm",), "returned_aic", True),
    "reject": (ZIC_HAS + ("gm",), "rejected", True),
    "remove": (OPEN + ("rejected",), "removed", True),
    "reopen": (("approved", "rejected"), "gm", True),
}.items()}
# Whoever has the form can fill it in and change it. A ZIC, GM or Super Admin can also add remarks.
HOLDS = {"AIC": AIC_HAS, "ZIC": ZIC_HAS, "GM": ("gm",), "Super Admin": OPEN}


def get_marks(saved):
    """The decisions on single topics, the topics that were returned, and the topics whose remark or decision by the
    Super Admin is still being written: the form has not moved since."""
    return {"points": {}, "fix": [], "open": [], **saved}


def locked(role, stage, marks):
    """When only some topics were returned, the others cannot be changed. The Super Admin can still change them."""
    if role == "Super Admin" or not stage.startswith("returned") or not marks["fix"]:
        return []
    return [i for i in range(len(TOPICS)) if i not in marks["fix"]]


def can_mark(role, stage):
    """Whoever could return the form can approve or return each topic."""
    return (role, "return_aic") in ACTIONS and stage in ACTIONS[role, "return_aic"][0]


def tag(role):
    """The short name shown beside remarks and changes."""
    return "Admin" if role == "Super Admin" else role


def actions_for(role, stage):
    return [action for (r, action), (stages, _, _) in ACTIONS.items() if r == role and stage in stages]


IST = timezone(timedelta(hours=5, minutes=30))


def current_period():
    """This month in India, as YYYY-MM. Forms from the weekly version keep their own date, YYYY-MM-DD."""
    return datetime.now(IST).strftime("%Y-%m")


def zone_of(name):
    return next(z for z, ds in ZONES.items() if district_of(name) in ds)


def blank_answers():
    return [{"acs": [], "score": None, "change": "", "title": "", "details": "", "none": False} for _ in TOPICS]


def with_new_topics(answers):
    """Answers saved when the form had 18 topics: 18 and 19 were added before the last one, which is now 20."""
    return [*answers[:17], *blank_answers()[17:19], answers[17]] if answers and len(answers) == 18 else answers


def clean_text(value, limit=4000):
    if not isinstance(value, str):
        raise ValueError("Text expected.")
    # Control characters break Excel and Word files.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value)[:limit]


def _score(value):
    if value is None or (type(value) is int and -2 <= value <= 2):
        return value
    raise ValueError("A score must be a whole number from -2 to +2.")


def clean_answer(raw, allowed):
    """Keep only known fields with valid values. Raises ValueError on anything else."""
    if not isinstance(raw, dict):
        raise ValueError("An answer is not in the right form.")
    acs = raw.get("acs") or []
    if not isinstance(acs, list) or any(a not in allowed for a in acs):
        raise ValueError("Choose only constituencies that belong to this form.")
    change = raw.get("change") or ""
    if change not in CHANGES:
        raise ValueError("Change must be Better, Same or Worse.")
    return {"acs": sorted(set(acs)), "score": _score(raw.get("score")), "change": change,
            "title": clean_text(raw.get("title") or "", 120), "details": clean_text(raw.get("details") or ""), "none": raw.get("none") is True}


def is_done(a):
    return a["none"] or bool(a["acs"] and a["score"] is not None and a["title"].strip() and a["details"].strip())


def missing_topics(answers):
    return [TOPICS[i] for i, a in enumerate(answers) if not is_done(a)]


def scores(answers):
    return [None if a["none"] else a["score"] for a in answers]


def last_submit(history):
    """The history entry of the latest submission: by the AIC, or by whoever took the form over."""
    return next((h for h in reversed(history) if h["action"] in ("submit", "take")), None)
