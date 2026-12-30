"""First-time setup.

  python seed.py            sample people and 8 months of made-up forms
  python seed.py --empty    only the Super Admin, for real use
  python seed.py --online   the online test version: one AIC and one ZIC login for each ZIC area, a GM, five DHs and a
                            Super Admin, 7 past months of made-up reports and empty forms for this month.
                            Needs DEMO_SECRET.
"""
import argparse
import base64
import hashlib
import hmac
import os
import random
import sys
from datetime import date

import areas
import auth
import db
import rules

PARTY = ("स्थानीय इकाइयों में मतभेद|कुछ स्थानीय इकाइयों ने अलग-अलग बैठकें कीं।", "नियमित बैठक हुई|स्थानीय इकाइयों की बैठक तय समय पर हुई।",
         "इकाइयाँ मिलकर काम कर रही हैं|बूथ स्तर की बैठकों में अच्छी भागीदारी रही।")
TEXT = [  # "heading|description" for a bad, neutral and good score
    ("चोरी की घटनाएँ बढ़ीं|रात में चोरी और पुलिस के देर से पहुँचने की शिकायतें मिलीं।", "कोई गंभीर घटना नहीं|इस महीने कोई गंभीर घटना नहीं हुई।", "पुलिस गश्त नियमित|लोग रात में भी सुरक्षित महसूस करते हैं।"),
    PARTY, PARTY, PARTY, PARTY,
    ("आवेदन कई सप्ताह से लंबित|दफ़्तरों में प्रमाण पत्र के आवेदन अटके हैं।", "सेवा शिविर लगे|शिविरों के नतीजे मिले-जुले रहे।", "लंबित आवेदन निपट रहे हैं|सेवा शिविरों में काम तेज़ी से हो रहा है।"),
    ("स्थानीय विवाद के बाद तनाव|बुज़ुर्ग सुलह करा रहे हैं।", "स्थिति सामान्य|कोई बदलाव नहीं बताया गया।", "कार्यक्रम शांति से हुए|सामुदायिक कार्यक्रमों में सभी ने भाग लिया।"),
    ("स्थानीय रोज़गार की कमी|युवाओं का कहना है कि काम के लिए बाहर जाना पड़ता है।", "रोज़गार मेला तय|नतीजा अभी नहीं आया।", "नए प्रशिक्षण बैच शुरू|युवाओं ने अच्छी संख्या में नाम लिखवाए।"),
    ("नहर का पानी देर से|पानी अंतिम छोर के खेतों तक देर से पहुँच रहा है।", "पानी के कार्यक्रम का इंतज़ार|किसान नए कार्यक्रम का इंतज़ार कर रहे हैं।", "सिंचाई समय पर|पानी तय कार्यक्रम के अनुसार मिल रहा है।"),
    ("वन भूमि के दावे लंबित|कई परिवारों के दावे अभी तक नहीं निपटे।", "स्थिति पहले जैसी|कोई बदलाव नहीं बताया गया।", "भूमि दावे निपट रहे हैं|इस महीने कई लंबित दावे निपटाए गए।"),
    ("छात्रवृत्ति में देरी|कई विद्यार्थियों की छात्रवृत्ति अभी तक नहीं आई।", "स्थिति पहले जैसी|कोई बदलाव नहीं बताया गया।", "योजनाओं का लाभ मिल रहा है|शिविर में कई परिवारों के आवेदन पूरे हुए।"),
    ("स्ट्रीट लाइट की माँग|महिलाओं ने स्ट्रीट लाइट और रात की गश्त की माँग की।", "हेल्पडेस्क खुला|अभी कम लोग आए हैं।", "हेल्पडेस्क अच्छा चल रहा है|महिलाएँ मदद के लिए पहुँच रही हैं।"),
    ("पुरानी माँगें अधूरी|सामुदायिक समूहों ने अधूरी माँगें उठाईं।", "मिली-जुली प्रतिक्रिया|कोई एक माँग सामने नहीं आई।", "सामुदायिक बैठकें अच्छी रहीं|लोगों ने योजनाओं की जानकारी ली।"),
    ("योजनाओं का लाभ नहीं|पात्र परिवारों को लाभ न मिलने की शिकायतें हैं।", "कोई नया मुद्दा नहीं|इस महीने कोई नया मुद्दा नहीं बताया गया।", "जनसभा में अच्छी प्रतिक्रिया|लोगों ने अपने सुझाव दिए।"),
    ("पानी एक दिन छोड़कर|पीने का पानी एक दिन छोड़कर आता है।", "आपूर्ति सामान्य|ज़्यादातर इलाकों में पानी समय पर आ रहा है।", "नई पाइपलाइन चालू|नई पाइपलाइन से आपूर्ति शुरू हो गई है।"),
    ("क्षेत्र में कम दौरे|लोगों का कहना है कि विधायक से मिलना मुश्किल है।", "सामान्य गतिविधि|विधायक ने एक जनसुनवाई की।", "जनसुनवाई नियमित|विधायक ने कई गाँवों का दौरा किया।"),
    ("स्थानीय नेताओं में खींचतान|पंचायत स्तर पर मतभेद की चर्चा है।", "कोई बड़ा घटनाक्रम नहीं|राजनीतिक स्थिति पहले जैसी है।", "शांत राजनीतिक माहौल|सभी दलों की सभाएँ शांति से हुईं।"),
    ("काम के बदले पैसे माँगने की शिकायत|लोगों ने दफ़्तर में पैसे माँगे जाने की शिकायत की।", "कोई नई शिकायत नहीं|इस महीने भ्रष्टाचार की कोई नई शिकायत नहीं मिली।", "शिकायतों पर कार्रवाई|मिली शिकायतों की जाँच शुरू हुई और लोगों ने इसे सराहा।"),
    ("कचरे और धुएँ की शिकायत|लोगों ने खुले में कचरा जलाने की शिकायत की।", "स्थिति पहले जैसी|कोई बदलाव नहीं बताया गया।", "पौधारोपण अभियान चला|स्थानीय लोगों ने पौधारोपण में अच्छी भागीदारी की।"),
    ("सड़क मरम्मत की माँग|मुख्य सड़क पर गड्ढों की शिकायतें हैं।", "और कुछ नहीं|अन्य कोई बात नहीं बताई गई।", "सड़क का काम पूरा|मुख्य सड़क की मरम्मत पूरी हो गई।"),
]
LEAN = {7: -1, 8: -1, 14: -1, 9: 1, 12: 1, 13: 1}
UNFILLED = (9, 13, 14)  # topics left empty in the sample drafts


