"""Benchmark v2 must stay honest: key matches the tool, prompts leak nothing, scoring maths is right."""

import contextlib
import io
import json
import os
import re
import tempfile
import unittest

import context  # noqa: F401
from sicheck import bench2, cli

HERE = os.path.dirname(os.path.abspath(__file__))
B2 = os.path.join(HERE, "..", "benchmark_v2")


def manifest():
    return bench2.load_manifest(B2)


class KeyTests(unittest.TestCase):
    def test_sicheck_matches_the_key_except_where_it_is_blind(self):
        m = manifest()
        for c in m["cases"]:
            got = set(bench2._sicheck_locations(m, c))
            if c["visibility"] == "beyond_tool" and c["expected_rules"]:
                self.assertNotEqual(got, set().union(*bench2.units(c)), c["id"])  # the tool cannot see it
                continue
            want = set().union(*bench2.units(c)) if bench2.units(c) else set()
            if c["domain"] == "sdc":
                self.assertTrue(got <= want, c["id"])
                self.assertEqual(sum(1 for u in bench2.units(c) if u & got), len(bench2.units(c)), c["id"])
            else:
                self.assertEqual(got, want, c["id"])

    def test_scale_cases_have_both_bugs_and_clean_decoys_at_every_size(self):
        m = manifest()
        t = [c for c in m["cases"] if c["track"] == "T"]
        self.assertGreaterEqual(len(t), 6)
        self.assertEqual({c["instances"] for c in t}, {80, 300, 800})
        for size in (80, 300, 800):
            at = [c for c in t if c["instances"] == size]
            self.assertTrue(any(not c["expected"] for c in at), f"no clean case at {size}")
            self.assertTrue(any(c["expected"] for c in at), f"no buggy case at {size}")

    def test_injected_subjects_are_really_in_the_files(self):
        m = manifest()
        for c in (c for c in m["cases"] if c["track"] == "T" and c["expected"]):
            text = " ".join(bench2._read(m, rel) for rel in c["files"].values())
            for s in c["expected"]:
                self.assertIn(s, text, f"{c['id']}: {s}")

    def test_every_scale_bug_kind_is_used(self):
        kinds = set()
        for c in manifest()["cases"]:
            kinds |= set(c.get("bugs", {}))
        self.assertEqual(kinds, {"rename_input", "rename_output", "omit_input", "dup_pin", "unknown_cell",
                                 "lef_dir", "lef_missing_pin", "lef_extra_pin"})


class PromptTests(unittest.TestCase):
    def test_prompts_name_no_rule_and_leak_nothing(self):
        m = manifest()
        for c in m["cases"]:
            p = bench2.case_prompt(m, c)
            self.assertIsNone(re.search(r"\b(?:SDC|PIN)\d{3}\b", p), c["id"])
            for word in ("decoy", "visibility", "beyond_tool", "expected", "injected", "hazard menu"):
                self.assertNotIn(word, p.lower(), f"{c['id']} prompt mentions {word!r}")

    def test_files_carry_no_hints(self):
        m = manifest()
        for c in m["cases"]:
            for rel in c["files"].values():
                text = bench2._read(m, rel)
                self.assertIsNone(re.search(r"\b(?:SDC|PIN)\d{3}\b", text), rel)
                self.assertIsNone(re.search(r"\bbug\b|inject|\bexpected\b", text.lower()), rel)

    def test_export_writes_every_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            names = sorted(os.path.basename(p) for p in bench2.export(manifest(), d))
            self.assertIn("prompt_open_sdc.md", names)
            self.assertIn("prompt_open_pins.md", names)
            self.assertEqual([n for n in names if re.fullmatch(r"prompt_t\d\d\.md", n)],
                             [f"prompt_t0{i}.md" for i in range(1, 9)])
            with open(os.path.join(d, "answers_template.json"), encoding="utf-8") as fh:
                self.assertEqual(len(json.load(fh)), len(manifest()["cases"]))

    def test_the_open_prompt_has_no_menu(self):
        m = manifest()
        with tempfile.TemporaryDirectory() as d:
            bench2.export(m, d)
            with open(os.path.join(d, "prompt_open_sdc.md"), encoding="utf-8") as fh:
                text = fh.read()
        self.assertNotIn("set_false_path whose", text)  # the v1 menu wording
        self.assertNotIn("SDC00", text)


