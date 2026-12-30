"""The written summary of a report. Fixed rules only: scores, topic names and the AIC's own headings, nothing invented.

A score says whether a topic hurts (−2) or helps (+2) the state government. It does not rate how good or bad things are.

A text comes back as a list of pieces; every second piece is shown in bold.
"""
from collections import Counter

from rules import AC_NAMES, ZONES, district_of, hindi, scores

# Short topic names, the same as METRICS in frontend/src/logic.js (a test compares them).
NAMES = ["कानून-व्यवस्था", "भाजपा", "कांग्रेस", "आरएलपी", "तीसरा मोर्चा", "प्रशासनिक सेवाएँ", "सामाजिक सौहार्द",
         "युवा एवं रोजगार", "किसान एवं सिंचाई", "जनजातीय मुद्दे", "अनुसूचित जनजाति के मुद्दे", "महिला सुरक्षा एवं कल्याण", "ओबीसी: गुर्जर एवं जाट",
         "सामान्य वर्ग", "जल संबंधी मुद्दे", "विधायक की सक्रियता", "राजनीतिक घटनाक्रम", "भ्रष्टाचार", "पर्यावरण", "अन्य"]
PARTY = range(1, 5)  # never mixed into an average with the others
CORE = [i for i in range(len(NAMES)) if i not in PARTY]
NO_BAD = "कोई भी मुद्दा राज्य सरकार के लिए नकारात्मक नहीं है।"
MARK = "\x01"  # around bold words; people's own text cannot contain it (rules.clean_text)


def signed(x, digits=0):
    r = round(x + 0.0, digits)
    return ("+" if r > 0 else "−" if r < 0 else "") + f"{abs(r):.{digits}f}"


def join(names):
    return ", ".join(names[:-1]) + " और " + names[-1] if len(names) > 1 else "".join(names)


def bold(name):
    return f"{MARK}{name}{MARK}"


def pieces(sentences):
    return " ".join(sentences).split(MARK)


def plain(text):
    return "".join(text)


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def average(forms, topics=None):
    """The average of all scores, or of these topics only. Without the party topics."""
    return mean(s for f in forms for i, s in enumerate(scores(f["answers"])) if i in CORE and (topics is None or i in topics))


def one(answers, topics=range(len(NAMES)), short=False):
    """One district, or only the topics that name one constituency. `short` keeps the worst two and the best."""
    def said(i):
        title = answers[i]["title"].strip().rstrip("।")
        return f": “{title}”" if title else ""

    score = scores(answers)
    issues = [i for i in topics if i in CORE and score[i] is not None]
    bad = sorted((i for i in issues if score[i] < 0), key=lambda i: score[i])
    good = sorted((i for i in issues if score[i] > 0), key=lambda i: -score[i])
    normal = [i for i in issues if score[i] == 0]
    nothing = [i for i in topics if answers[i]["none"]]
    empty = [i for i in topics if score[i] is None and not answers[i]["none"]]
    party = [i for i in topics if i in PARTY and score[i] is not None]
    out = []
    if bad:
        out.append(f"{len(issues)} {'मुद्दे' if len(issues) == 1 else 'मुद्दों'} में से {len(bad)} राज्य सरकार के लिए नकारात्मक {'है' if len(bad) == 1 else 'हैं'}।")
        out.append(f"सरकार के लिए सबसे बड़ी चिंता {bold(NAMES[bad[0]])} ({signed(score[bad[0]])}) है{said(bad[0])}।")
        named = 2 if short else 3
        if bad[1:named]:
            out.append("इसके बाद " + join([f"{NAMES[i]} ({signed(score[i])}){said(i)}" for i in bad[1:named]]) + "।")
        if bad[named:] and short:
            out.append(f"{len(bad) - named} और {'मुद्दे' if len(bad) - named == 1 else 'मुद्दों'} में स्कोर शून्य से नीचे है।")
        elif bad[named:]:
            out.append(join([NAMES[i] for i in bad[named:]]) + " में भी स्कोर शून्य से नीचे है।")
    elif issues:
        out.append(NO_BAD)
    if good:
        out.append(f"सरकार के लिए सबसे सकारात्मक मुद्दा {bold(NAMES[good[0]])} ({signed(score[good[0]])}) है{said(good[0])}।")
        if good[1:] and not short:
            out.append(join([NAMES[i] for i in good[1:]]) + (" भी सकारात्मक है।" if len(good) == 2 else " भी सकारात्मक हैं।"))
    if short and out:
        return pieces(out)
    if normal:
        out.append(join([NAMES[i] for i in normal]) + " का स्कोर शून्य है।")
    if party:
        out.append("राजनीतिक दल: " + ", ".join(f"{NAMES[i]} {signed(score[i])}" for i in party) + "।")
    if nothing:
        out.append(join([NAMES[i] for i in nothing]) + " में बताने योग्य कुछ नहीं।")
    if empty:
        out.append(join([NAMES[i] for i in empty]) + " अभी नहीं भरा गया।")
    return pieces(out)


