"""Run from backend/:  python -m unittest"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services import syllabus_extraction
from app.services.syllabus_extraction import ExtractionError, Syllabus, extract_syllabus, to_preview


def syllabus(**changes) -> Syllabus:
    return Syllabus.model_validate({
        "class_name": "Test", "class_code": "CSCI 100", "semester": "Fall 2026", "first_day_of_classes": None,
        "meetings": [], "grading_unit": "percent", "grade_weights": [], "assignments": [], "office_hours": [], **changes,
    })


def work(title="HW", **changes) -> dict:
    return {"title": title, "category": None, "due_text": None, "due_date": None, "week_number": None, "week_of": None, "weekday": None, **changes}


def due(semester="Fall 2026", first=None, **changes):
    s = syllabus(semester=semester, first_day_of_classes=first, assignments=[work(**changes)])
    return to_preview(s)["assignments"][0]["due_date"]


class DueDateTest(unittest.TestCase):
    def test_printed_date_wins(self):
        self.assertEqual(due(due_date="2026-09-14", week_of="2026-09-21", weekday="Fri"), "2026-09-14")

    def test_week_of_plus_weekday(self):
        self.assertEqual(due(week_of="2026-09-07", weekday="Fri"), "2026-09-11")
        self.assertEqual(due(week_of="2026-09-09", weekday="Mon"), "2026-09-07")

    def test_week_number_counts_from_the_first_week(self):
        self.assertEqual(due(first="2026-08-24", week_number=5, weekday="Wed"), "2026-09-23")
        self.assertEqual(due(first="2026-08-25", week_number=1, weekday="Mon"), "2026-08-24")

    def test_no_guess_when_something_is_missing(self):
        self.assertIsNone(due(week_number=5, weekday="Wed"))
        self.assertIsNone(due(first="2026-08-24", week_number=5))
        self.assertIsNone(due(due_date="late October"))

    def test_the_week_is_kept_for_when_there_is_no_date(self):
        s = syllabus(assignments=[work("Midterm 1", week_number=5), work("Quiz", week_number=6, weekday="Wed"), work("Final")])
        self.assertEqual([(a["due_date"], a["due_week"]) for a in to_preview(s)["assignments"]],
                         [(None, "Week 5"), (None, "Week 6, Wed"), (None, None)])

    def test_wrong_year_is_corrected_from_the_semester(self):
        self.assertEqual(due(due_date="2024-09-14"), "2026-09-14")
        self.assertEqual(due(semester="Spring 2027", first="2025-01-11", week_number=2, weekday="Fri"), "2027-01-22")
        self.assertEqual(due(semester=None, due_date="2024-09-14"), "2024-09-14")


class PreviewTest(unittest.TestCase):
    def weights(self, unit, *numbers):
        s = syllabus(grading_unit=unit, grade_weights=[{"category": f"C{i}", "weight": n, "times_due": None} for i, n in enumerate(numbers)])
        return [w["weight"] for w in to_preview(s)["grade_weights"]]

    def test_weights_become_percentages(self):
        self.assertEqual(self.weights("percent", 40, 60), [40, 60])
        self.assertEqual(self.weights("percent", 0.4, 0.6), [40, 60])
        self.assertEqual(self.weights("points", 100, 125, 275), [20, 25, 55])
        self.assertEqual(self.weights("percent", 1, 99), [1, 99])
        self.assertEqual(self.weights("percent"), [])

    def merged(self, *weights):
        s = syllabus(grade_weights=[{"category": c, "weight": w, "times_due": None} for c, w in weights],
                     assignments=[work(c, category=c) for c, _ in weights])
        preview = to_preview(s)
        return [(w["category"], w["weight"]) for w in preview["grade_weights"]], [a["category"] for a in preview["assignments"]]

    def test_equal_numbered_items_become_one_category(self):
        self.assertEqual(self.merged(("Case Memo 1", 10), ("Final", 80), ("Case Memo 2", 10)),
                         ([("Case Memos", 20), ("Final", 80)], ["Case Memos", "Final", "Case Memos"]))
        self.assertEqual(self.merged(("Quiz #1", 50), ("Quiz #2", 50))[0], [("Quizzes", 100)])

    def test_unequal_or_single_numbered_items_stay_apart(self):
        weights = [("Midterm 1", 20), ("Midterm 2", 30), ("Project 1", 50)]
        self.assertEqual(self.merged(*weights), (weights, [c for c, _ in weights]))

    def listed(self, assignments, **times_due):
        weights = [{"category": c.replace("_", " "), "weight": 10, "times_due": n} for c, n in times_due.items()]
        preview = to_preview(syllabus(grade_weights=weights, assignments=assignments))
        return [(a["title"], a["due_date"], a["category"]) for a in preview["assignments"]]

    def test_one_time_work_missing_from_the_assignments_is_added(self):
        essay = work("Essay 1", category="Essays", due_date="2026-09-14")
        self.assertEqual(self.listed([essay], Essays=2, Reading_Journal=1, Participation=0, Quizzes=None),
                         [("Essay 1", "2026-09-14", "Essays"), ("Reading Journal", None, "Reading Journal")])

    def test_work_that_is_already_listed_is_not_added_again(self):
        self.assertEqual(len(self.listed([work("Midterm 1", category="Midterm")], Midterm=1)), 1)
        # "Final" fits two categories, so it has none, but it may be either of them
        self.assertEqual(len(self.listed([work("Final")], Final_Exam=1, Final_Project=1)), 1)

    def test_repeated_assignments(self):
        s = syllabus(assignments=[work("HW 1"), work("HW1", due_date="2026-09-11"), work("HW1", due_date="2026-09-11"), work("Essay")])
        self.assertEqual([(a["title"], a["due_date"]) for a in to_preview(s)["assignments"]], [("HW1", "2026-09-11"), ("Essay", None)])

    def category(self, title, category, *names):
        s = syllabus(grade_weights=[{"category": n, "weight": 10, "times_due": None} for n in names], assignments=[work(title, category=category)])
        return to_preview(s)["assignments"][0]["category"]

    def test_category_is_matched_despite_small_differences(self):
        for title, category in [("A", "midterm EXAM"), ("A", "Midterms"), ("A", "Midterm 2"), ("Midterm 2", None)]:
            with self.subTest(title=title, category=category):
                self.assertEqual(self.category(title, category, "Homework", "Midterm exam", "Final exam"), "Midterm exam")
        self.assertEqual(self.category("Quiz 1", None, "Quizzes", "Labs"), "Quizzes")

    def test_unclear_category_becomes_none(self):
        self.assertIsNone(self.category("Final", "Final", "Final exam", "Final project"))
        self.assertIsNone(self.category("Essay", "Papers", "Homework", "Final exam"))
        self.assertIsNone(self.category("Essay", None, "Homework"))

    def test_times_use_the_formats_the_calendar_reads(self):
        def meet(days, start, end):
            return {"kind": "Lecture", "days": days, "start": start, "end": end, "location": "SGM 101"}
        s = syllabus(meetings=[meet(["Thu", "Tue"], "11:00", "12:20"), meet(["Fri"], "9:00", "09:50"), meet(["Mon"], "TBA", "TBA")],
                     office_hours=[{"day": "Wed", "start": "13:00", "end": "14:30", "location": None}])
        preview = to_preview(s)
        self.assertEqual(preview["meeting_times"], "Tue/Thu 11:00am-12:20pm; Fri 9:00-9:50am")
        self.assertEqual(preview["location"], "SGM 101")
        self.assertEqual(preview["office_hours"], [{"day": "Wednesday", "start_time": "1:00 PM", "end_time": "2:30 PM", "location": ""}])


class RetryTest(unittest.TestCase):
    def extract(self, *answers):
        answers = iter(answers)
        models = SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text=next(answers)))
        with patch.object(syllabus_extraction, "genai", SimpleNamespace(Client=lambda api_key: SimpleNamespace(models=models))):
            return extract_syllabus(b"%PDF")

    def test_one_bad_answer_is_retried(self):
        self.assertEqual(self.extract('{"class_name": ', syllabus().model_dump_json())["class_name"], "Test")

    def test_two_bad_answers_fail(self):
        with self.assertRaises(ExtractionError):
            self.extract("", json.dumps({"class_name": "Test"}))


if __name__ == "__main__":
    unittest.main()
