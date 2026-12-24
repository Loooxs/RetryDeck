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


class ResultTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/questions.csv"
        self.results = directory.name + "/results.csv"
        self.output = directory.name + "/updated.csv"
        self.write(self.path,
                   "id,subject,prompt,reviewed,streak,minutes\n"
                   'M1,Math,"Find x, then y",2026-12-18,1,20\n'
                   "C1,Chemistry,Name an element \u2014 any,2026-12-20,3,10\n"
                   "B1,Biology,Label a cell,2026-12-21,2,5\n")
        self.original = self.read(self.path)

    def write(self, path, text):
        with open(path, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)

    def read(self, path):
        with open(path, "rb") as stream:
            return stream.read()

    def run_cli(self, results, *extra):
        self.write(self.results, results)
        return subprocess.run([sys.executable, "retrydeck.py", self.path, "--today", "2026-12-23",
                               "--results", self.results, "--output", self.output, *extra],
                              capture_output=True, text=True, encoding="utf-8")

    def test_cli_saves_new_file(self):
        result = self.run_cli("id,result\nC1,missed\nM1,correct\n", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        before, after = app.load(self.path), app.load(self.output)
        self.assertEqual(after, [
            dict(before[0], reviewed="2026-12-23", streak="2"),
            dict(before[1], reviewed="2026-12-23", streak="0"),
            before[2],
        ])
        self.assertEqual(self.read(self.path), self.original)
        self.assertEqual(json.loads(result.stdout), app.analyze(after, "2026-12-23"))

    def test_record_leaves_input_rows_alone(self):
        rows = app.load(self.path)
        app.record(rows, [dict(id="M1", result="missed")], "2026-12-23")
        self.assertEqual(rows, app.load(self.path))

    def test_bad_results_write_nothing(self):
        cases = {
            "M1,correct\nZ9,missed\n": "unknown ID in results: Z9",
            "M1,correct\nM1,correct\n": "duplicate ID in results: M1",
            "M1,correct\nC1,maybe\n": "result for C1 must be correct or missed",
        }
        for body, message in cases.items():
            with self.subTest(message=message):
                result = self.run_cli("id,result\n" + body)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertFalse(os.path.exists(self.output))

    def test_existing_destination_is_kept(self):
        self.write(self.output, "keep me")
        self.assertEqual(self.run_cli("id,result\nM1,correct\n").returncode, 2)
        self.assertEqual(self.read(self.output), b"keep me")

    def test_original_as_destination(self):
        self.output = self.path
        self.assertEqual(self.run_cli("id,result\nM1,correct\n").returncode, 2)
        self.assertEqual(self.read(self.path), self.original)

    def test_future_review_date_is_not_hidden(self):
        rows = app.load(self.path)
        with self.assertRaises(ValueError):
            app.record(rows, [dict(id="B1", result="correct")], "2026-12-20")

    def test_failed_check_removes_output(self):
        rows = [dict(row, prompt=" padded ") for row in app.load(self.path)]
        with self.assertRaises(ValueError):
            app.save(self.output, rows)
        self.assertFalse(os.path.exists(self.output))

    def test_options_must_be_paired(self):
        for option in ("--results", "--output"):
            with self.subTest(option=option):
                result = subprocess.run([sys.executable, "retrydeck.py", self.path, option, self.output],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("use --results and --output together", result.stderr)
                self.assertFalse(os.path.exists(self.output))