def by_district(forms):
    """One entry for each district. A district with several forms gets the average of their scores on each topic."""
    groups = {}
    for f in forms:
        groups.setdefault(district_of(f["district"]), []).append(f)
    return [{"district": d, "answers": group[0]["answers"] if len(group) == 1 else
             [{"score": mean(column), "none": False} for column in zip(*(scores(f["answers"]) for f in group))]} for d, group in groups.items()]


def district(forms, wanted=()):
    """The text of one district. The forms of a shared district are merged topic by topic; `wanted` are the names of all of them.

    Where the forms differ, each situation is shown with its constituencies. An average would hide it.
    """
    if len(forms) == 1 and forms[0]["district"] == district_of(forms[0]["district"]):
        return one(forms[0]["answers"])
    rows = []
    for i in CORE:
        said = sorted(((s, f["answers"][i]) for f in forms if (s := scores(f["answers"])[i]) is not None), key=lambda x: x[0])
        if said:
            rows.append((i, said))

    def places(said):
        return "; ".join((f"{join([AC_NAMES[n] for n in a['acs']])} में " if a["acs"] else "") + signed(s)
                         + (f" “{title}”" if (title := a["title"].strip().rstrip("।")) else "") for s, a in said if s)
    # The lowest score first, then the topic that is low in more constituencies.
    bad = sorted((r for r in rows if r[1][0][0] < 0), key=lambda r: (r[1][0][0], -sum(len(a["acs"]) for s, a in r[1] if s < 0)))
    good = sorted((r for r in rows if r[1][0][0] >= 0 and r[1][-1][0] > 0), key=lambda r: -r[1][-1][0])
    out = []
    for n, (i, said) in enumerate(bad[:3]):
        out.append(f"{'सरकार के लिए सबसे बड़ी चिंता ' if not n else ''}{bold(NAMES[i]) if not n else NAMES[i]}: {places(said)}।")
    if bad[3:]:
        out.append(join([NAMES[i] for i, _ in bad[3:]]) + " में भी कहीं-कहीं स्कोर शून्य से नीचे है।")
    if rows and not bad:
        out.append(NO_BAD)
    if good:
        out.append(f"सरकार के लिए सबसे सकारात्मक मुद्दा {bold(NAMES[good[0][0]])}: {places(good[0][1])}।")
    got = {f["district"] for f in forms}
    if missing := [d for d in wanted if d not in got]:
        out.append(join([hindi(d) for d in missing]) + " की रिपोर्ट अभी उपलब्ध नहीं है।")
    return pieces(out)


def below(forms, i):
    """The districts where this topic is below zero on any form, with the heading of the lowest one."""
    low = {}
    for f in forms:
        s, d = scores(f["answers"])[i], district_of(f["district"])
        if s is not None and s < 0 and (d not in low or s < low[d][0]):
            low[d] = (s, f["answers"][i]["title"].strip().rstrip("।"))
    return low


