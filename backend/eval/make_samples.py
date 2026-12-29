"""Build the made-up syllabi in samples/, each a PDF plus a JSON answer key.

The PDFs are committed, so you only need this to change or add samples.
From backend/:  python -m eval.make_samples [name ...]   (needs Chrome; set CHROME_PATH if it isn't found)

Each sample targets one thing real syllabi do. The PDF text and the answer key
are built from the same values, so they can't disagree.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import fitz

SAMPLES = Path(__file__).parent / "samples"
CSS = """
body { font: 11pt/1.4 Georgia, serif; } h1 { font-size: 17pt; margin: 0 } h2 { font-size: 13pt; margin: 14pt 0 4pt }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt } td, th { border: 1px solid #777; padding: 3pt 5pt; vertical-align: top; text-align: left }
.cols { column-count: 2; column-gap: 20pt } .plain td, .plain th { border: 0 }
"""
FALL = date(2026, 8, 24)     # a Monday
SPRING = date(2027, 1, 11)   # a Monday
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def day(first_monday: date, week: int, weekday: str) -> date:
    return first_monday + timedelta(weeks=week - 1, days=DAYS.index(weekday))


def md(d: date) -> str:
    return f"{d.month}/{d.day}"


def long_date(d: date) -> str:
    return f"{d:%A, %B} {d.day}"


def table(header, rows, cls="") -> str:
    head = "".join(f"<th>{h}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table class='{cls}'><tr>{head}</tr>{body}</table>"


def item(title, due, category):
    return {"title": title, "due_date": due.isoformat() if due else None, "category": category}


def meeting(days, start, end):
    return {"days": days.split("/"), "start": start, "end": end}


def hours(day_name, start, end):
    return {"day": day_name, "start": start, "end": end}


def key(name, code, semester, location, meetings, weights, assignments, office_hours, optional=()):
    return {
        "class_name": name, "class_code": code, "semester": semester, "location": location,
        "meetings": meetings,
        "grade_weights": [{"category": c, "weight": w} for c, w in weights],
        "assignments": assignments, "office_hours": office_hours,
        "optional_assignments": list(optional),
    }


def schedule_table():
    """A schedule grid with many empty cells and separate "out" and "due" columns."""
    topics = ["Intro, C++ review", "Recursion", "Linked lists", "Stacks and queues", "Runtime analysis", "Trees",
              "Heaps", "Review", "Hashing", "Graphs", "Shortest paths", "Balanced trees", "Tries", "Review", "Wrap-up"]
    out = {1: "HW1", 3: "HW2", 5: "HW3", 8: "HW4", 10: "HW5", 12: "HW6"}
    due = {3: ("HW1", "Fri"), 5: ("HW2", "Fri"), 7: ("HW3", "Wed"), 10: ("HW4", "Fri"), 12: ("HW5", "Tue"), 14: ("HW6", "Mon")}
    exams = {8: ("Midterm 1", "Thu"), 13: ("Midterm 2", "Tue")}
    rows, items = [], []
    for w, topic in enumerate(topics, 1):
        due_cell = exam_cell = ""
        if w in due:
            t, d = due[w]
            due_cell = f"{t} ({d})"
            items.append(item(t, day(FALL, w, d), "Homework"))
        if w in exams:
            t, d = exams[w]
            exam_cell = f"{t} ({d})"
            items.append(item(t, day(FALL, w, d), "Midterms"))
        rows.append([w, md(day(FALL, w, "Mon")), topic, out.get(w, ""), due_cell, exam_cell])
    final = date(2026, 12, 10)
    items.append(item("Final Exam", final, "Final Exam"))
    weights = [("Homework", 40), ("Midterms", 30), ("Final Exam", 25), ("Participation", 5)]
    html = f"""<h1>CSCI 197: Data Structures Workshop</h1><p>Fall 2026 &middot; Tue/Thu 11:00am-12:20pm &middot; SGM 101</p>
    <p>Instructor: Dr. R. Example. Office hours: Wednesdays 1:00-3:00pm, SAL 200.</p>
    <h2>Grading</h2>{table(["Component", "Weight"], [[c, f"{w}%"] for c, w in weights])}
    <h2>Schedule</h2>{table(["Week", "Week of", "Topic", "Out", "Due", "Exam"], rows)}
    <p>The final exam is on {long_date(final)}, 2026.</p>"""
    return html, key("Data Structures Workshop", "CSCI 197", "Fall 2026", "SGM 101",
                     [meeting("Tue/Thu", "11:00", "12:20")], weights, items, [hours("Wednesday", "13:00", "15:00")])


def week_numbers():
    """Due dates given only as week numbers, with the first day of class stated once."""
    plan = [("Problem Set 1", 2, "Fri", "Problem Sets"), ("Problem Set 2", 4, "Fri", "Problem Sets"),
            ("Quiz 1", 5, "Wed", "Quizzes"), ("Problem Set 3", 7, "Fri", "Problem Sets"),
            ("Midterm", 8, "Mon", "Midterm"), ("Problem Set 4", 10, "Fri", "Problem Sets"),
            ("Quiz 2", 11, "Wed", "Quizzes"), ("Problem Set 5", 13, "Mon", "Problem Sets")]
    full = {"Mon": "Monday", "Wed": "Wednesday", "Fri": "Friday"}
    weights = [("Problem Sets", 35), ("Quizzes", 15), ("Midterm", 20), ("Final Exam", 30)]
    final = date(2027, 5, 5)
    html = f"""<h1>MATH 198 &ndash; Linear Methods</h1><p>Spring 2027, MWF 10:00-10:50am, KAP 144</p>
    <p>Classes begin {long_date(SPRING)}, which is the Monday of Week 1. Weeks are counted straight through from there.</p>
    <h2>Assessment</h2><ul>{"".join(f"<li>{c}: {w}%</li>" for c, w in weights)}</ul>
    <h2>Deadlines</h2><ul>{"".join(f"<li>{t}: Week {w}, {full[d]}</li>" for t, w, d, _ in plan)}
    <li>Final Exam: {long_date(final)}, 8:00-10:00am</li></ul>
    <h2>Office hours</h2><p>Mon 2-3:30pm and Thu 11am-12pm in KAP 400.</p>"""
    items = [item(t, day(SPRING, w, d), c) for t, w, d, c in plan] + [item("Final Exam", final, "Final Exam")]
    return html, key("Linear Methods", "MATH 198", "Spring 2027", "KAP 144", [meeting("Mon/Wed/Fri", "10:00", "10:50")],
                     weights, items, [hours("Monday", "14:00", "15:30"), hours("Thursday", "11:00", "12:00")])


def several_sections():
    """A lecture, a discussion and a lab, plus office hours for three people."""
    plan = [("Lab Report 1", date(2026, 9, 11), "Lab Reports"), ("Exam 1", date(2026, 9, 28), "Exams"),
            ("Lab Report 2", date(2026, 10, 2), "Lab Reports"), ("Lab Report 3", date(2026, 10, 23), "Lab Reports"),
            ("Exam 2", date(2026, 11, 2), "Exams"), ("Lab Report 4", date(2026, 11, 13), "Lab Reports"),
            ("Final Exam", date(2026, 12, 14), "Final Exam")]
    weights = [("Exams", 40), ("Lab Reports", 30), ("Discussion", 10), ("Final Exam", 20)]
    html = f"""<h1>BISC 196L Cell Systems</h1><p>Fall 2026</p>
    {table(["Section", "Days", "Time", "Room"], [["Lecture", "MW", "12:00-1:50pm", "ZHS 159"], ["Discussion", "F", "9:00-9:50am", "ZHS 163"], ["Lab", "Th", "2:00-4:50pm", "ZHS 365"]])}
    <h2>Office hours</h2>{table(["Name", "When", "Where"], [["Prof. A. Sample", "Tue 10:00-11:30am", "ACB 330"], ["TA J. Placeholder", "Wed 3:00-4:00pm", "ZHS 200"], ["TA M. Placeholder", "Fri 1:00-2:00pm", "Zoom"]])}
    <h2>Grading</h2>{table(["", "%"], [[c, w] for c, w in weights])}
    <h2>Important dates</h2>{table(["Date", "What"], [[md(d), t if "Report" not in t else t + " due"] for t, d, _ in plan], "plain")}"""
    return html, key("Cell Systems", "BISC 196L", "Fall 2026", "ZHS 159",
                     [meeting("Mon/Wed", "12:00", "13:50"), meeting("Fri", "9:00", "9:50"), meeting("Thu", "14:00", "16:50")],
                     weights, [item(t, d, c) for t, d, c in plan],
                     [hours("Tuesday", "10:00", "11:30"), hours("Wednesday", "15:00", "16:00"), hours("Friday", "13:00", "14:00")])


def prose_only():
    """No tables or lists: weights and deadlines are inside paragraphs."""
    d = [date(2027, 2, 5), date(2027, 3, 5), date(2027, 4, 2), date(2027, 5, 7)]
    html = f"""<h1>Writing the City</h1><p>WRIT 195, Spring 2027. We meet Tuesdays and Thursdays from 3:30 to 4:50 in the afternoon in Taper Hall (THH) 212.</p>
    <p>I hold office hours on Mondays between noon and 1:30 p.m. in JEF 150.</p>
    <p>Three essays carry most of the grade. The first, a Neighborhood Profile, is worth fifteen percent and is due on {long_date(d[0])}. The second essay, an Archive Analysis, counts for twenty percent and should reach me by {long_date(d[1])}. The longest, the Research Essay, is worth thirty percent, and you will submit it on {long_date(d[2])}.</p>
    <p>Rather than an exam, the course ends with a Final Portfolio worth a quarter of your grade, due {long_date(d[3])}. The remaining ten percent is participation, which means speaking in class and bringing drafts to workshop.</p>"""
    weights = [("Neighborhood Profile", 15), ("Archive Analysis", 20), ("Research Essay", 30), ("Final Portfolio", 25), ("Participation", 10)]
    items = [item(weights[i][0], d[i], weights[i][0]) for i in range(4)]
    return html, key("Writing the City", "WRIT 195", "Spring 2027", "THH 212", [meeting("Tue/Thu", "15:30", "16:50")],
                     weights, items, [hours("Monday", "12:00", "13:30")])


def points_based():
    """Grades in points out of 500, and an optional extra-credit item."""
    plan = [("Case Memo 1", date(2026, 9, 17), 50, "Case Memos"), ("Case Memo 2", date(2026, 10, 8), 50, "Case Memos"),
            ("Midterm Exam", date(2026, 10, 20), 125, "Midterm Exam"), ("Team Project", date(2026, 11, 19), 100, "Team Project"),
            ("Final Exam", date(2026, 12, 15), 150, "Final Exam")]
    html = f"""<h1>BUAD 194: Markets and Decisions</h1><p>Fall 2026 | T/Th 5:00-6:20 PM | JKP 110</p><h2>How you are graded</h2>
    {table(["Assessment", "Due", "Points"], [[t, f"{d:%a} {md(d)}", p] for t, d, p, _ in plan] + [["Class contribution", "ongoing", 25], ["<b>Total</b>", "", "<b>500</b>"]])}
    <p>Optional: an Extra Credit Reflection worth up to 10 points may be turned in by {md(date(2026, 12, 3))}.</p>
    <h2>Office hours</h2><p>Tuesdays, 3:30-4:30 PM, HOH 700</p>"""
    weights = [("Case Memos", 20), ("Midterm Exam", 25), ("Team Project", 20), ("Final Exam", 30), ("Class contribution", 5)]
    return html, key("Markets and Decisions", "BUAD 194", "Fall 2026", "JKP 110", [meeting("Tue/Thu", "17:00", "18:20")],
                     weights, [item(t, d, c) for t, d, _, c in plan], [hours("Tuesday", "15:30", "16:30")],
                     ["Extra Credit Reflection"])


def readings():
    """Two columns, with dated readings that are not assignments."""
    books = ["Homer", "Sappho", "Herodotus", "Sophocles", "Thucydides", "Plato", "Aristotle", "Virgil", "Ovid", "Tacitus", "Augustine", "Boethius"]
    due = {4: ("Response Paper 1", "Papers"), 7: ("Midterm Exam", "Midterm"), 9: ("Response Paper 2", "Papers"), 12: ("Term Paper", "Term Paper")}
    lines, items = [], []
    for w, book in enumerate(books, 1):
        d = day(SPRING, w, "Wed")
        lines.append(f"<p><b>{d:%b} {d.day}</b> Read: {book}, selections, pp. {w * 11}-{w * 11 + 24}")
        if w in due:
            t, c = due[w]
            lines.append("<br>" + ("In class: " if "Exam" in t else "DUE: ") + t)
            items.append(item(t, d, c))
        lines.append("</p>")
    weights = [("Papers", 30), ("Midterm", 25), ("Term Paper", 35), ("Attendance", 10)]
    html = f"""<h1>CLAS 193: Ancient Voices</h1><p>Spring 2027. Wednesdays 2:00-4:50pm. VKC 100. Office hours by appointment.</p>
    <div class='cols'><h2>Grades</h2><p>{"<br>".join(f"{c} {w}%" for c, w in weights)}</p><h2>Calendar</h2>{"".join(lines)}</div>"""
    return html, key("Ancient Voices", "CLAS 193", "Spring 2027", "VKC 100", [meeting("Wed", "14:00", "16:50")], weights, items, [])


def long_document():
    """The schedule comes after more than 50,000 characters of policies."""
    policy = ("Students are expected to read each policy in this handbook and to ask the instructor when something is unclear. "
              "Work submitted for this course must be your own, and sources must be credited in the format described in class. ")
    policies = "".join(f"<h2>Policy {i}</h2><p>{policy * 6}</p>" for i in range(1, 41))
    plan = [("Design Brief", date(2026, 9, 18), "Projects"), ("Prototype", date(2026, 10, 16), "Projects"),
            ("Usability Report", date(2026, 11, 13), "Report"), ("Final Presentation", date(2026, 12, 4), "Presentation")]
    weights = [("Projects", 50), ("Report", 25), ("Presentation", 25)]
    html = f"""<h1>ITP 192: Interface Design Studio</h1><p>Fall 2026, Mon/Wed 4:00-5:20pm, OHE 540</p>
    <p>Office hours: Thursday 1:00-2:00pm, RTH 400</p>{policies}<h2>Grading</h2>{table(["Part", "Weight"], [[c, f"{w}%"] for c, w in weights])}
    <h2>Due dates</h2>{table(["Deliverable", "Due"], [[t, long_date(d)] for t, d, _ in plan])}"""
    return html, key("Interface Design Studio", "ITP 192", "Fall 2026", "OHE 540", [meeting("Mon/Wed", "16:00", "17:20")],
                     weights, [item(t, d, c) for t, d, c in plan], [hours("Thursday", "13:00", "14:00")])


def scanned():
    """The same kind of table as a scan: pages are images with no text layer."""
    plan = [("Homework 1", date(2027, 1, 29), "Homework"), ("Homework 2", date(2027, 2, 12), "Homework"),
            ("Midterm", date(2027, 3, 2), "Midterm"), ("Homework 3", date(2027, 3, 26), "Homework"),
            ("Homework 4", date(2027, 4, 16), "Homework"), ("Final Exam", date(2027, 5, 10), "Final")]
    weights = [("Homework", 40), ("Midterm", 25), ("Final", 35)]
    html = f"""<h1>PHYS 191: Waves and Optics</h1><p>Spring 2027 - Tue/Thu 9:30-10:50am - SLH 200</p><p>Office hours: Friday 10:00-11:30am, SSC 300</p>
    {table(["Category", "Weight"], [[c, f"{w}%"] for c, w in weights])}<h2>Due dates</h2>{table(["Item", "Date"], [[t, f"{d:%b} {d.day}"] for t, d, _ in plan])}"""
    return html, key("Waves and Optics", "PHYS 191", "Spring 2027", "SLH 200", [meeting("Tue/Thu", "9:30", "10:50")],
                     weights, [item(t, d, c) for t, d, c in plan], [hours("Friday", "10:00", "11:30")])


def day_grid():
    """A calendar grid: a row per week, a column per class day, deadlines inside the cells."""
    notes = {(3, "Wed"): ("Lab 1", "Labs"), (5, "Mon"): ("Lab 2", "Labs"), (6, "Fri"): ("Prelim 1", "Prelims"),
             (8, "Wed"): ("Lab 3", "Labs"), (11, "Fri"): ("Prelim 2", "Prelims"), (13, "Mon"): ("Lab 4", "Labs")}
    rows, items = [], []
    for w in range(1, 15):
        first, last = day(FALL, w, "Mon"), day(FALL, w, "Fri")
        cells = [f"{w}<br>{first:%b} {first.day}-{last:%b} {last.day}"]
        for d in ("Mon", "Wed", "Fri"):
            cell = f"Ch. {w}.{len(cells)}"
            if (w, d) in notes:
                t, c = notes[w, d]
                cell += f"<br><b>{t}{' due' if c == 'Labs' else ' in class'}</b>"
                items.append(item(t, day(FALL, w, d), c))
            cells.append(cell)
        rows.append(cells)
    weights = [("Labs", 45), ("Prelims", 40), ("iClicker", 15)]
    html = f"""<h1>EE 189L Signals in Practice</h1><p>FALL 2026 / MWF 1:00-1:50 PM / VHE 210</p><p>Student hours: Th 4-5:30p, EEB 105</p>
    <p>Grade = {" + ".join(f"{w}% {c}" for c, w in weights)}. There is no final exam.</p>{table(["Week", "Monday", "Wednesday", "Friday"], rows)}"""
    return html, key("Signals in Practice", "EE 189L", "Fall 2026", "VHE 210", [meeting("Mon/Wed/Fri", "13:00", "13:50")],
                     weights, items, [hours("Thursday", "16:00", "17:30")])


def two_day_grid():
    """A grid with a column for Tuesday and one for Thursday, and only a date range for each week."""
    notes = {(2, "Thu"): ("Homework 1", "Homework"), (4, "Tue"): ("Homework 2", "Homework"), (6, "Tue"): ("Exam 1", "Exams"),
             (8, "Thu"): ("Homework 3", "Homework"), (10, "Tue"): ("Homework 4", "Homework"), (12, "Thu"): ("Exam 2", "Exams")}
    rows, items = [], []
    for w in range(1, 14):
        first, last = day(SPRING, w, "Mon"), day(SPRING, w, "Fri")
        cells = [f"{w}", f"{md(first)} - {md(last)}"]
        for d in ("Tue", "Thu"):
            cell = f"Topic {w}{'a' if d == 'Tue' else 'b'}"
            if (w, d) in notes:
                t, c = notes[w, d]
                cell += f"<br>{t.upper() if c == 'Exams' else t + ' due'}"
                items.append(item(t, day(SPRING, w, d), c))
            cells.append(cell)
        rows.append(cells)
    weights = [("Homework", 50), ("Exams", 50)]
    html = f"""<h1>ECON 186: Games and Incentives</h1><p>Spring 2027, Tue/Thu 12:30-1:50pm, KAP 156. Office hours: Wed 2:00-3:00pm, KAP 300.</p>
    <p>{", ".join(f"{c} {w}%" for c, w in weights)}</p>{table(["Week", "Dates", "Tuesday", "Thursday"], rows)}"""
    return html, key("Games and Incentives", "ECON 186", "Spring 2027", "KAP 156", [meeting("Tue/Thu", "12:30", "13:50")],
                     weights, items, [hours("Wednesday", "14:00", "15:00")])


def month_calendar():
    """Wall-calendar pages: Sunday to Saturday columns, with only a day number in each cell."""
    due = {date(2026, 9, 8): ("Sketchbook 1", "Sketchbooks"), date(2026, 9, 25): ("Sketchbook 2", "Sketchbooks"),
           date(2026, 10, 7): ("Midterm Critique", "Critiques"), date(2026, 10, 26): ("Sketchbook 3", "Sketchbooks"),
           date(2026, 11, 17): ("Sketchbook 4", "Sketchbooks"), date(2026, 12, 2): ("Final Critique", "Critiques")}
    pages = []
    for month in (9, 10, 11, 12):
        first = date(2026, month, 1)
        cells = [""] * ((first.weekday() + 1) % 7)
        d = first
        while d.month == month:
            cells.append(f"{d.day}" + (f"<br><b>{due[d][0]}</b>" if d in due else ""))
            d += timedelta(days=1)
        cells += [""] * (-len(cells) % 7)
        names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        pages.append(f"<h2>{first:%B}</h2>" + table(names, [cells[i:i + 7] for i in range(0, len(cells), 7)]))
    weights = [("Sketchbooks", 60), ("Critiques", 40)]
    html = f"""<h1>ART 185: Drawing the Figure</h1><p>Fall 2026, Mon/Wed 9:00-11:50am, WAH 104</p><p>Office hours: Tuesday 1:00-2:00pm, WAH 110</p>
    <p>{", ".join(f"{c} {w}%" for c, w in weights)}. Bold items on the calendar are due that day.</p>{"".join(pages)}"""
    return html, key("Drawing the Figure", "ART 185", "Fall 2026", "WAH 104", [meeting("Mon/Wed", "9:00", "11:50")],
                     weights, [item(t, d, c) for d, (t, c) in due.items()], [hours("Tuesday", "13:00", "14:00")])


def split_table():
    """An assignment list that runs over a page break, with assigned and due dates and clock times. Held out."""
    names = ["Tidy Data", "Joins", "Plots", "Regression", "Trees", "Clustering", "Text", "Maps"]
    rows, items = [], []
    for i, n in enumerate(names):
        assigned = date(2027, 1, 19) + timedelta(weeks=i)
        due = assigned + timedelta(days=9)
        rows.append([f"Notebook {i + 1}: {n}", f"{assigned:%b}. {assigned.day}", f"{due:%b}. {due.day}, 11:59pm"])
        items.append(item(f"Notebook {i + 1}: {n}", due, "Notebooks"))
    for t, assigned, due in [("Project proposal", date(2027, 3, 23), date(2027, 4, 1)), ("Project report", date(2027, 4, 1), date(2027, 4, 29))]:
        rows.append([t, f"{assigned:%b}. {assigned.day}", f"{due:%b}. {due.day}, 5pm"])
        items.append(item(t, due, "Project"))
    weights = [("Notebooks", 60), ("Project", 40)]
    html = f"""<h1>DSCI 188 Practical Data Analysis</h1><p>Spring 2027<br>Tues &amp; Thurs, 8:00-9:20 a.m., DMC 156<br>Office hours Wed. 10-11 a.m., GCS 302</p>
    <p>Notebooks are worth 60% in total and the project 40%.</p><div style='height:560pt'></div>
    {table(["Assignment", "Assigned", "Due"], rows)}"""
    return html, key("Practical Data Analysis", "DSCI 188", "Spring 2027", "DMC 156", [meeting("Tue/Thu", "8:00", "9:20")],
                     weights, items, [hours("Wednesday", "10:00", "11:00")])


def undecided_dates():
    """Some deadlines aren't set yet, so the right answer for them is no date."""
    weights = [("Reading Journal", 20), ("Oral Presentation", 30), ("Midterm Paper", 20), ("Final Paper", 30)]
    d = [date(2027, 6, 11), date(2027, 6, 29)]
    html = f"""<h1>PHIL 187: Ethics of Technology</h1><p>Summer 2027, online. Mondays, Tuesdays and Thursdays, 1:00 pm to 3:10 pm. No set office hours: email me.</p>
    <h2>Requirements</h2><p>Midterm Paper (20%): {md(d[0])}<br>Final Paper (30%): {md(d[1])}<br>Oral Presentation (30%): you will sign up for a date in the first week<br>
    Reading Journal (20%): kept throughout the course and collected once, on a day to be announced</p><p>Holiday: no class on {md(date(2027, 5, 31))}.</p>"""
    items = [item("Midterm Paper", d[0], "Midterm Paper"), item("Final Paper", d[1], "Final Paper"),
             item("Oral Presentation", None, "Oral Presentation"), item("Reading Journal", None, "Reading Journal")]
    return html, key("Ethics of Technology", "PHIL 187", "Summer 2027", "Online", [meeting("Mon/Tue/Thu", "13:00", "15:10")],
                     weights, items, [])


def tba_table():
    """A grading table with a Due column that is only partly filled in."""
    midterm = date(2026, 10, 14)
    weights = [("Midterm", 20), ("Group Project", 25), ("Field Notebook", 15), ("Pop Quizzes", 10), ("Section Participation", 10), ("Final Exam", 20)]
    due = ["Oct. 14", "TBA", "TBD", "unannounced", "every week", "see the University final exam schedule"]
    html = f"""<h1>ENST 184: Urban Ecology</h1><p>Fall 2026, Mon/Wed 10:00-11:20am, ZHS 252</p><p>Office hours: Thursday 2:00-3:00pm, ZHS 270</p>
    <h2>Grading</h2>{table(["Component", "Weight", "Due"], [[c, f"{w}%", d] for (c, w), d in zip(weights, due)])}
    <p>Pop quizzes are short, are given in lecture without notice, and the lowest two are dropped.</p>"""
    items = [item("Midterm", midterm, "Midterm")] + [item(t, None, t) for t in ("Group Project", "Field Notebook", "Final Exam")]
    return html, key("Urban Ecology", "ENST 184", "Fall 2026", "ZHS 252", [meeting("Mon/Wed", "10:00", "11:20")],
                     weights, items, [hours("Thursday", "14:00", "15:00")], ["Pop Quizzes"])


def rolling_dates():
    """Prose with work that each student schedules on their own, next to weekly and ongoing work. Held out."""
    due = date(2027, 4, 30)
    weights = [("Discussion Lead", 15), ("Community Interview", 25), ("Weekly Posts", 20), ("Reflection Essay", 25), ("Attendance", 15)]
    html = f"""<h1>SOCI 183: Neighborhoods and Change</h1><p>Spring 2027, Fridays 1:00-3:50pm, HSH 303. Office hours are Mondays 4:00-5:00pm in HSH 208.</p>
    <p>Everyone leads the seminar once. The Discussion Lead counts for 15% and we will fix the order together after the add/drop deadline. The Community Interview (25%) can be handed in whenever you have finished it.</p>
    <p>Weekly Posts on the readings are worth 20%. The Reflection Essay (25%) is due {long_date(due)}. Attendance makes up the last 15%.</p>"""
    items = [item("Discussion Lead", None, "Discussion Lead"), item("Community Interview", None, "Community Interview"),
             item("Reflection Essay", due, "Reflection Essay")]
    return html, key("Neighborhoods and Change", "SOCI 183", "Spring 2027", "HSH 303", [meeting("Fri", "13:00", "15:50")],
                     weights, items, [hours("Monday", "16:00", "17:00")], ["Weekly Posts"])


BUILDERS = [schedule_table, week_numbers, several_sections, prose_only, points_based, readings, long_document, scanned,
            day_grid, two_day_grid, month_calendar, split_table, undecided_dates, tba_table, rolling_dates]


def print_pdf(html: str, out: Path) -> None:
    chrome = os.getenv("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium") \
        or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(f"<!doctype html><meta charset=utf-8><style>{CSS}</style>{html}", encoding="utf-8")
        subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={tmp}/profile", f"--print-to-pdf={out}", page.as_uri()],
                       check=True, capture_output=True, timeout=60)


def to_scan(path: Path) -> None:
    with fitz.open(path) as src, fitz.open() as dst:
        for page in src:
            image = page.get_pixmap(dpi=130, colorspace=fitz.csGRAY).tobytes("jpeg")
            dst.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, stream=image)
        data = dst.tobytes()
    path.write_bytes(data)


def build(builder) -> None:
    html, answers = builder()
    out = SAMPLES / f"{builder.__name__}.pdf"
    print_pdf(html, out)
    if builder is scanned:
        to_scan(out)
    out.with_suffix(".json").write_text(json.dumps(answers, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    SAMPLES.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        chosen = [b for b in BUILDERS if not sys.argv[1:] or b.__name__ in sys.argv[1:]]
        list(pool.map(build, chosen))
    print(f"Wrote {len(chosen)} samples to {SAMPLES}")
