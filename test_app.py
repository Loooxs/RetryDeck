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


class WeekTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        # Due December 20, 29 and 30, then January 4 and 5.
        with open(self.path, "w", encoding="utf-8", newline="") as stream:
            stream.write(
                "id,subject,prompt,reviewed,streak,minutes\n"
                "LATE,Math,Overdue,2026-12-19,0,50\n"
                "TODAY,Math,Due today,2026-12-28,0,50\n"
                "NEXT,Art,Due tomorrow,2026-12-29,0,5\n"
                "SEVEN,Art,Due on day seven,2026-12-28,2,5\n"
                "EIGHT,Art,Due on day eight,2026-12-29,2,5\n"
            )

    def run_app(self, *args):
        return subprocess.check_output(
            [sys.executable, "retrydeck.py", self.path, "--today", "2026-12-29", *args],
            text=True, encoding="utf-8")

    def test_seven_days_across_new_year(self):
        week = json.loads(self.run_app("--week", "--budget", "1", "--json"))["week"]
        self.assertEqual([entry["day"] for entry in week], [
            "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01",
            "2027-01-02", "2027-01-03", "2027-01-04"])
        self.assertEqual([entry["ids"] for entry in week], [
            ["LATE", "TODAY"], ["NEXT"], [], [], [], [], ["SEVEN"]])

    def test_text_shows_empty_days(self):
        output = self.run_app("--week")
        self.assertIn("  2026-12-29  LATE, TODAY\n", output)
        self.assertIn("  2026-12-31  none\n", output)

    def test_week_follows_subject(self):
        week = json.loads(self.run_app("--week", "--subject", "Art", "--json"))["week"]
        self.assertEqual([entry["ids"] for entry in week if entry["ids"]], [["NEXT"], ["SEVEN"]])

    def test_output_is_unchanged_without_week(self):
        with_week = json.loads(self.run_app("--week", "--json"))
        del with_week["week"]
        self.assertEqual(json.loads(self.run_app("--json")), with_week)
