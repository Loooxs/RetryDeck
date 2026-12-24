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
