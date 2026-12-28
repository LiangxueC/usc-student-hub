"""Compare one extraction with its answer key."""
import re
from difflib import SequenceMatcher

DAYS = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}
RANGE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?m?\.?\s*[-–—]\s*(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?m?\.?", re.I)
FIELDS = ["class_name", "class_code", "semester", "location", "meetings", "grade_weights",
          "assignments", "due_dates", "categories", "office_hours"]


SHORT = {"hw": "homework", "ps": "problem set", "pset": "problem set"}


def norm(text) -> str:
    words = re.findall(r"[a-z]+|\d+", str(text or "").lower())
    return " ".join(SHORT.get(w, w) for w in words)


def similar(a, b) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    # "Homework 1" and "Homework 2" look alike but are different items
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return 0.0
    # "HW 3: Trees" is still "HW 3"
    if f" {a} " in f" {b} " or f" {b} " in f" {a} ":
        return 0.95
    return SequenceMatcher(None, a, b).ratio()


def pair_up(expected: list, found: list, name: str) -> list[tuple[dict, dict]]:
    """Match items one to one by name, best matches first. If a title came back twice, prefer the copy with the right date."""
    scores = sorted(((similar(e[name], f.get(name)), e.get("due_date") == f.get("due_date"), -i, -j) for i, e in enumerate(expected) for j, f in enumerate(found)),
                    reverse=True)
    pairs, used_e, used_f = [], set(), set()
    for s, _, i, j in scores:
        if s >= 0.6 and i not in used_e and j not in used_f:
            used_e.add(i)
            used_f.add(j)
            pairs.append((expected[-i], found[-j]))
    return pairs


def minutes(hour, minute, half) -> int:
    hour = int(hour) % 12 if half else int(hour)
    return (hour + (12 if half and half.lower() == "p" else 0)) * 60 + int(minute or 0)


def parse_range(text: str):
    m = RANGE.search(text or "")
    if not m:
        return None
    h1, m1, p1, h2, m2, p2 = m.groups()
    end = minutes(h2, m2, p2)
    start = minutes(h1, m1, p1 or p2)
    if not p1 and p2 and start > end:  # "11:00-12:20pm" starts in the morning
        start -= 720
    return start, end


def parse_meetings(text) -> set:
    """Read every "Mon/Wed 10:00-10:50am" in the string, as (day, start, end)."""
    slots, last = set(), 0
    for m in RANGE.finditer(text or ""):
        days = {DAYS[d[:3]] for d in re.findall(r"[a-z]+", text[last:m.start()].lower()) if d[:3] in DAYS}
        slots |= {(d, *parse_range(m.group())) for d in days}
        last = m.end()
    return slots


def expected_time(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def score(answers: dict, got: dict) -> dict:
    """Return {field: {"right", "expected", "extra"}} plus a list of readable "errors".

    extra counts things the extraction returned that aren't in the syllabus.
    """
    out, errors = {}, []

    def record(field, right, expected, extra=0):
        out[field] = {"right": right, "expected": expected, "extra": extra}

    def items(name):
        value = got.get(name)
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    for field in ("class_name", "class_code", "semester", "location"):
        want, have = answers[field], got.get(field)
        same = norm(want).replace(" ", "") == norm(have).replace(" ", "") if field == "class_code" else similar(want, have) >= 0.8
        record(field, int(same), 1)
        if not same:
            errors.append(f"{field}: expected {want!r}, got {have!r}")

    def slots(field, want, have):
        record(field, len(want & have), len(want), len(have - want))
        clock = lambda s: f"{s[0]} {s[1] // 60}:{s[1] % 60:02}-{s[2] // 60}:{s[2] % 60:02}"
        errors.extend(f"{field}: missing {clock(s)}" for s in sorted(want - have))
        errors.extend(f"{field}: wrong {clock(s)}" for s in sorted(have - want))

    slots("meetings", {(d, expected_time(m["start"]), expected_time(m["end"])) for m in answers["meetings"] for d in m["days"]},
          parse_meetings(got.get("meeting_times")))

    found = items("grade_weights")
    pairs = pair_up(answers["grade_weights"], found, "category")
    right = 0
    for want, have in pairs:
        try:
            ok = abs(float(str(have.get("weight")).rstrip("% ")) - want["weight"]) < 0.51
        except ValueError:
            ok = False
        right += ok
        if not ok:
            errors.append(f"grade_weights: {want['category']} should be {want['weight']}, got {have.get('weight')!r}")
    record("grade_weights", right, len(answers["grade_weights"]), len(found) - len(pairs))
    paired = [id(e) for e, _ in pairs]
    errors.extend(f"grade_weights: missing {e['category']}" for e in answers["grade_weights"] if id(e) not in paired)

    found = items("assignments")
    pairs = pair_up(answers["assignments"], found, "title")
    paired_e, paired_f = [id(e) for e, _ in pairs], [id(f) for _, f in pairs]
    extras = [f for f in found if id(f) not in paired_f
              and not any(similar(o, f.get("title")) >= 0.6 for o in answers["optional_assignments"])]
    total = len(answers["assignments"])
    dates = categories = 0
    for want, have in pairs:
        if have.get("due_date") == want["due_date"]:
            dates += 1
        else:
            errors.append(f"due_dates: {want['title']} should be {want['due_date']}, got {have.get('due_date')!r}")
        if similar(want["category"], have.get("category")) >= 0.6:
            categories += 1
        else:
            errors.append(f"categories: {want['title']} should be {want['category']!r}, got {have.get('category')!r}")
    record("assignments", len(pairs), total, len(extras))
    record("due_dates", dates, total)
    record("categories", categories, total)
    errors.extend(f"assignments: missing {e['title']}" for e in answers["assignments"] if id(e) not in paired_e)
    errors.extend(f"assignments: not in the syllabus: {f.get('title')!r} {f.get('due_date')}" for f in extras)

    have = set()
    for oh in items("office_hours"):
        day = DAYS.get(str(oh.get("day") or "").lower()[:3])
        span = parse_range(f"{oh.get('start_time')} - {oh.get('end_time')}")
        have.add((day or "?", *(span or (0, 0))))
    slots("office_hours", {(DAYS[o["day"][:3].lower()], expected_time(o["start"]), expected_time(o["end"])) for o in answers["office_hours"]}, have)
    return {"fields": out, "errors": errors}


def total(scores: list[dict]) -> dict:
    return {f: {k: sum(s["fields"][f][k] for s in scores) for k in ("right", "expected", "extra")} for f in FIELDS}
