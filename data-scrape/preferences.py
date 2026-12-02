"""Rule-based extraction of sublessor preferences and unit facts from free-text listing copy.

Every extracted value carries the text snippet that triggered it (`evidence`), so a person can
audit the rules. Rules favour precision over recall: when unsure, the field is left blank.
"""
from __future__ import annotations

import calendar
import re
from datetime import date

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1, "an": 1}
F = r"(?:female|females|woman|women|girl|girls|lady|ladies)"
M = r"(?:male|males|man|men|guy|guys|gentleman|gentlemen)"

GENDER_PREF = {
    "female": [
        rf"\b{F}[\s-]*(?:only|preferred|preferably|subletters?|tenants?|students?\s+(?:only|preferred))\b",
        rf"\b(?:looking\s+for|seeking|prefer(?:ably|red)?|want(?:ed|ing)?|need)\s+(?:a\s+|an\s+|one\s+|another\s+)?(?:\w+\s+){{0,2}}{F}\b",
        rf"\b{F}\s+(?:subletter|tenant|roommate)s?\s+wanted\b",
        r"\b(?:\d|one)\s*F\s+(?:sublet|subletter|tenant|only)\b", r"\bF\s+only\b",
        r"\bsublet(?:ting)?\s+to\s+(?:a\s+)?(?:female|woman|girl)",
    ],
    "male": [
        rf"\b{M}[\s-]*(?:only|preferred|preferably|subletters?|tenants?|students?\s+(?:only|preferred))\b",
        rf"\b(?:looking\s+for|seeking|prefer(?:ably|red)?|want(?:ed|ing)?|need)\s+(?:a\s+|an\s+|one\s+|another\s+)?(?:\w+\s+){{0,2}}{M}\b",
        rf"\b{M}\s+(?:subletter|tenant|roommate)s?\s+wanted\b",
        r"\b(?:\d|one)\s*M\s+(?:sublet|subletter|tenant|only)\b", r"\bM\s+only\b",
        r"\bsublet(?:ting)?\s+to\s+(?:a\s+)?(?:male|man|guy)",
    ],
    "any": [r"\b(?:any|all)\s+genders?\b", r"\bgender\s+(?:doesn'?t|does\s+not)\s+matter\b",
            r"\b(?:male\s+or\s+female|female\s+or\s+male|m/f|f/m)\b", r"\bco-?ed\b"],
}

ROOMMATE_GENDER = [
    (rf"\b(?:roommates?|housemates?|flatmates?)\s*(?:are|is|:)?\s*\(?\s*(?:both|all|two|three|\d)?\s*({F}|{M}|F|M)\b", 1),
    (rf"\b(?:two|three|four|\d|both)\s+(?:other\s+)?(?:friendly\s+|great\s+|chill\s+|quiet\s+)?({F}|{M})\s+(?:roommates|housemates|students|grad|undergrad)", 1),
    (rf"\blive\s+with\s+(?:my\s+)?(?:\w+\s+){{0,2}}({F}|{M})\b", 1),
    (rf"\broommate\s*\(\s*({F}|{M})", 1),
]

NUM_ROOMMATES = [
    r"\b(?:with|live\s+with|living\s+with|share\s+with|sharing\s+with)\s+(?:my\s+)?(\d|one|two|three|four|five|six)\s+(?:other\s+)?(?:\w+\s+){0,2}(?:roommates?|housemates?|people|girls|guys|students|tenants)",
    r"\b(\d|one|two|three|four|five|six)\s+(?:other\s+)?(?:friendly\s+|great\s+|chill\s+|quiet\s+|wonderful\s+|nice\s+)?(?:roommates|housemates|flatmates)\b",
]

FLAGS = {
    "pref_no_smoking": (r"\bno[\s-]*smok\w*|\bnon[\s-]*smok\w*|\bsmoke[\s-]*free\b", None),
    "pref_quiet": (r"\bquiet\b", None),
    "pref_clean": (r"\b(?:clean|tidy|neat)\b", None),
    "pref_responsible": (r"\b(?:responsible|respectful|mature|considerate|reliable)\b", None),
    "lgbtq_friendly": (r"\blgbt\w*|\bqueer[\s-]*friendly\b", None),
    "pref_no_parties": (r"\bno\s+part(?:y|ies)\b|\bnot\s+a\s+party\b", None),
    "landlord_approval_required": (
        r"\b(?:landlord|management|property\s+manag\w+|building)(?:'s)?\s+(?:approval|application|must\s+approve|needs?\s+to\s+approve|will\s+need\s+to\s+approve)"
        r"|\bapproval\s+(?:from|by|of)\s+(?:the\s+)?(?:landlord|management|building)|\bapplication\s+(?:is\s+)?required\b", None),
    "price_negotiable": (r"\bnegotiable\b|\bobo\b|\bbest\s+offer\b|\bflexible\s+on\s+(?:the\s+)?(?:price|rent)\b", None),
    "dates_flexible": (
        r"\b(?:dates?|move[\s-]*in|move[\s-]*out|timing|start|end)\b[^.]{0,25}\bflexible\b"
        r"|\bflexible\b[^.]{0,20}\b(?:dates?|move[\s-]*in|move[\s-]*out|start|timing)\b"
        r"|\b(?:can|could|possibly|option\s+to)\s+(?:be\s+)?extend", None),
    "lease_takeover": (r"\blease\s+(?:take[\s-]*over|transfer|assignment)\b|\btake\s+over\s+(?:my|the|our)\s+lease\b", None),
}

