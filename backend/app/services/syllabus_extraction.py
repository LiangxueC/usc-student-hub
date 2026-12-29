"""Turn a syllabus PDF into the JSON the upload preview shows.

Gemini reads the PDF itself, so tables keep their layout and scans work. It only
reports what the syllabus says. Anything that is arithmetic, such as turning
"Week 5, Wed" into a date or points into percentages, happens here in Python.
"""
import re
from datetime import date, timedelta
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app.config import GEMINI_API_KEY, SYLLABUS_MODEL

Weekday = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# Months a deadline can fall in, by term. USC terms never cross into a new year.
TERM_MONTHS = {"spring": range(1, 6), "summer": range(5, 9), "fall": range(8, 13)}


class Meeting(BaseModel):
    kind: str = Field(description="Lecture, Discussion, Lab, Quiz section, ...")
    days: list[Weekday]
    start: str = Field(description="24-hour HH:MM")
    end: str = Field(description="24-hour HH:MM")
    location: str | None


class GradeWeight(BaseModel):
    category: str = Field(description="The name as printed")
    weight: float = Field(description="The number printed in the syllabus: 25 for 25%, or 125 for 125 points")
    times_due: int | None = Field(description="How many times students hand in, present or sit something for this category: 1 for a single paper, project, journal, presentation or exam, even if its date isn't set. 0 for ongoing ones such as participation or attendance. null if it isn't clear")


class Assignment(BaseModel):
    title: str
    category: str | None = Field(description="Exactly one of the grade_weights categories")
    # Quoting the source first makes the model find the right row and column before it fills in the rest
    due_text: str | None = Field(description="Words that say when it is due. In a table, include the row label and the column heading")
    due_date: str | None = Field(description="YYYY-MM-DD, only if the syllabus prints the calendar date it is due")
    week_number: int | None = Field(description="Week it is due in, if the syllabus gives a week number")
    week_of: str | None = Field(description="YYYY-MM-DD, first date printed for the week it is due in")
    weekday: Weekday | None = Field(description="Day of that week it is due, from the text or the column heading")


class OfficeHours(BaseModel):
    day: Weekday
    start: str = Field(description="24-hour HH:MM")
    end: str = Field(description="24-hour HH:MM")
    location: str | None


class Syllabus(BaseModel):
    class_name: str | None = Field(description="Course title without the course code")
    class_code: str | None = Field(description='Like "CSCI 104" or "BISC 220L"')
    semester: str | None = Field(description='Like "Fall 2025"')
    first_day_of_classes: str | None = Field(description="YYYY-MM-DD, any date printed for Week 1 or the first class")
    meetings: list[Meeting]
    grading_unit: Literal["percent", "points"]
    grade_weights: list[GradeWeight]
    assignments: list[Assignment]
    office_hours: list[OfficeHours]


PROMPT = """Extract the course details from this syllabus. Report only what it says, and use null when it doesn't say.

meetings: one entry for each scheduled section (lecture, discussion, lab), lecture first. "TTh" and "T/Th" mean Tue and Thu, and "MW" means Mon and Wed.

grade_weights: every graded component, including participation, with the number as printed. Look in paragraphs as well as tables. If it gives an amount for each of several items, such as "4 quizzes, 5% each", use the amount for all of them together. Leave out totals and extra credit.

assignments: everything a student hands in or sits: homework, papers, projects, quizzes, exams. List each one exactly once, with the date it is due, not the date it is handed out or assigned. Check the whole document, because the schedule is often near the end. Leave out readings, lecture topics, holidays, and ongoing components such as participation or attendance.

Dates:
- If the date something is due is printed, or it is listed under or beside a dated class meeting, put that date in due_date.
- If it is only placed in a week, such as "Week 6, Tuesday" or a table row that starts with the week's date, leave due_date null and fill in week_number, week_of and weekday with what is given. Do not calculate the date yourself.
- In a calendar grid with a column for each weekday, weekday is the heading of the column the item is in. A range such as "Oct 6-10" is the whole week: put its first date in week_of, and never use either end as due_date.
- If the year isn't printed, use the year of the semester.
"""


