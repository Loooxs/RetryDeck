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


class BreakTests(unittest.TestCase):
    def rows(self, *costs):
        return [dict(id=f"Q{i}", subject="Math", prompt="Solve it", reviewed="2026-12-01",
                     streak="0", minutes=str(cost)) for i, cost in enumerate(costs, 1)]

    def plan(self, costs, budget, **kwargs):
        report = app.analyze(self.rows(*costs), "2026-12-23", budget, **kwargs)
        items = [(item["id"], item.get("break_before", 0)) for item in report["plan"]]
        return items, report["minutes"], report["deferred"]

    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = directory + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write("id,subject,prompt,reviewed,streak,minutes\n"
                             "Q1,Math,Solve it,2026-12-01,0,10\n"
                             "Q2,Math,Solve it,2026-12-01,0,10\n")
            return subprocess.run([sys.executable, "-X", "utf8", "retrydeck.py", path,
                                   "--today", "2026-12-23", *args],
                                  capture_output=True, text=True, encoding="utf-8")

    def test_24_and_25_minutes(self):
        self.assertEqual(self.plan((10, 10), 25, break_after=10, break_minutes=5),
                         ([("Q1", 0), ("Q2", 5)], 25, []))
        self.assertEqual(self.plan((10, 10), 24, break_after=10, break_minutes=5),
                         ([("Q1", 0)], 10, ["Q2"]))

    def test_no_break_below_threshold(self):
        self.assertEqual(self.plan((10, 10), 25, break_after=11),
                         ([("Q1", 0), ("Q2", 0)], 20, []))

    def test_work_resets_after_break(self):
        self.assertEqual(self.plan((5, 5, 5, 5, 5), 60, break_after=10, break_minutes=2),
                         ([("Q1", 0), ("Q2", 0), ("Q3", 2), ("Q4", 0), ("Q5", 2)], 29, []))

    def test_shorter_question_fits_after_break(self):
        self.assertEqual(self.plan((10, 10, 4), 20, break_after=10, break_minutes=5),
                         ([("Q1", 0), ("Q3", 5)], 19, ["Q2"]))

    def test_cli_text(self):
        result = self.run_cli("--break-after", "10")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "2026-12-23 \u2022 25 minutes planned",
            "[ ] Q1 (10 min) Math \u2014 Solve it",
            "    Break (5 min)",
            "[ ] Q2 (10 min) Math \u2014 Solve it",
        ])

    def test_cli_json_without_breaks_is_unchanged(self):
        report = json.loads(self.run_cli("--json").stdout)
        self.assertEqual(report["minutes"], 20)
        self.assertTrue(all("break_before" not in item for item in report["plan"]))

    def test_cli_rejects_bad_values(self):
        for args in (["--break-after", "0"], ["--break-after", "10", "--break-minutes", "0"],
                     ["--break-minutes", "5"]):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("break", result.stderr.splitlines()[-1])
