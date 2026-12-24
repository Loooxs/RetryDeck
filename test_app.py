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


class IntervalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        with open(self.path, "w", encoding="utf-8", newline="") as stream:
            stream.write(
                "id,subject,prompt,reviewed,streak,minutes\n"
                "A,Math,Find the slope,2026-12-13,0,1\n"
                "B,Math,Find the area,2026-12-13,1,1\n"
                "C,Math,Find the limit,2026-12-13,9,1\n"
            )

    def run_cli(self, *flags):
        return subprocess.run([sys.executable, "retrydeck.py", self.path, "--today", "2026-12-23", *flags],
                              capture_output=True, text=True)

    def test_last_interval_repeats(self):
        report = app.analyze(app.load(self.path), "2026-12-23", intervals=(2, 5))
        self.assertEqual({i["id"]: i["days_overdue"] for i in report["plan"]}, dict(A=8, B=5, C=5))

    def test_due_on_exact_day(self):
        rows = app.load(self.path)
        for today, due in (("2026-12-14", []), ("2026-12-15", ["A"]),
                           ("2026-12-17", ["A"]), ("2026-12-18", ["A", "B", "C"])):
            with self.subTest(today=today):
                report = app.analyze(rows, today, intervals=(2, 5))
                self.assertEqual([i["id"] for i in report["plan"]], due)

    def test_cli_json(self):
        result = self.run_cli("--intervals", "2,5", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([i["days_overdue"] for i in json.loads(result.stdout)["plan"]], [8, 5, 5])

    def test_cli_default_is_unchanged(self):
        explicit = self.run_cli("--intervals", "1,3,7,14,30", "--json")
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        self.assertEqual(explicit.stdout, self.run_cli("--json").stdout)

    def test_cli_rejects_bad_values(self):
        for value in ("5,2", "2,2", "0,5", "-1,5", "", "2,,5", "2,5,", "2.5,5", "two"):
            with self.subTest(value=value):
                result = self.run_cli(f"--intervals={value}")
                self.assertEqual(result.returncode, 2)
                self.assertIn("intervals", result.stderr.splitlines()[-1])

    def test_empty_sequence(self):
        with self.assertRaises(ValueError):
            app.analyze(app.load(self.path), "2026-12-23", intervals=())
