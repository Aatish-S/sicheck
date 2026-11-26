"""The benchmark must stay honest: key matches the tool, prompts leak nothing, scoring maths is right."""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

import context  # noqa: F401
from sicheck import bench, cli

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.join(HERE, "..", "benchmark")


def manifest():
    return bench.load_manifest(BENCH)


class KeyTests(unittest.TestCase):
    def test_manifest_matches_the_case_definitions(self):
        """benchmark/cases and manifest.json are generated; they must not be stale."""
        spec = importlib.util.spec_from_file_location("bench_build", os.path.join(BENCH, "build.py"))
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        m = manifest()
        by_id = {c["id"]: c for c in m["cases"]}
        self.assertEqual(set(by_id), set(build.SDC) | set(build.PINS))
        for cid, c in build.SDC.items():
            self.assertEqual(by_id[cid]["expected"], c["expected"], cid)
            with open(os.path.join(BENCH, by_id[cid]["files"]["constraints"]), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), c["text"], f"{cid}: file differs from build.py, rerun it")
        for cid, c in build.PINS.items():
            self.assertEqual(by_id[cid]["expected"], c["expected"], cid)

    def test_sicheck_agrees_with_the_key_except_where_it_is_blind(self):
        m = manifest()
        for c in m["cases"]:
            got = bench._sicheck_answer(m, c)
            if c["visibility"] == "beyond_tool":
                # the tool must say it did not analyse the loop, and must miss any hazard hidden in it
                from sicheck.core import analyze_file
                res = analyze_file(os.path.join(BENCH, c["files"]["constraints"]))
                self.assertTrue(any(f.rule == "SDC900" for f in res.findings), c["id"])
                if c["expected"]:
                    self.assertNotEqual(got, set(c["expected"]), f"{c['id']} is no longer beyond the tool")
            else:
                self.assertEqual(got, set(c["expected"]), c["id"])

    def test_every_menu_hazard_has_a_positive_case(self):
        m = manifest()
        covered = {h for c in m["cases"] for h in c["expected"]}
        # PIN002/006/014/015 and SDC-menu entries below are checked by the unit tests of their own checkers
        for hazard in ["SDC001", "SDC002", "SDC003", "SDC004", "SDC005", "SDC006", "SDC007", "SDC008",
                       "SDC009", "SDC010", "SDC011", "PIN003", "PIN004", "PIN005", "PIN010", "PIN011",
                       "PIN012", "PIN013"]:
            self.assertIn(hazard, covered)

    def test_there_are_decoys_in_both_domains(self):
        m = manifest()
        for dom in ("sdc", "pins"):
            self.assertTrue(any(c["domain"] == dom and not c["expected"] for c in m["cases"]), dom)