class AnswerTests(unittest.TestCase):
    def test_parse_tolerates_fences_and_dict_items(self):
        t = 'ok\n```json\n{"os01": [5, "line 6"], "t01": [{"instance": "_1_"}], "x": {"findings": [3]}}\n```'
        self.assertEqual(bench2.parse_answers(t), {"os01": [5, "line 6"], "t01": ["_1_"], "x": [3]})
        with self.assertRaises(ValueError):
            bench2.parse_answers("no json")

    def test_merge_combines_files(self):
        self.assertEqual(bench2.merge_answers(['{"a": [1]}', '{"b": [2]}']), {"a": [1], "b": [2]})


class ScoringTests(unittest.TestCase):
    def test_exact_numbers(self):
        m = {"dir": ".", "version": 2, "cases": [
            {"id": "a", "track": "O", "domain": "sdc", "visibility": "silent",
             "hazards": [{"rule": "SDC001", "lines": [5, 6]}, {"rule": "SDC008", "lines": [9]}], "expected_rules": []},
            {"id": "b", "track": "O", "domain": "sdc", "visibility": "decoy", "hazards": [], "expected_rules": []},
            {"id": "c", "track": "T", "domain": "pins", "visibility": "injected", "instances": 80,
             "expected": ["u1", "\\u2[3]"]},
            {"id": "d", "track": "T", "domain": "pins", "visibility": "decoy", "instances": 80, "expected": []},
        ]}
        ans = {"a": [6, "line 12"], "b": [], "c": ["u1", "`u9`", "u2[3]"]}  # d unanswered
        s = bench2.score(m, ans)
        a = next(r for r in s["rows"] if r["id"] == "a")
        self.assertEqual((a["found"], a["units"], a["false_alarms"]), (1, 2, [12]))
        c = next(r for r in s["rows"] if r["id"] == "c")
        self.assertEqual((c["found"], c["units"], c["false_alarms"]), (2, 2, ["u9"]))  # backslash stripped
        o = s["overall"]
        self.assertAlmostEqual(o["recall"], 3 / 4)
        self.assertAlmostEqual(o["precision"], 3 / 5)  # good: 6, u1, u2[3]; flagged adds 12 and u9
        self.assertEqual(s["unanswered"], ["d"])
        self.assertEqual(s["overall"]["decoys"], 2)

    def test_baselines(self):
        m = manifest()
        none = bench2.score(m, bench2.baseline(m, "none"))
        self.assertEqual(none["overall"]["recall"], 0)
        self.assertEqual(none["overall"]["decoy_false_alarm_rate"], 0)
        everything = bench2.score(m, bench2.baseline(m, "all"))
        self.assertEqual(everything["overall"]["recall"], 1)
        self.assertEqual(everything["overall"]["decoy_false_alarm_rate"], 1)
        self.assertLess(everything["overall"]["precision"], 0.05)
        tool = bench2.score(m, bench2.baseline(m, "sicheck"))
        self.assertEqual(tool["by_track"]["T"]["exact"], 1)
        self.assertEqual(tool["overall"]["precision"], 1)
        self.assertEqual([r["id"] for r in tool["rows"] if r["found"] < r["units"]], ["os20"])

    def test_cli(self):
        def run(argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(argv)
            return rc, out.getvalue()

        rc, out = run(["bench2", "baseline", "sicheck", "--dir", B2])
        self.assertEqual(rc, 0)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            fh.write(out)
        self.addCleanup(os.unlink, fh.name)
        rc, text = run(["bench2", "score", fh.name, "--dir", B2, "--label", "tool"])
        self.assertEqual(rc, 0)
        self.assertIn("benchmark v2 score tool", text)
        self.assertEqual(run(["bench2", "score", "--dir", B2])[0], 2)
        self.assertEqual(run(["bench2", "baseline", "nonsense", "--dir", B2])[0], 2)


if __name__ == "__main__":
    unittest.main()