OCCUPANT = {
    "undergrad": r"\bundergrad\w*", "grad_student": r"\bgrad(?:uate)?\s+students?\b|\bgrad\s+school\b|\bph\.?d\b|\bmasters?\s+students?\b",
    "student": r"\bstudents?\b", "intern_coop": r"\bintern(?:s|ship)?\b|\bco-?op\b",
    "professional": r"\b(?:young\s+)?professionals?\b|\bworking\s+(?:professional|adult)",
    "medical": r"\b(?:med(?:ical)?|nursing|pharmacy)\s+students?\b|\bmedical\s+residents?\b|\b(?:physicians?|nurses?|doctors?)\b|\btravel(?:ing|ling)?\s+nurses?\b",
    "visiting": r"\bvisiting\s+(?:scholar|researcher|professor|student)s?\b",
}

PETS = [("not_allowed", r"\bno\s+pets?\b|\bpets?\s+(?:are\s+)?not\s+allowed\b|\bno\s+(?:cats|dogs)\b"),
        ("allowed", r"\bpets?\s+(?:are\s+)?(?:ok|okay|allowed|welcome|friendly)\b|\bpet[\s-]*friendly\b|\b(?:cats?|dogs?)\s+(?:are\s+)?(?:ok|okay|allowed|welcome)\b")]

UTIL_NO = r"\butilit(?:y|ies)\s+(?:are\s+)?(?:not\s+included|excluded|extra|separate|split)|\bplus\s+utilit|\bexcluding\s+utilit|\butilit(?:y|ies)\s+excluded"
UTIL_YES = r"\b(?:all\s+)?utilit(?:y|ies)\s+(?:are\s+)?(?:included|incl\b|incl\.)|\ball[\s-]*inclusive\b|\bincludes?\s+(?:all\s+)?utilit|\b(?:heat|hot\s+water|electric\w*|wi-?fi|internet)\b[^.]{0,40}\bincluded\b"

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
RANGE_NUM = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\s*(?:-|–|—|to|through|until|thru)\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\b")
DAY = r"(\d{1,2})(?!\d)"          # a day number must not be the start of a year like 2027
RANGE_MON = re.compile(rf"\b{MON}\s*(?:{DAY})?(?:st|nd|rd|th)?,?\s*('?\d{{2,4}})?\s*(?:-|–|—|to|through|until|thru)\s*{MON}\s*(?:{DAY})?(?:st|nd|rd|th)?,?\s*('?\d{{2,4}})?", re.I)
SEASONS = {"spring": (1, 1, 5, 31), "summer": (5, 1, 8, 31), "fall": (9, 1, 12, 31), "winter": (12, 15, 1, 31)}


def _snip(text: str, m: re.Match, pad: int = 40) -> str:
    s, e = max(0, m.start() - pad), min(len(text), m.end() + pad)
    return text[s:e].replace("\n", " ").strip()


def _norm_gender(tok: str) -> str:
    t = tok.lower()
    return "female" if re.fullmatch(F, t) or t == "f" else "male"


def _year(y: str | None, month: int, ref: date) -> int:
    if y:
        y = y.strip("'")
        return int(y) + 2000 if len(y) == 2 else int(y)
    # no year given: next occurrence of that month on/after the reference (posting) month
    return ref.year if month >= ref.month - 1 else ref.year + 1


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        try:
            return date(y, m, 28)
        except ValueError:
            return None