def sample_answers(r, district, mood):
    out = []
    for i in range(len(rules.TOPICS)):
        score = max(-2, min(2, r.choice((-1, 0, 0, 1)) + mood + r.choice((0, LEAN.get(i, 0)))))
        every = rules.ACS[district]
        acs = every if r.random() < .3 else r.sample(every, min(len(every), r.randint(1, 3)))
        title, details = TEXT[i][0 if score < 0 else 2 if score > 0 else 1].split("|")
        out.append({"acs": sorted(acs), "score": score, "change": "",
                    "title": title, "details": details, "none": False})
    return out


def sample(c, password):
    hashed = auth.hash_password(password)
    zic = {z: f"ZIC-{n:02d}" for n, z in enumerate(rules.ZONES, 1)}
    aic = {"Kota": "AIC-007", "Bundi": "AIC-007"}
    for n, d in enumerate((d for d in rules.DISTRICTS if d not in aic), 11):
        aic[d] = f"AIC-{n:03d}"
    people = [("ADM-01", "Super Admin"), ("GM-01", "GM")] + [(i, "ZIC") for i in zic.values()] \
        + [(i, "AIC") for i in sorted(set(aic.values()))]
    c.users.insert_many([auth.new_user(i, r, hashed) for i, r in people])
    c.seats.insert_many([{"role": role, "district": d, "user_id": who} for d in rules.DISTRICTS for role, who in (("AIC", aic[d]), ("ZIC", zic[rules.zone_of(d)]))])
    forms, moves, approved = [], [], []

    fixed = {"Kota": "zic", "Bundi": "draft", "Baran": "returned_aic", "Jhalawar": "gm"}
    this = date.fromisoformat(rules.current_period() + "-01")
    for back in range(7, -1, -1):
        month = this.year * 12 + this.month - 1 - back
        period = f"{month // 12}-{month % 12 + 1:02d}"
        for d in rules.DISTRICTS:
            r = random.Random(f"{d}{period}")
            mood = random.Random(d).choice((-1, 0, 0, 0, 1))
            stage = "approved" if back else fixed.get(d) or r.choice(("approved", "approved", "gm", "zic", "draft"))
            answers = sample_answers(r, d, mood)
            sent, remarks = answers, {}
            zid = zic[rules.zone_of(d)]
            log = [(aic[d], "AIC", "submit", "")]
            if stage in ("gm", "approved"):
                log.append((zid, "ZIC", "accept", "ब्लॉक टीम से जाँच कर ली है।"))
            if stage == "approved":
                log.append(("GM-01", "GM", "approve", ""))
            if stage == "returned_aic":
                remarks = {"14": {"ZIC": "गाँवों की संख्या जोड़ें।"}}
                log.append((zid, "ZIC", "return_aic", "विषय 15 में और विवरण चाहिए।"))
            if stage == "draft":
                sent, log, answers = None, [], list(answers)
                for i in UNFILLED:
                    answers[i] = rules.blank_answers()[i]
            forms.append(areas.new_form(d, period, answers, rules.ACS[d], stage=stage, sent=sent, remarks=remarks))
            for n, (who, role, action, note) in enumerate(log):
                at = f"{period}-{25 + n if back else 1:02d}T{10 + n}:00:00+05:30"
                moves.append({"district": d, "period": period, "user_id": who, "role": role, "action": action, "note": note, "at": at})
                if action == "approve":
                    approved.append({"district": d, "period": period, "answers": sent, "filled_by": aic[d], "accepted_by": zid, "approved_by": who, "approved_at": at})
    c.forms.insert_many(forms)
    c.add("history", moves)
    c.approved_forms.insert_many(approved)