class ExtractionError(Exception):
    """Gemini answered, but not with usable syllabus data."""


def extract_syllabus(document: bytes | str) -> dict:
    """document is the PDF's bytes, or its text when the PDF is too big to send."""
    content = types.Part.from_bytes(data=document, mime_type="application/pdf") if isinstance(document, bytes) else document
    client = genai.Client(api_key=GEMINI_API_KEY)
    config = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        response_schema=Syllabus,
    )
    for _ in range(2):  # an unusable answer is rare, and usually fine the second time
        response = client.models.generate_content(model=SYLLABUS_MODEL, contents=[content, PROMPT], config=config)
        try:
            return to_preview(Syllabus.model_validate_json(response.text or ""))
        except ValidationError:
            continue
    raise ExtractionError("Gemini returned data that doesn't match the syllabus format")


def to_preview(s: Syllabus) -> dict:
    weights = _percentages(s.grade_weights, s.grading_unit)
    weights, names = _merge_numbered(weights)
    assignments = _without_repeats([
        {
            "title": a.title.strip(),
            "due_date": _due_date(a, s),
            "due_week": _due_week(a),
            "category": _category(a, names),
        }
        for a in s.assignments if a.title.strip()
    ])
    meetings = [m for m in s.meetings if m.days and _clock(m.start) and _clock(m.end)]
    return {
        "class_name": s.class_name,
        "class_code": s.class_code,
        "location": next((m.location for m in meetings or s.meetings if m.location), None),
        "meeting_times": "; ".join(_meeting_text(m) for m in meetings) or None,
        "semester": s.semester,
        "grade_weights": weights,
        "assignments": assignments + _unlisted(s.grade_weights, names, assignments),
        "office_hours": [
            {
                "day": DAY_NAMES[WEEKDAYS.index(o.day)],
                "start_time": _clock(o.start),
                "end_time": _clock(o.end),
                "location": o.location or "",
            }
            for o in s.office_hours if _clock(o.start) and _clock(o.end)
        ],
    }


def _percentages(weights: list[GradeWeight], unit: str) -> list[dict]:
    weights = [w for w in weights if w.category.strip()]
    total = sum(w.weight for w in weights)
    scale = 1.0
    if unit == "points" and total > 0:
        scale = 100 / total
    elif 0.9 < total < 1.2 and all(w.weight <= 1 for w in weights):  # 0.25 for 25%
        scale = 100
    return [{"category": w.category.strip(), "weight": round(w.weight * scale, 2)} for w in weights]


