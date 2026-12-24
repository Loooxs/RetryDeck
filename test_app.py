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


class DuplicateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        with open(self.path, "w", encoding="utf-8", newline="") as stream:
            stream.write(
                "id,subject,prompt,reviewed,streak,minutes\n"
                "M1,Math,Find  the slope,2026-12-18,0,5\n"
                "A1,Art,Find the slope,2026-12-18,0,5\n"
                "M2,Math,FIND THE SLOPE,2026-12-23,0,5\n"
                "M3,Math,Find the slope?,2026-12-18,0,5\n"
                "M4,Math,find the slope,2026-12-18,0,5\n"
            )

    def run_app(self, *args, path=None):
        return subprocess.check_output(
            [sys.executable, "retrydeck.py", path or self.path, "--today", "2026-12-23", *args],
            text=True, encoding="utf-8")

    def test_groups_within_subject_once(self):
        report = json.loads(self.run_app("--duplicates", "--json"))
        self.assertEqual(report["duplicates"], [dict(subject="Math", ids=["M1", "M2", "M4"])])
        self.assertIn("Repeated prompts:\n  Math: M1, M2, M4\n", self.run_app("--duplicates"))

    def test_follows_subject(self):
        report = json.loads(self.run_app("--duplicates", "--subject", "Art", "--json"))
        self.assertEqual(report["duplicates"], [])

    def test_no_duplicates(self):
        self.assertIn("Repeated prompts:\n  none\n",
                      self.run_app("--duplicates", path="example.csv"))

    def test_deck_and_default_output_are_unchanged(self):
        with open(self.path, "rb") as stream:
            before = stream.read()
        report = json.loads(self.run_app("--duplicates", "--json"))
        del report["duplicates"]
        self.assertEqual(json.loads(self.run_app("--json")), report)
        with open(self.path, "rb") as stream:
            self.assertEqual(stream.read(), before)