# The online testers: login number -> districts. Each ZIC area has an AIC login to fill in and a ZIC login to approve.
# These are whole districts; data/shared.json then divides the shared ones, and gives a part to another login if it is in
# that one's area. Jaipur's two ZICs share login 6, so there is no 5. The Super Admin can change it on the Mapping page.
TESTERS = {
    1: rules.ZONES["Bikaner"], 2: rules.ZONES["Udaipur"],
    3: ["Jodhpur", "Pali", "Jalore", "Sirohi"], 4: ["Barmer", "Balotara", "Jaisalmer", "Phalodi"],
    6: rules.ZONES["Jaipur"], 7: rules.ZONES["Bharatpur"], 8: rules.ZONES["Ajmer"], 9: rules.ZONES["Kota"],
}


def online_password(secret, user_id):
    """Each login gets its own password, worked out from one secret, so no password is stored in the code."""
    text = base64.b32encode(hmac.new(secret.encode(), user_id.encode(), hashlib.sha256).digest()).decode().lower()
    return "-".join(text[i:i + 4] for i in (0, 4, 8))


def online(c, secret):
    """Sample reports with one tester for each ZIC area, who fills in as AIC-01 and approves as ZIC-01, and so on."""
    sample(c, secret)
    period = {"period": rules.current_period()}
    c.history.delete_many(period)
    c.approved_forms.delete_many(period)
    c.forms.update_many(period, {"$set": {"stage": "draft", "draft": rules.blank_answers(), "sent": None, "remarks": {}}})
    heads = [f"DH-{n:02d}" for n in range(1, 6)]  # the five DHs have Super Admin access, each with their own login
    c.users.insert_many([auth.new_user(i, "Super Admin", "-") for i in heads])
    ids = ["ADM-01", "GM-01", *heads]
    for n, districts in TESTERS.items():
        aic, zic = f"AIC-{n:02d}", f"ZIC-{n:02d}"
        ids += [aic, zic]
        for person, role in ((aic, "AIC"), (zic, "ZIC")):
            if not c.users.find_one({"_id": person}):
                c.users.insert_one(auth.new_user(person, role, "-"))
            for collection in (c.seats, c.history):
                collection.update_many({"role": role, "district": {"$in": districts}}, {"$set": {"user_id": person}})
        c.approved_forms.update_many({"district": {"$in": districts}}, {"$set": {"filled_by": aic, "accepted_by": zic}})
    c.users.delete_many({"_id": {"$nin": ids}})
    for i in ids:
        c.users.update_one({"_id": i}, {"$set": {"password": auth.hash_password(online_password(secret, i))}})
    c.areas.delete_many({})
    areas.start(c)  # with the shared districts


def main():
    p = argparse.ArgumentParser(description="First-time setup")
    p.add_argument("--empty", action="store_true", help="only create the Super Admin")
    p.add_argument("--online", action="store_true", help="the online test version")
    p.add_argument("--password", help="choose the password instead of a random one")
    args = p.parse_args()
    if args.password and len(args.password) < 10:
        sys.exit("Use at least 10 characters for the password.")
    secret = os.environ.get("DEMO_SECRET", "")
    if args.online and len(secret) < 20:
        sys.exit("Set DEMO_SECRET to at least 20 characters.")
    password = args.password or auth.temporary_password()
    db.init()
    with db.tx() as c:
        if args.online:  # runs at every start, and never touches a database that has people in it
            if not c.users.find_one():
                online(c, secret)
            print("The online test version is ready.")
            return
        if c.users.find_one():
            sys.exit("Already set up. To start again, use an empty database: another name at the end of MONGODB_URL.")
        if args.empty:
            c.users.insert_one(auth.new_user("ADM-01", "Super Admin", auth.hash_password(password), must_change=True))
        else:
            sample(c, password)
    print("Ready. Sign in at " + os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:8000"))
    print("  IDs:      " + ("ADM-01" if args.empty else "AIC-007  ZIC-02  GM-01  ADM-01"))
    print("  Password: " + password + ("  (you will be asked to change it)" if args.empty else "  (the same for every sample ID)"))


if __name__ == "__main__":
    try:
        main()
    finally:
        db.close()
