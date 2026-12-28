"""Run from backend/:  python -m unittest"""
import copy
import json
import unittest
from pathlib import Path

from eval.score import FIELDS, parse_meetings, score, similar

SAMPLES = sorted((Path(__file__).parent.parent / "eval" / "samples").glob("*.json"))


def clock(text):
    h, m = map(int, text.split(":"))
    return f"{h % 12 or 12}:{m:02} {'PM' if h >= 12 else 'AM'}"


def perfect(answers):
    """The answer key rewritten in the shape the upload route returns."""
    answers = copy.deepcopy(answers)
    return {
        **{f: answers[f] for f in ("class_name", "class_code", "semester", "location", "grade_weights")},
        "meeting_times": "; ".join(f"{'/'.join(m['days'])} {clock(m['start'])}-{clock(m['end'])}" for m in answers["meetings"]),
        "assignments": answers["assignments"],
        "office_hours": [{"day": o["day"], "start_time": clock(o["start"]), "end_time": clock(o["end"])} for o in answers["office_hours"]],
    }


class ScoreTest(unittest.TestCase):
    def setUp(self):
        self.answers = json.loads(next(p for p in SAMPLES if p.stem == "schedule_table").read_text())

    def test_a_perfect_extraction_gets_full_marks_on_every_sample(self):
        self.assertTrue(SAMPLES)
        for path in SAMPLES:
            answers = json.loads(path.read_text())
            result = score(answers, perfect(answers))
            with self.subTest(path.stem):
                self.assertEqual(result["errors"], [])
                for field in FIELDS:
                    self.assertEqual(result["fields"][field]["right"], result["fields"][field]["expected"], field)

    def test_an_empty_extraction_gets_nothing(self):
        fields = score(self.answers, {})["fields"]
        self.assertEqual(sum(f["right"] for f in fields.values()), 0)

    def test_each_mistake_costs_only_its_own_field(self):
        got = perfect(self.answers)
        got["assignments"][0]["due_date"] = "2026-01-01"
        got["assignments"][1]["category"] = None
        got["grade_weights"][0]["weight"] = 45
        got["assignments"].append({"title": "Read chapter nine", "due_date": None, "category": None})
        fields = score(self.answers, got)["fields"]
        lost = {f: v["expected"] - v["right"] for f, v in fields.items() if v["expected"] != v["right"]}
        self.assertEqual(lost, {"due_dates": 1, "categories": 1, "grade_weights": 1})
        self.assertEqual(fields["assignments"]["extra"], 1)

    def test_malformed_output_is_scored_not_crashed_on(self):
        score(self.answers, {"assignments": None, "grade_weights": ["Homework"], "meeting_times": None,
                             "office_hours": [{"day": None, "start_time": None}]})

    def test_names(self):
        self.assertEqual(similar("HW3", "Homework 3"), 0.95)
        self.assertGreater(similar("Homework 1", "Homework 1: Recursion"), 0.6)
        self.assertEqual(similar("Homework 1", "Homework 2"), 0)

    def test_meeting_times(self):
        self.assertEqual(parse_meetings("Tue/Thu 11:00-12:20pm"), {("Tue", 660, 740), ("Thu", 660, 740)})
        self.assertEqual(parse_meetings("Mon 12:00-1:50pm, Fri 9:00-9:50am"), {("Mon", 720, 830), ("Fri", 540, 590)})


if __name__ == "__main__":
    unittest.main()
