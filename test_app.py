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


class RoundRobinTests(unittest.TestCase):
    def card(self, key, subject, reviewed, minutes=5):
        return dict(id=key, subject=subject, prompt=f"Prompt {key}", reviewed=reviewed,
                    streak="0", minutes=str(minutes))

    def ids(self, rows, budget=60, **options):
        report = app.analyze(rows, "2026-12-23", budget, **options)
        return [item["id"] for item in report["plan"]], report["deferred"]

    def setUp(self):
        self.rows = [
            self.card("M1", "Math", "2026-12-10"),
            self.card("M2", "Math", "2026-12-11"),
            self.card("M3", "Math", "2026-12-12"),
            self.card("B1", "Biology", "2026-12-20"),
            self.card("B2", "Biology", "2026-12-21"),
        ]

    def test_first_two_picks_differ_in_subject(self):
        self.assertEqual(self.ids(self.rows, 10), (["M1", "M2"], ["M3", "B1", "B2"]))
        self.assertEqual(self.ids(self.rows, 10, round_robin=True),
                         (["M1", "B1"], ["M2", "M3", "B2"]))

    def test_order_within_subject_is_kept(self):
        self.assertEqual(self.ids(self.rows, round_robin=True),
                         (["M1", "B1", "M2", "B2", "M3"], []))

    def test_long_card_gives_its_turn_to_the_same_subject(self):
        self.rows[0]["minutes"] = "50"
        self.assertEqual(self.ids(self.rows, 10, round_robin=True),
                         (["M2", "B1"], ["M1", "M3", "B2"]))

    def test_single_subject_matches_default(self):
        self.assertEqual(self.ids(self.rows[:3], 10, round_robin=True),
                         self.ids(self.rows[:3], 10))

    def test_subject_filter_still_applies(self):
        self.assertEqual(self.ids(self.rows, subjects=["Biology"], round_robin=True),
                         (["B1", "B2"], []))

    def test_nothing_due(self):
        rows = [self.card("M1", "Math", "2026-12-23")]
        self.assertEqual(self.ids(rows, round_robin=True), ([], []))

    def test_cli(self):
        raw = subprocess.check_output([
            sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
            "--round-robin", "--json"])
        rows = app.load("example.csv")
        self.assertEqual(json.loads(raw), app.analyze(rows, "2026-12-23", round_robin=True))
