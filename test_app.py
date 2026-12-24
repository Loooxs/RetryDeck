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


class HintTests(unittest.TestCase):
    def run_cli(self, commands, *args, hints="id,hint\nQ1,Secret one\n"):
        with tempfile.TemporaryDirectory() as directory:
            path, hint_path = directory + "/questions.csv", directory + "/hints.csv"
            for name, text in ((path, "id,subject,prompt,reviewed,streak,minutes\n"
                                      "Q1,Math,First,2026-12-01,0,5\n"
                                      "Q2,Math,Second,2026-12-01,0,5\n"), (hint_path, hints)):
                with open(name, "w", encoding="utf-8", newline="") as stream:
                    stream.write(text)
            args = [hint_path if arg == "HINTS" else arg for arg in args]
            return subprocess.run([sys.executable, "-X", "utf8", "retrydeck.py", path,
                                   "--today", "2026-12-23", *args], input=commands,
                                  capture_output=True, text=True, encoding="utf-8")

    def review(self, commands):
        result = self.run_cli(commands, "--interactive", "--hints", "HINTS")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_hint_and_missing_hint(self):
        output = self.review("hint\nnext\nhint\nnext\n")
        self.assertEqual(output.count("Secret one"), 1)
        self.assertLess(output.index("First"), output.index("Secret one"))
        self.assertLess(output.index("Second"), output.index("No hint for this question."))
        self.assertIn("End of plan.", output)

    def test_hint_hidden_until_requested(self):
        output = self.review("next\nnext\n")
        self.assertIn("Second", output)
        self.assertNotIn("Secret", output)

    def test_quit_and_eof_stop_early(self):
        for commands in ("quit\n", "", "hint\n"):
            with self.subTest(commands=commands):
                output = self.review(commands)
                self.assertIn("First", output)
                self.assertNotIn("Second", output)

    def test_unknown_command_asks_again(self):
        output = self.review("help\n HINT \nquit\n")
        self.assertIn("Type hint, next or quit.", output)
        self.assertIn("Secret one", output)

    def test_interactive_without_hints_file(self):
        result = self.run_cli("hint\nquit\n", "--interactive")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No hint for this question.", result.stdout)

    def test_bad_hint_files(self):
        for body, message in (("Z9,Nope\n", "unknown ID in hints: Z9"),
                              ("Q1,One\nQ1,Two\n", "duplicate ID in hints: Q1")):
            with self.subTest(message=message):
                result = self.run_cli("", "--interactive", "--hints", "HINTS", hints="id,hint\n" + body)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)

    def test_ordinary_and_json_output_reject_hints(self):
        for args in (["--hints", "HINTS"], ["--hints", "HINTS", "--json"],
                     ["--interactive", "--hints", "HINTS", "--json"]):
            with self.subTest(args=args):
                result = self.run_cli("", *args)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertNotIn("Secret", result.stderr)
