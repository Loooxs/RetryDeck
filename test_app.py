import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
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


class MarkdownTests(unittest.TestCase):
    def test_example_cli(self):
        output = subprocess.check_output([
            sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
            "--budget", "20", "--markdown",
        ], text=True)
        self.assertEqual(output.count("- [ ] "), 2)
        for key in ("M1", "B1"):
            self.assertEqual(output.count(key), 1)
        for key in ("C1", "P1"):
            self.assertNotIn(key, output)

    def test_grouping_and_escaping(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(
                    "id,subject,prompt,reviewed,streak,minutes\n"
                    'A_1,Z*,"[link](url)\n- [ ] <tag>",2026-12-18,0,2\n'
                    "B,Art,Sketch,2026-12-19,0,3\n"
                    "C,Z*,Review,2026-12-20,0,4\n"
                )
            report = app.analyze(app.load(path), "2026-12-23")
        lines = app.render_markdown(report).splitlines()
        self.assertEqual([line for line in lines if line.startswith("## ")],
                         [r"## Z\*", "## Art"])
        self.assertEqual([line for line in lines if line.startswith("- ")], [
            r"- [ ] A\_1 (2 min) — \[link\]\(url\) - \[ \] \<tag\>",
            "- [ ] C (4 min) — Review",
            "- [ ] B (3 min) — Sketch",
        ])

    def test_empty_plan(self):
        report = app.analyze(app.load("example.csv"), "2026-12-23", budget=1)
        output = app.render_markdown(report)
        self.assertIn("No questions scheduled.", output)
        self.assertNotIn("- [ ]", output)
        self.assertNotIn("## ", output)
        for key in report["deferred"]:
            self.assertNotIn(key, output)

    def test_conflicting_modes_cli(self):
        result = subprocess.run([
            sys.executable, "retrydeck.py", "example.csv", "--markdown", "--json",
        ], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed with argument", result.stderr)
        self.assertEqual(result.stdout, "")


class ExplainTests(unittest.TestCase):
    def setUp(self):
        self.command = [
            sys.executable, "retrydeck.py", "example.csv",
            "--today", "2026-12-23", "--budget", "20",
        ]

    def test_explain_example_cli(self):
        output = subprocess.check_output(self.command + ["--explain"], text=True)
        self.assertIn("Most overdue first. Ties go to the lower streak, then ascending ID.", output)
        self.assertIn("M1 (12 min) Analysis — Prove a convergent sequence is bounded\n"
                      "    3 days overdue, streak 1", output)
        self.assertTrue(output.endswith("Due but deferred: C1\n"))

    def test_due_today_with_zero_streak(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(
                    "id,subject,prompt,reviewed,streak,minutes\n"
                    "A,Math,Add,2026-12-22,0,2\n"
                    "B,Math,Subtract,2026-12-21,0,3\n"
                )
            report = app.analyze(app.load(path), "2026-12-23")
        self.assertEqual(app.render(report),
                         "2026-12-23 • 5 minutes planned\n"
                         "[ ] B (3 min) Math — Subtract\n"
                         "[ ] A (2 min) Math — Add")
        output = app.render(report, explain=True)
        self.assertIn("1 day overdue, streak 0", output)
        self.assertIn("Due today (0 days overdue), streak 0", output)

    def test_explain_preserves_exports(self):
        for mode in ("--json", "--markdown"):
            with self.subTest(mode=mode):
                expected = subprocess.check_output(self.command + [mode])
                self.assertEqual(subprocess.check_output(self.command + [mode, "--explain"]),
                                 expected)


class RemainingTests(unittest.TestCase):
    def test_example_remaining_cli(self):
        output = subprocess.check_output([
            sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
            "--budget", "20",
        ], text=True)
        self.assertEqual(output.splitlines()[-2:], ["3 minutes remaining", "Due but deferred: C1"])

    def test_remaining_boundaries_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write("id,subject,prompt,reviewed,streak,minutes\n"
                             "A,Math,Add,2026-12-22,0,5\n")
            for budget, planned, remaining in [(5, 5, "0 minutes"), (4, 0, "4 minutes"),
                                                (6, 5, "1 minute")]:
                with self.subTest(budget=budget):
                    output = subprocess.check_output([
                        sys.executable, "retrydeck.py", path, "--today", "2026-12-23",
                        "--budget", str(budget),
                    ], text=True)
                    self.assertIn(f"{planned} minutes planned", output)
                    self.assertIn(f"{remaining} remaining", output.splitlines())


class BacklogTests(unittest.TestCase):
    def test_backlog_independent_of_budget_cli(self):
        for budget, planned in [(1, 0), (20, 17), (30, 27)]:
            with self.subTest(budget=budget):
                output = subprocess.check_output([
                    sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
                    "--budget", str(budget), "--backlog",
                ], text=True)
                self.assertIn(f"{planned} minutes planned", output)
                self.assertEqual(output.splitlines().count("Backlog: 27 minutes due"), 1)
                self.assertNotIn("P1", output)

    def test_filtered_backlog_with_count(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(
                    "id,subject,prompt,reviewed,streak,minutes\n"
                    "A,Math,Add,2026-12-21,0,3\n"
                    "B,Math,Divide,2026-12-22,0,4\n"
                    "C,Math,Subtract,2026-12-23,0,5\n"
                    "D,Art,Sketch,2026-12-22,0,9\n"
                )
            command = [sys.executable, "retrydeck.py", path, "--today", "2026-12-23",
                       "--count", "1", "--subject", "Math"]
            plain = subprocess.check_output(command, text=True)
            self.assertIn("Due but deferred: B", plain)
            self.assertNotIn("Backlog", plain)
            self.assertEqual(subprocess.check_output(command + ["--backlog"], text=True),
                             plain + "Backlog: 7 minutes due\n")

    def test_no_questions_due(self):
        output = subprocess.check_output([
            sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23",
            "--subject", "Physics", "--backlog",
        ], text=True)
        self.assertIn("Backlog: 0 minutes due", output)

    def test_backlog_preserves_exports(self):
        for mode in ("--json", "--markdown"):
            with self.subTest(mode=mode):
                command = [sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23", mode]
                self.assertEqual(subprocess.check_output(command + ["--backlog"]),
                                 subprocess.check_output(command))


class TomorrowTests(unittest.TestCase):
    def test_example_preview_cli(self):
        command = [sys.executable, "retrydeck.py", "example.csv",
                   "--today", "2026-12-23", "--budget", "20", "--backlog"]
        plain = subprocess.check_output(command, text=True)
        preview = subprocess.check_output(command + ["--tomorrow"], text=True)
        self.assertNotIn("P1", plain)
        self.assertIn("17 minutes planned", plain)
        self.assertIn("Backlog: 27 minutes due", plain)
        self.assertTrue(preview.startswith(plain + "\nDue tomorrow:\n"))
        self.assertEqual(preview.count("P1"), 1)
        self.assertIn("P1 (8 min) Physics", preview)

    def test_preview_is_only_one_day_ahead(self):
        for day, expected in (("2026-12-22", "No questions due tomorrow."),
                              ("2026-12-23", "P1 (8 min) Physics"),
                              ("2026-12-24", "No questions due tomorrow.")):
            with self.subTest(day=day):
                output = subprocess.check_output([
                    sys.executable, "retrydeck.py", "example.csv", "--today", day,
                    "--subject", "Physics", "--tomorrow",
                ], text=True)
                section = output.split("Due tomorrow:\n", 1)[1]
                self.assertIn(expected, section)
                if day == "2026-12-24":
                    self.assertIn("[ ] P1", output.split("Due tomorrow:")[0])
                else:
                    self.assertIn("0 minutes planned", output)

    def test_year_rollover_and_filters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(
                    "id,subject,prompt,reviewed,streak,minutes\n"
                    "A,Math,Add,2026-12-31,0,5\n"
                    "B,Math,Divide,2026-12-29,1,6\n"
                    "C,Math,Subtract,2026-12-30,1,7\n"
                    "D,Art,Sketch,2026-12-31,0,8\n"
                    "E,Math,Multiply,2026-12-30,0,2\n"
                )
            output = subprocess.check_output([
                sys.executable, "retrydeck.py", path, "--today", "2026-12-31",
                "--budget", "1", "--count", "1", "--subject", "Math", "--tomorrow",
            ], text=True)
        self.assertIn("0 minutes planned", output)
        self.assertIn("Due but deferred: E", output)
        self.assertEqual(output.split("Due tomorrow:\n")[1].splitlines(), [
            "A (5 min) Math — Add",
            "B (6 min) Math — Divide",
        ])

    def test_preview_preserves_exports(self):
        for mode in ("--json", "--markdown"):
            with self.subTest(mode=mode):
                command = [sys.executable, "retrydeck.py", "example.csv",
                           "--today", "2026-12-23", mode]
                self.assertEqual(subprocess.check_output(command + ["--tomorrow"]),
                                 subprocess.check_output(command))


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


class RecordErrorTests(unittest.TestCase):
    HEADER = "id,subject,prompt,reviewed,streak,minutes\n"
    GOOD = "M1,Math,Find the slope,2026-12-18,0,20\n"

    def run_cli(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = directory + "/questions.csv"
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(self.HEADER + text)
            return subprocess.run([sys.executable, "retrydeck.py", path, "--today", "2026-12-23"],
                                  capture_output=True, text=True)

    def assert_error(self, text, expected):
        result = self.run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"error: {expected}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_bad_date_in_second_record(self):
        self.assert_error(self.GOOD + "M2,Math,Find the area,2026-13-01,0,5\n",
                          "record 2, column reviewed: expected a YYYY-MM-DD date")

    def test_bad_streak_after_multiline_prompt(self):
        stderr = self.assert_error(
            'M1,Math,"Hidden first,\nhidden second",2026-12-18,0,20\n'
            "M2,Math,Hidden third,2026-12-18,two,5\n",
            "record 2, column streak: expected a whole number")
        self.assertNotIn("hidden", stderr.lower())

    def test_other_columns(self):
        cases = {
            "M2,Math,Find the area,2026-12-18,0,1.5\n": "column minutes: expected a whole number",
            "M2,Math,Find the area,2026-12-18,0,0\n": "column minutes: must be at least 1",
            "M2,Math,Find the area,2026-12-18,-1,5\n": "column streak: must be zero or more",
            "M2,Math,Find the area,2026-12-24,0,5\n": "column reviewed: date is after 2026-12-23",
            "M1,Math,Find the area,2026-12-18,0,5\n": "column id: duplicate ID 'M1'",
        }
        for row, expected in cases.items():
            with self.subTest(expected=expected):
                self.assert_error(self.GOOD + row, f"record 2, {expected}")

    def test_malformed_records(self):
        self.assert_error(self.GOOD + "M2,Math,Find the area,2026-12-18,0\n",
                          "record 2: missing or extra field near line 3")
        self.assert_error(self.GOOD + 'M2,Math,"Find the area,2026-12-18,0,5\n', "record 2: ")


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


class DueMinutesTests(unittest.TestCase):
    command = [sys.executable, "retrydeck.py", "example.csv", "--today", "2026-12-23", "--due-minutes"]

    def test_due_minutes_is_independent_of_budget(self):
        for budget in ("1", "20", "60"):
            with self.subTest(budget=budget):
                raw = subprocess.check_output(self.command + ["--json", "--budget", budget])
                self.assertEqual(json.loads(raw)["due_minutes"], 27)

    def test_due_minutes_respects_subject_filter(self):
        raw = subprocess.check_output(self.command + ["--subject", "No such subject"], encoding="utf-8")
        self.assertIn("0 minutes due", raw)


class TagTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.path = self.write(
            "questions.csv",
            "id,subject,prompt,reviewed,streak,minutes\n"
            "M1,Math,Find the slope,2026-12-18,0,20\n"
            "C1,Chemistry,Name an element,2026-12-20,0,10\n"
            "B1,Biology,Label a cell,2026-12-21,0,5\n",
        )
        # M1 has no tags. C1 has two tags and one repeated row.
        self.tags = self.write("tags.csv", "id,tag\nC1,exam\nC1,lab\nC1,exam\nB1,lab\n")
        self.rows = app.load(self.path)
        self.mappings = app.load(self.tags, app.TAG_FIELDS)

    def write(self, name, text):
        path = self.directory + "/" + name
        with open(path, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        return path

    def run_cli(self, *extra):
        return subprocess.run(
            [sys.executable, "retrydeck.py", self.path, "--today", "2026-12-23",
             "--budget", "20", "--json", *extra],
            capture_output=True, text=True, encoding="utf-8",
        )

    def ids(self, **options):
        report = app.analyze(self.rows, "2026-12-23", 20, mappings=self.mappings, **options)
        return [item["id"] for item in report["plan"]]

    def test_two_matching_tags_select_once_cli(self):
        result = self.run_cli("--tags", self.tags, "--tag", "exam", "--tag", "lab")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual([item["id"] for item in report["plan"]], ["C1", "B1"])
        self.assertEqual(report["minutes"], 15)
        self.assertEqual(report["deferred"], [])

    def test_duplicate_mapping_selects_once(self):
        self.assertEqual(self.ids(tags=["exam"]), ["C1"])

    def test_untagged_card_only_without_tag_filter(self):
        self.assertNotIn("M1", self.ids(tags=["exam", "lab"]))
        self.assertEqual(self.ids(), ["M1"])

    def test_tag_and_subject_must_both_match(self):
        self.assertEqual(self.ids(tags=["lab"], subjects=["Biology"]), ["B1"])

    def test_unmatched_tag(self):
        self.assertEqual(self.ids(tags=["Exam"]), [])

    def test_unknown_id_cli(self):
        path = self.write("orphan.csv", "id,tag\nC1,exam\nZ9,lab\n")
        for extra in ([], ["--tag", "exam"]):
            with self.subTest(extra=extra):
                result = self.run_cli("--tags", path, *extra)
                self.assertEqual(result.returncode, 2)
                self.assertIn("unknown ID in tags file: Z9", result.stderr)

    def test_tag_without_file_cli(self):
        result = self.run_cli("--tag", "exam")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--tag needs a --tags file", result.stderr)

    def test_wrong_tag_header(self):
        path = self.write("wrong.csv", "tag,id\nexam,C1\n")
        with self.assertRaises(ValueError):
            app.load(path, app.TAG_FIELDS)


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
            "0 minutes remaining",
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