class PromptTests(unittest.TestCase):
    def test_prompts_do_not_leak_the_key(self):
        m = manifest()
        for c in m["cases"]:
            p = bench.case_prompt(m, c)
            self.assertNotIn(c["note"], p)
            for word in ("decoy", "visibility", "beyond_tool", "expect"):
                self.assertNotIn(word, p.lower(), f"{c['id']} prompt mentions {word!r}")
        allp = bench.all_in_one_prompt(m)
        self.assertNotIn("decoy", allp.lower())
        for c in m["cases"]:
            self.assertIn(f"### Case {c['id']}", allp)

    def test_case_files_carry_no_hints(self):
        m = manifest()
        for c in m["cases"]:
            for rel in c["files"].values():
                with open(os.path.join(BENCH, rel), encoding="utf-8") as fh:
                    text = fh.read()
                self.assertNotRegex(text, r"\b(SDC|PIN)\d{3}\b", rel)
                self.assertNotIn("expect", text.lower(), rel)

    def test_export_writes_three_files(self):
        with tempfile.TemporaryDirectory() as d:
            paths = bench.export(manifest(), d)
            self.assertEqual(sorted(os.path.basename(p) for p in paths),
                             ["answers_template.json", "prompt_all_in_one.md", "prompts.jsonl"])
            with open(os.path.join(d, "answers_template.json"), encoding="utf-8") as fh:
                tpl = json.load(fh)
            self.assertEqual(len(tpl), len(manifest()["cases"]))
            with open(os.path.join(d, "prompts.jsonl"), encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            self.assertEqual(len(lines), len(tpl))


class AnswerParsingTests(unittest.TestCase):
    def test_tolerates_fences_chatter_case_and_nesting(self):
        text = 'Sure! Here you go:\n```json\n{"s01": ["sdc001"], "s02": {"hazards": ["SDC001 (warn)", "SDC002"]},' \
               ' "s03": []}\n```\nHope that helps.'
        self.assertEqual(bench.parse_answers(text),
                         {"s01": {"SDC001"}, "s02": {"SDC001", "SDC002"}, "s03": set()})

    def test_rejects_text_without_json(self):
        with self.assertRaises(ValueError):
            bench.parse_answers("I could not do this.")


class ScoringTests(unittest.TestCase):
    def test_baselines(self):
        m = manifest()
        none = bench.score(m, {k: set(v) for k, v in bench.baseline(m, "none").items()})
        self.assertEqual(none["recall"], 0)
        self.assertEqual(none["decoy_false_alarm_rate"], 0)
        everything = bench.score(m, {k: set(v) for k, v in bench.baseline(m, "all").items()})
        self.assertEqual(everything["recall"], 1)
        self.assertEqual(everything["decoy_false_alarm_rate"], 1)
        self.assertEqual(everything["exact_match"], 0)
        oracle = bench.score(m, {k: set(v) for k, v in bench.baseline(m, "oracle").items()})
        self.assertEqual(oracle["precision"], 1)
        misses = [r["id"] for r in oracle["rows"] if r["missed"]]
        self.assertEqual(misses, ["s20"])  # the hazard inside a Tcl loop is the only thing the tool misses
        self.assertEqual(oracle["by_visibility"]["beyond_tool"]["recall"], 0)

    def test_exact_numbers(self):
        m = {"dir": ".", "cases": [
            {"id": "a", "domain": "sdc", "visibility": "silent", "expected": ["SDC001", "SDC002"]},
            {"id": "b", "domain": "sdc", "visibility": "loud", "expected": ["SDC008"]},
            {"id": "c", "domain": "sdc", "visibility": "decoy", "expected": []},
            {"id": "d", "domain": "pins", "visibility": "decoy", "expected": []},
        ]}
        ans = {"a": {"SDC001", "SDC009"}, "b": {"SDC008"}, "c": {"SDC003"}}  # d not answered
        s = bench.score(m, ans)
        # tp = 2 (SDC001, SDC008); fp = 2 (SDC009, SDC003); fn = 1 (SDC002)
        self.assertAlmostEqual(s["precision"], 0.5)
        self.assertAlmostEqual(s["recall"], 2 / 3)
        self.assertAlmostEqual(s["exact_match"], 2 / 4)  # b and d
        self.assertAlmostEqual(s["decoy_false_alarm_rate"], 0.5)
        self.assertEqual(s["unanswered"], ["d"])
        self.assertAlmostEqual(s["by_visibility"]["silent"]["recall"], 0.5)
        self.assertAlmostEqual(s["by_visibility"]["loud"]["recall"], 1.0)

    def test_cli(self):
        def run(argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(argv)
            return rc, out.getvalue()

        rc, out = run(["bench", "baseline", "oracle", "--dir", BENCH])
        self.assertEqual(rc, 0)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            fh.write(out)
        self.addCleanup(os.unlink, fh.name)
        rc, text = run(["bench", "score", fh.name, "--dir", BENCH, "--label", "oracle"])
        self.assertEqual(rc, 0)
        self.assertIn("benchmark score oracle", text)
        self.assertEqual(run(["bench", "score", "--dir", BENCH])[0], 2)
        self.assertEqual(run(["bench", "baseline", "nonsense", "--dir", BENCH])[0], 2)


if __name__ == "__main__":
    unittest.main()
