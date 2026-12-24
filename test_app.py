import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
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


class ProgressTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.deck = Path(directory.name) / "deck.csv"
        self.deck.write_text(Path("example.csv").read_text(encoding="utf-8"), encoding="utf-8")
        self.progress = Path(directory.name) / "progress.json"

    def run_app(self, *flags, day="2026-12-23"):
        return subprocess.run(
            [sys.executable, "retrydeck.py", str(self.deck), "--today", day, "--budget", "20",
             "--progress", str(self.progress), *flags],
            capture_output=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def report(self, *flags, **options):
        result = self.run_app("--json", *flags, **options)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        return [item["id"] for item in report["plan"]], report["done"], report["warnings"]

    def edit_deck(self, old, new):
        text = self.deck.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.deck.write_text(text.replace(old, new), encoding="utf-8")

    def test_resume_skips_completed_cards(self):
        self.assertEqual(self.report(), (["M1", "B1"], [], []))
        self.assertEqual(self.report("--done", "M1"), (["B1"], ["M1"], []))
        self.assertEqual(self.report(), (["B1"], ["M1"], []))
        self.assertEqual(self.report("--done", "B1", "--done", "M1"), ([], ["M1", "B1"], []))

    def test_saved_plan_is_kept_on_a_later_day(self):
        self.report("--done", "M1")
        self.assertEqual(self.report(day="2026-12-24"), (["B1"], ["M1"], []))

    def test_changed_prompt_warns(self):
        self.report("--done", "M1")
        self.edit_deck("Explain why replication needs a primer", "Explain what a primer does")
        self.assertEqual(self.report()[2], ["the prompt for B1 changed"])
        text = self.run_app().stdout
        self.assertIn("Warning: the prompt for B1 changed", text)
        self.assertIn("Explain what a primer does", text)
        self.assertIn("5 minutes left", text)
        self.assertIn("Done: M1", text)

    def test_changed_prompt_on_a_completed_card_warns(self):
        self.report("--done", "M1")
        self.edit_deck("Prove a convergent sequence is bounded", "Prove it")
        self.assertEqual(self.report(), (["B1"], ["M1"], ["the prompt for M1 changed"]))

    def test_removed_card_warns(self):
        self.report()
        self.edit_deck("B1,Biology", "B2,Biology")
        self.assertEqual(self.report(), (["M1"], [], ["B1 is no longer in the deck"]))

    def test_invalid_deck_is_rejected_on_resume(self):
        self.report()
        self.edit_deck("B1,Biology", "M1,Biology")
        self.assertEqual(self.run_app().returncode, 2)

    def test_unknown_id_leaves_progress_alone(self):
        self.report("--done", "M1")
        before = self.progress.read_bytes()
        result = self.run_app("--done", "C1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("C1 is not in the saved plan", result.stderr)
        self.assertEqual(self.progress.read_bytes(), before)

    def test_other_files_are_not_overwritten(self):
        for text in ("my notes", "[]", "{}", '{"day": "x", "plan": [], "deferred": [], "done": ["A"]}'):
            with self.subTest(text=text):
                self.progress.write_text(text, encoding="utf-8")
                result = self.run_app()
                self.assertEqual(result.returncode, 2)
                self.assertIn("not a RetryDeck progress file", result.stderr)
                self.assertEqual(self.progress.read_text(encoding="utf-8"), text)

    def test_done_needs_progress(self):
        result = subprocess.run([sys.executable, "retrydeck.py", "example.csv", "--done", "M1"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--done needs --progress", result.stderr)
