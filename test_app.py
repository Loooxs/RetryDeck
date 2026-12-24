import json
import subprocess
import sys
import tempfile
import unittest
import retrydeck as app


class Tests(unittest.TestCase):
    def setUp(self):
        self.rows = app.load("example.csv")
        self.result = app.analyze(self.rows, "2026-12-23")

    def test_json(self):
        raw = subprocess.check_output([sys.executable, "retrydeck.py", "example.csv", "--json", "--today", "2026-12-23"])
        self.assertEqual(json.loads(raw), self.result)

    def test_wrong_header(self):
        with self.assertRaises(ValueError):
            app.load("README.md")

    def plan(self, budget=20):
        return app.analyze(self.rows, "2026-12-23", budget)

    def test_fit(self):
        self.assertEqual(self.plan()["minutes"], 17)

    def test_order(self):
        self.assertEqual([i["id"] for i in self.plan()["plan"]], ["M1", "B1"])

    def test_defer(self):
        self.assertEqual(self.plan()["deferred"], ["C1"])

    def test_full(self):
        self.assertEqual(self.plan(27)["deferred"], [])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            app.analyze(self.rows * 2, "2026-12-23")


class SubjectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        with open(self.path, "w", encoding="utf-8", newline="") as stream:
            stream.write(
                "id,subject,prompt,reviewed,streak,minutes\n"
                "M1,Math,Find the slope,2026-12-18,0,20\n"
                "C1,Chemistry,Name an element,2026-12-20,0,10\n"
                "B1,Biology,Label a cell,2026-12-21,0,5\n"
            )
        self.rows = app.load(self.path)

    def test_chemistry_gets_full_budget(self):
        report = app.analyze(self.rows, "2026-12-23", 20, subjects=["Chemistry"])
        self.assertEqual([item["id"] for item in report["plan"]], ["C1"])
        self.assertEqual(report["minutes"], 10)
        self.assertEqual(report["deferred"], [])

    def test_repeated_subjects_cli(self):
        raw = subprocess.check_output([
            sys.executable, "retrydeck.py", self.path, "--today", "2026-12-23",
            "--budget", "20", "--subject", "Biology", "--subject", "Chemistry",
            "--subject", "Biology", "--json",
        ])
        report = json.loads(raw)
        self.assertEqual([item["id"] for item in report["plan"]], ["C1", "B1"])
        self.assertEqual(report["minutes"], 15)
        self.assertEqual(report["deferred"], [])

    def test_only_selected_questions_deferred(self):
        report = app.analyze(self.rows, "2026-12-23", 5, subjects=["Chemistry"])
        self.assertEqual(report["deferred"], ["C1"])

    def test_unknown_subject(self):
        report = app.analyze(self.rows, "2026-12-23", subjects=["History"])
        self.assertEqual(report, dict(day="2026-12-23", minutes=0, plan=[], deferred=[]))


class RecordErrorTests(unittest.TestCase):
    HEADER = "id,subject,prompt,reviewed,streak,minutes\n"
    GOOD = "M1,Math,Find the slope,2026-12-18,0,20\n"

    def run_cli(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = directory + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(self.HEADER + text)
            return subprocess.run([sys.executable, "retrydeck.py", path, "--today", "2026-12-23"],
                                  capture_output=True, text=True)

    def assert_error(self, text, expected):
        result = self.run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"error: {expected}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_bad_date_in_second_record(self):
        self.assert_error(self.GOOD + "M2,Math,Find the area,2026-13-01,0,5\n",
                          "record 2, column reviewed: expected a YYYY-MM-DD date")

    def test_bad_streak_after_multiline_prompt(self):
        stderr = self.assert_error(
            'M1,Math,"Hidden first,\nhidden second",2026-12-18,0,20\n'
            "M2,Math,Hidden third,2026-12-18,two,5\n",
            "record 2, column streak: expected a whole number")
        self.assertNotIn("hidden", stderr.lower())

    def test_other_columns(self):
        cases = {
            "M2,Math,Find the area,2026-12-18,0,1.5\n": "column minutes: expected a whole number",
            "M2,Math,Find the area,2026-12-18,0,0\n": "column minutes: must be at least 1",
            "M2,Math,Find the area,2026-12-18,-1,5\n": "column streak: must be zero or more",
            "M2,Math,Find the area,2026-12-24,0,5\n": "column reviewed: date is after 2026-12-23",
            "M1,Math,Find the area,2026-12-18,0,5\n": "column id: duplicate ID 'M1'",
        }
        for row, expected in cases.items():
            with self.subTest(expected=expected):
                self.assert_error(self.GOOD + row, f"record 2, {expected}")

    def test_malformed_records(self):
        self.assert_error(self.GOOD + "M2,Math,Find the area,2026-12-18,0\n",
                          "record 2: missing or extra field near line 3")
        self.assert_error(self.GOOD + 'M2,Math,"Find the area,2026-12-18,0,5\n', "record 2: ")