def _merge_numbered(weights: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Turn "Quiz 1" and "Quiz 2" into one "Quizzes" category when they count equally.

    With unequal weights they stay apart, because one average would give wrong grades.
    Also returns {printed name in lowercase: category it ended up in}.
    """
    groups: dict[str, list[dict]] = {}
    for w in weights:
        numbered = re.fullmatch(r"(.*[^\W\d_])\W*\d+", w["category"])
        groups.setdefault(numbered.group(1).lower() if numbered else "", []).append(w)

    merged = {}  # id of each merged entry -> the category replacing it
    for stem, group in groups.items():
        if stem and len(group) > 1 and len({w["weight"] for w in group}) == 1:
            name = _plural(re.sub(r"\W*\d+$", "", group[0]["category"]))
            total = {"category": name, "weight": round(sum(w["weight"] for w in group), 2)}
            merged |= {id(w): total for w in group}

    result, names = [], {}
    for w in weights:
        entry = merged.get(id(w), w)
        if not any(entry is e for e in result):
            result.append(entry)
        names[w["category"].lower()] = names[entry["category"].lower()] = entry["category"]
    return result, names


def _plural(name: str) -> str:
    if name.lower().endswith("quiz"):
        return name + "zes"
    if re.search(r"[^aeiou]y$", name, re.IGNORECASE):
        return name[:-1] + "ies"
    return name if name.lower().endswith("s") else name + "s"


def _category(a: Assignment, names: dict[str, str]) -> str | None:
    """The grade category an assignment belongs to, allowing for "Midterms" or "Midterm 1" when it is "Midterm exam"."""
    exact = names.get((a.category or "").strip().lower())
    if exact:
        return exact
    for text in (a.category, a.title):
        words = _words(text)
        close = {c for name, c in names.items() if words and _words(name) and (words <= _words(name) or words >= _words(name))}
        if len(close) == 1:  # "Final" could be the final exam or the final project, so don't pick one
            return close.pop()
    return None


def _unlisted(weights: list[GradeWeight], names: dict[str, str], assignments: list[dict]) -> list[dict]:
    """One-time graded work, such as a term paper, that Gemini left out of the assignments.

    That mostly happens when its date isn't set yet. It is worth part of the grade, so list it without a date.
    """
    used = {a["category"] for a in assignments}
    unsorted = [_words(a["title"]) for a in assignments if a["category"] is None]
    missing = []
    for w in weights:
        title = w.category.strip()
        category, words = names.get(title.lower()), _words(title)
        listed = category in used or any(t and (t <= words or t >= words) for t in unsorted)
        if category and w.times_due == 1 and not listed:
            missing.append({"title": title, "due_date": None, "due_week": None, "category": category})
    return missing


def _words(text: str | None) -> set[str]:
    """Lowercase words without numbers or plural endings."""
    return {re.sub(r"(?<=[^s])s$", "", re.sub(r"zzes$", "z", w)) for w in re.findall(r"[^\W\d_]+", (text or "").lower())}


def _due_date(a: Assignment, s: Syllabus) -> str | None:
    due = _parse_date(a.due_date)
    if due is None and a.weekday:
        in_week = _parse_date(a.week_of)
        first = _parse_date(s.first_day_of_classes)
        if in_week is None and a.week_number and first:
            in_week = _in_term(first, s.semester) + timedelta(weeks=a.week_number - 1)
        if in_week:
            in_week = _in_term(in_week, s.semester)
            due = in_week + timedelta(days=WEEKDAYS.index(a.weekday) - in_week.weekday())
    return _in_term(due, s.semester).isoformat() if due else None


def _due_week(a: Assignment) -> str | None:
    """"Week 5, Wed", to show when the syllabus gives no date."""
    if not a.week_number:
        return None
    return f"Week {a.week_number}" + (f", {a.weekday}" if a.weekday else "")


def _in_term(d: date, semester: str | None) -> date:
    """Correct a wrong year: "9/14" in a Fall 2026 syllabus is in 2026."""
    m = re.search(r"(spring|summer|fall)\D*(\d{4})", semester or "", re.IGNORECASE)
    if not m or d.month not in TERM_MONTHS[m.group(1).lower()]:
        return d
    try:
        return d.replace(year=int(m.group(2)))
    except ValueError:  # Feb 29
        return d


def _parse_date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _clock(text: str) -> str | None:
    """"14:05" -> "2:05 PM"."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", (text or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    hour = int(m.group(1))
    return f"{hour % 12 or 12}:{m.group(2)} {'PM' if hour >= 12 else 'AM'}"


def _meeting_text(m: Meeting) -> str:
    """The "Mon/Wed 10:00-10:50am" format the calendar reads."""
    days = "/".join(d for d in WEEKDAYS if d in m.days)
    (start, start_half), (end, end_half) = _clock(m.start).split(), _clock(m.end).split()
    return f"{days} {start}{'' if start_half == end_half else start_half.lower()}-{end}{end_half.lower()}"


def _without_repeats(assignments: list[dict]) -> list[dict]:
    """Drop an undated copy of something that is also listed with a date, and exact repeats."""
    key = lambda a: re.sub(r"[^a-z0-9]", "", a["title"].lower()) or a["title"]
    dated = {key(a) for a in assignments if a["due_date"]}
    kept, seen = [], set()
    for a in assignments:
        if a["due_date"] is None and key(a) in dated or (key(a), a["due_date"]) in seen:
            continue
        seen.add((key(a), a["due_date"]))
        kept.append(a)
    return kept