def extract_dates(text: str, ref: date) -> tuple[date | None, date | None, str]:
    """Best-effort (start, end, evidence) for the sublet window, from listing text."""
    m = RANGE_NUM.search(text)
    if m:
        a = _safe_date(_year(m.group(3), int(m.group(1)), ref), int(m.group(1)), int(m.group(2)))
        b = _safe_date(_year(m.group(6), int(m.group(4)), ref), int(m.group(4)), int(m.group(5)))
        if a and b:
            return a, b, _snip(text, m, 10)
    m = RANGE_MON.search(text)
    if m:
        m1, m2 = MONTHS[m.group(1)[:3].lower()], MONTHS[m.group(4)[:3].lower()]
        y2 = _year(m.group(6) or m.group(3), m2, ref)
        y1 = int(m.group(3).strip("'")) if m.group(3) else (y2 if m1 <= m2 else y2 - 1)
        if y1 < 100:
            y1 += 2000
        a = _safe_date(y1, m1, int(m.group(2)) if m.group(2) else 1)
        end_day = int(m.group(5)) if m.group(5) else calendar.monthrange(y2, m2)[1]
        b = _safe_date(y2, m2, end_day)
        if a and b and a < b:
            return a, b, _snip(text, m, 10)
    m = re.search(r"\b(spring|summer|fall|winter)\s+(?:semester\s+|term\s+|sublet\s+)?('?\d{2,4})?", text, re.I)
    if m:
        sm, sd, em, ed = SEASONS[m.group(1).lower()]
        y = _year(m.group(2), sm, ref)
        if y < 100:
            y += 2000
        return _safe_date(y, sm, sd), _safe_date(y + (1 if em < sm else 0), em, ed), _snip(text, m, 10)
    return None, None, ""


def extract(text: str) -> tuple[dict, dict]:
    """Return (fields, evidence) for one listing's title + description."""
    t = text or ""
    out: dict = {}
    ev: dict = {}

    hits = {}
    for g, pats in GENDER_PREF.items():
        for p in pats:
            # Patterns using a bare capital F/M ("1F sublet", "F only") must match case-sensitively,
            # otherwise "m only" / "f only" would fire on ordinary words.
            bare_letter = bool(re.search(r"(?<![a-z])[FM](?![a-z])", p.replace("(?:", "")))
            m = re.search(p, t, 0 if bare_letter else re.I)
            if m:
                hits[g] = _snip(t, m)
                break
    if "any" in hits or ("female" in hits and "male" in hits):
        out["pref_gender"] = "any"
        ev["pref_gender"] = hits.get("any") or hits["female"]
    elif hits:
        g = next(iter(hits))
        out["pref_gender"], ev["pref_gender"] = g, hits[g]

    genders = set()
    for p, grp in ROOMMATE_GENDER:
        for m in re.finditer(p, t, re.I):
            tok = m.group(grp)
            if len(tok) == 1 and not re.search(r"\(\s*[FM]\b|\b[FM]\s*\)", t[m.start():m.end() + 2]):
                continue        # a bare "F"/"M" only counts inside "(F)"-style notation
            genders.add(_norm_gender(tok))
            ev.setdefault("roommate_gender", _snip(t, m))
    if genders:
        out["roommate_gender"] = genders.pop() if len(genders) == 1 else "mixed"

    for p in NUM_ROOMMATES:
        m = re.search(p, t, re.I)
        if m:
            n = m.group(1).lower()
            out["num_roommates"] = int(n) if n.isdigit() else NUM[n]
            ev["num_roommates"] = _snip(t, m)
            break

    for k, (p, _) in FLAGS.items():
        m = re.search(p, t, re.I)
        if m:
            out[k] = True
            ev[k] = _snip(t, m)

    occ = [k for k, p in OCCUPANT.items() if re.search(p, t, re.I)]
    if occ:      # mentions, not necessarily requirements ("my roommate is a Berklee student")
        out["occupant_types_mentioned"] = "|".join(occ)

    for val, p in PETS:
        m = re.search(p, t, re.I)
        if m:
            out["pets_text"] = val
            ev["pets_text"] = _snip(t, m)
            break

    m = re.search(UTIL_NO, t, re.I)
    if m:
        out["utilities_included_text"], ev["utilities_included_text"] = False, _snip(t, m)
    else:
        m = re.search(UTIL_YES, t, re.I)
        if m:
            out["utilities_included_text"], ev["utilities_included_text"] = True, _snip(t, m)

    if re.search(r"\bunfurnished\b|\bnot\s+furnished\b", t, re.I):
        out["furnished_text"] = False
    elif re.search(r"\b(?:fully\s+|partially\s+|semi-?\s*)?furnished\b|\bcomes\s+with\s+(?:a\s+)?(?:bed|furniture|desk)", t, re.I):
        out["furnished_text"] = True

    if re.search(r"\bprivate\s+(?:bath(?:room)?|en[\s-]?suite)\b|\bown\s+bath(?:room)?\b|\ben[\s-]?suite\b", t, re.I):
        out["private_bath_text"] = True
    elif re.search(r"\bshared\s+bath(?:room)?\b|\bshare\s+(?:a|the|one)\s+bath(?:room)?\b", t, re.I):
        out["private_bath_text"] = False
    return out, ev
