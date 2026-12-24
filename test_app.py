import itertools
import json
import random
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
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


class CountTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        with open(self.path, "w", encoding="utf-8", newline="") as stream:
            stream.write(
                "id,subject,prompt,reviewed,streak,minutes\n"
                "M1,Math,Find the slope,2026-12-17,1,12\n"
                "C1,Chemistry,Name an element,2026-12-21,0,10\n"
                "B1,Biology,Label a cell,2026-12-16,2,5\n"
                "P1,Physics,Find acceleration,2026-12-21,1,8\n"
            )
        self.rows = app.load(self.path)
        self.command = [
            sys.executable, "retrydeck.py", self.path, "--today", "2026-12-23"
        ]

    def test_count_one(self):
        report = app.analyze(self.rows, "2026-12-23", 20, count=1)
        self.assertEqual([item["id"] for item in report["plan"]], ["M1"])
        self.assertEqual(report["minutes"], 12)
        self.assertEqual(report["deferred"], ["C1", "B1"])

    def test_oversized_question_does_not_use_count_cli(self):
        raw = subprocess.check_output(
            self.command + ["--budget", "10", "--count", "1", "--json"]
        )
        report = json.loads(raw)
        self.assertEqual([item["id"] for item in report["plan"]], ["C1"])
        self.assertEqual(report["minutes"], 10)
        self.assertEqual(report["deferred"], ["M1", "B1"])

    def test_large_count_preserves_plan(self):
        self.assertEqual(
            app.analyze(self.rows, "2026-12-23", 20, count=10),
            app.analyze(self.rows, "2026-12-23", 20),
        )

    def test_count_with_subject_filter(self):
        report = app.analyze(
            self.rows, "2026-12-23", 20,
            subjects=["Chemistry", "Biology"], count=1,
        )
        self.assertEqual([item["id"] for item in report["plan"]], ["C1"])
        self.assertEqual(report["deferred"], ["B1"])

    def test_invalid_count(self):
        for count in (0, -1):
            with self.subTest(count=count):
                with self.assertRaisesRegex(ValueError, "count must be positive"):
                    app.analyze(self.rows, "2026-12-23", count=count)
                result = subprocess.run(
                    self.command + ["--count", str(count)], capture_output=True, text=True
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("count must be positive", result.stderr)


class MaximizeTests(unittest.TestCase):
    def rows(self, *cards):
        # Each card is (minutes, days since a streak 0 card became due).
        return [
            dict(id=f"Q{i}", subject="Math", prompt="Solve it", streak="0", minutes=str(cost),
                 reviewed=str(date(2026, 12, 22) - timedelta(days=overdue)))
            for i, (cost, overdue) in enumerate(cards)
        ]

    def plan(self, rows, budget, **options):
        report = app.analyze(rows, "2026-12-23", budget, maximize=True, **options)
        self.assertEqual(report["minutes"], sum(i["minutes"] for i in report["plan"]))
        self.assertEqual(len(report["plan"]) + len(report["deferred"]), len(rows))
        return [item["id"] for item in report["plan"]]

    def test_two_short_cards_beat_one_long_card(self):
        rows = self.rows((8, 20), (5, 1), (5, 0))
        default = app.analyze(rows, "2026-12-23", 10)
        self.assertEqual([item["id"] for item in default["plan"]], ["Q0"])
        self.assertEqual(self.plan(rows, 10), ["Q1", "Q2"])

    def test_overdue_days_break_ties(self):
        self.assertEqual(self.plan(self.rows((3, 0), (5, 2), (5, 9)), 10), ["Q2", "Q1"])

    def test_matches_every_combination(self):
        rng = random.Random(19)
        for _ in range(150):
            cards = [(rng.randint(1, 12), rng.randint(0, 9)) for _ in range(rng.randint(1, 7))]
            budget, count = rng.randint(1, 30), rng.choice([None, 1, 2, 3])
            best = max(
                (len(group), sum(days for _, days in group))
                for size in range(len(cards) + 1)
                for group in itertools.combinations(cards, size)
                if sum(cost for cost, _ in group) <= budget and (count is None or size <= count)
            )
            report = app.analyze(self.rows(*cards), "2026-12-23", budget,
                                 count=count, maximize=True)
            found = (len(report["plan"]), sum(i["days_overdue"] for i in report["plan"]))
            self.assertEqual(found, best)
            self.assertLessEqual(report["minutes"], budget)

    def test_nothing_fits_or_nothing_due(self):
        self.assertEqual(self.plan(self.rows((8, 1), (9, 2)), 5), [])
        rows = [dict(self.rows((5, 0))[0], reviewed="2026-12-23")]
        report = app.analyze(rows, "2026-12-23", maximize=True)
        self.assertEqual((report["plan"], report["deferred"]), ([], []))

    def test_cli(self):
        raw = subprocess.check_output([
            sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
            "--budget", "15", "--maximize", "--json"])
        self.assertEqual([item["id"] for item in json.loads(raw)["plan"]], ["C1", "B1"])
