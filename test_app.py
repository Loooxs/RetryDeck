import json
import os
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


class ExamTests(unittest.TestCase):
    def setUp(self):
        self.rows = app.load("example.csv")

    def schedule(self, exam, budget=20, **options):
        report = app.schedule(self.rows, exam, "2026-12-23", budget, **options)
        days = {d["day"]: [item["id"] for item in d["cards"]] for d in report["days"]}
        return days, report["unplaced"]

    def test_every_card_once_within_budget(self):
        # P1 is not due yet but is still part of the pass.
        days, unplaced = self.schedule("2026-12-25")
        self.assertEqual(days, {"2026-12-23": ["M1", "B1"], "2026-12-24": ["C1", "P1"]})
        self.assertEqual(unplaced, [])

    def test_exam_day_is_excluded(self):
        self.assertEqual(self.schedule("2026-12-24"),
                         ({"2026-12-23": ["M1", "B1"]}, ["C1", "P1"]))

    def test_card_longer_than_daily_budget(self):
        days, unplaced = self.schedule("2027-01-23", 10)
        self.assertEqual(unplaced, ["M1"])
        self.assertEqual(sorted(sum(days.values(), [])), ["B1", "C1", "P1"])

    def test_daily_budgets_hold(self):
        for budget in range(1, 40):
            for exam in ("2026-12-24", "2026-12-25", "2026-12-28"):
                report = app.schedule(self.rows, exam, "2026-12-23", budget)
                placed = []
                for day in report["days"]:
                    total = sum(item["minutes"] for item in day["cards"])
                    self.assertEqual(day["minutes"], total)
                    self.assertLessEqual(total, budget)
                    self.assertLess(day["day"], exam)
                    placed += [item["id"] for item in day["cards"]]
                self.assertEqual(sorted(placed + report["unplaced"]), ["B1", "C1", "M1", "P1"])

    def test_subject_filter(self):
        self.assertEqual(self.schedule("2026-12-25", subjects=["Physics"]),
                         ({"2026-12-23": ["P1"]}, []))

    def test_exam_must_be_after_today(self):
        for exam in ("2026-12-23", "2026-12-01"):
            with self.subTest(exam=exam), self.assertRaises(ValueError):
                self.schedule(exam)

    def test_cli(self):
        command = [sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
                   "--budget", "20", "--exam", "2026-12-24"]
        text = subprocess.run(command, capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("Did not fit before the exam: C1, P1", text)
        self.assertEqual(json.loads(subprocess.check_output(command + ["--json"])),
                         app.schedule(self.rows, "2026-12-24", "2026-12-23", 20))
