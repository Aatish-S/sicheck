"""Every tests/corpus/*.sdc declares the rules it must trigger on its first line."""

import glob
import os
import unittest

import context  # noqa: F401
from sicheck.core import analyze_file

HERE = os.path.dirname(os.path.abspath(__file__))


def expected(path):
    with open(path, encoding="utf-8-sig") as fh:
        first = fh.readline().strip()
    assert first.startswith("# expect:"), f"{path}: first line must be '# expect: ...'"
    body = first.split(":", 1)[1].strip()
    return set() if body == "none" else {x.strip() for x in body.split(",")}


class CorpusTests(unittest.TestCase):
    def test_synthetic_corpus(self):
        files = sorted(glob.glob(os.path.join(HERE, "corpus", "*.sdc")))
        self.assertGreater(len(files), 10)
        for path in files:
            with self.subTest(file=os.path.basename(path)):
                got = {f.rule for f in analyze_file(path).findings}
                self.assertEqual(got, expected(path))

    def test_every_rule_has_a_positive_case(self):
        covered = set()
        for path in glob.glob(os.path.join(HERE, "corpus", "*.sdc")):
            covered |= expected(path)
        for rule in ["SDC001", "SDC002", "SDC003", "SDC004", "SDC005", "SDC006",
                     "SDC007", "SDC008", "SDC009", "SDC010", "SDC011", "SDC900"]:
            self.assertIn(rule, covered)

    def test_real_ibex_sdc_has_no_errors_and_full_coverage(self):
        files = sorted(glob.glob(os.path.join(HERE, "corpus", "real", "*.sdc")))
        self.assertTrue(files)
        for path in files:
            with self.subTest(file=os.path.basename(path)):
                r = analyze_file(path)
                self.assertEqual(r.counts()["error"], 0)
                self.assertEqual(r.skipped, 0)
                self.assertEqual(r.errors, 0)
                self.assertGreater(r.commands, 0)

    def test_reports_are_deterministic(self):
        path = os.path.join(HERE, "corpus", "fp_blanket_async.sdc")
        a, b = analyze_file(path).to_dict(), analyze_file(path).to_dict()
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