def detail(low, districts):
    """What lies behind a number: each district's heading in a division; the divisions and the usual heading in the state."""
    zones = {z: sum(d in ds for d in districts) for z, ds in ZONES.items() if any(d in ds for d in districts)}
    if len(zones) == 1:
        said = [f"{hindi(d)} “{title}”" for d, (_, title) in sorted(low.items(), key=lambda x: x[1][0]) if title][:4]
        return ", ".join(said) + "।" if said else ""
    most = sorted(((sum(d in ZONES[z] for d in low), z) for z in zones), key=lambda x: (-x[0], x[1]))[:2]
    text = "सबसे ज़्यादा " + join([f"{hindi(z)} ({zones[z]} में से {n})" for n, z in most if n]) + " संभाग में।"
    title, times = Counter(t for _, t in low.values() if t).most_common(1)[0] if any(t for _, t in low.values()) else ("", 0)
    return text + (f" सबसे आम शीर्षक “{title}”।" if times > 1 else "")


def constituency(answers, ac):
    """The topics that name this constituency, and their summary."""
    topics = [i for i, a in enumerate(answers) if not a["none"] and ac in a["acs"]]
    return topics, one(answers, topics) if topics else ["इस महीने किसी विषय में इस क्षेत्र का नाम नहीं है।"]


def many(forms, names):
    """A division or the state. `names` are all of its forms, and `forms` the reports received."""
    if not forms:
        return ["अभी किसी ज़िले की रिपोर्ट नहीं मिली।"]
    got = {f["district"] for f in forms}
    silent = [d for d in names if d not in got]
    districts = {district_of(d) for d in names}
    n, total = len(districts - {district_of(d) for d in silent}), len(districts)  # n: every form of the district is in
    each_form, forms = forms, by_district(forms)
    word = "ज़िले" if n == 1 else "ज़िलों"
    out = [f"सभी {n} {word} ने रिपोर्ट दी है।" if n == total and n > 1 else f"{total} में से {n} {word} ने रिपोर्ट दी है।"]
    topics = []
    for i in CORE:
        column = [s for f in forms if (s := scores(f["answers"])[i]) is not None]
        if column:
            topics.append((i, below(each_form, i), mean(column)))
    bad = sorted((t for t in topics if t[1]), key=lambda t: (-len(t[1]), t[2]))
    best = max(topics, key=lambda t: t[2], default=None)
    if bad:
        i, low, _ = bad[0]
        out.append(f"सरकार के लिए सबसे बड़ी चिंता {bold(NAMES[i])} है, जिसका स्कोर {len(low)} {'ज़िले' if len(low) == 1 else 'ज़िलों'} में शून्य से नीचे है।")
        if more := detail(low, districts):
            out.append(more)
        after = [f"{NAMES[i]} ({len(low)} {'ज़िला' if len(low) == 1 else 'ज़िले'})" for i, low, _ in bad[1:3]]
        if after:
            out.append(f"इसके बाद {join(after)} {'है' if len(after) == 1 else 'हैं'}।")
    elif topics:
        out.append(NO_BAD)
    if best and best[2] > 0:
        out.append(f"सरकार के लिए सबसे सकारात्मक मुद्दा {bold(NAMES[best[0]])} है, औसत {signed(best[2], 1)}।")
    each = sorted((a, f["district"]) for f in forms if (a := average([f])) is not None)
    weak = [hindi(d) for a, d in each[:min(3, len(forms) - 1)] if a < 0]
    if weak:
        out.append(f"सरकार के लिए सबसे नकारात्मक {'ज़िला' if len(weak) == 1 else 'ज़िले'} {join(weak)} {'है' if len(weak) == 1 else 'हैं'}।")
    # A district is named once when none of its forms is in, and by its missing part when another part is.
    started = {district_of(d) for d in got}
    silent = [hindi(d) for d in dict.fromkeys(d if district_of(d) in started else district_of(d) for d in silent)]
    if silent:
        out.append((join(silent) if len(silent) <= 6 else f"{', '.join(silent[:5])} और {len(silent) - 5} अन्य ज़िलों")
                   + " की रिपोर्ट अभी उपलब्ध नहीं है।")
    return pieces(out)
