"""Run with python tests/test_noisy_study.py on the Windows research machine."""
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/noisy_kisa"))
from analysis import DBS, NOISE, comparison_row, native_table
import study_cache


class StudyCacheTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.binary = root / "noisy_foreground.exe"
        self.runtime = root / "onnxruntime.dll"
        self.source = root / "input.tif"
        self.outputs = [root/"score.csv", root/"model.onnx"]
        for path in (self.binary, self.runtime, self.source, *self.outputs):
            path.write_bytes(b"original")
        self.build = patch.object(study_cache, "BUILD", root)
        self.build.start()
        self.addCleanup(self.build.stop)
        self.runs = 0

    def generate(self, stage):
        self.runs += 1
        for path in self.outputs:
            (stage/path.name).write_text(str(self.runs))

    def run_trial(self, seed=1, generate=None):
        study_cache.cached_tool("foreground", [seed], [self.source], self.outputs, generate or self.generate)

    def test_reuse_requires_matching_provenance_and_all_outputs(self):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(self.run_trial, (1, 1)))
        self.assertEqual(self.runs, 1)  # Includes migration from preexisting files without provenance.
        for index, path in enumerate((self.source, self.binary, self.runtime, self.outputs[1]), 2):
            path.write_bytes(b"changed")
            self.run_trial()
            self.assertEqual(self.runs, index)
        self.run_trial(seed=2)
        self.outputs[1].unlink()
        self.run_trial(seed=2)
        self.assertEqual(self.runs, 7)

    def test_failed_refresh_leaves_previous_results_usable(self):
        self.run_trial()
        def interrupted(stage):
            (stage/self.outputs[0].name).write_bytes(b"incomplete")
            raise RuntimeError("interrupted")
        with self.assertRaises(RuntimeError):
            self.run_trial(seed=2, generate=interrupted)
        self.run_trial()
        self.assertEqual([p.read_text() for p in self.outputs], ["1", "1"])
        self.assertEqual(self.runs, 1)

    def test_changing_an_input_during_computation_does_not_publish_scores(self):
        def changed_input(stage):
            self.generate(stage)
            self.source.write_bytes(b"new input")
        with self.assertRaisesRegex(ValueError, "Inputs changed"):
            self.run_trial(generate=changed_input)
        self.assertEqual([p.read_bytes() for p in self.outputs], [b"original", b"original"])
        self.run_trial()
        self.assertEqual(self.runs, 2)


class NativeResultsTest(unittest.TestCase):
    def test_full_pair_rows_are_unambiguous_and_complete(self):
        rows = [dict(arm="base", db=db, seed=seed, condition=mode, enroll_condition=mode,
                     attempt_condition=mode, scorer="DLL", split="all", genuine=280, impostor=2880)
                for db in DBS for seed, mode in [(0, "clean"), *((1, m) for m in NOISE)]]
        self.assertEqual(len(native_table(rows, "base", [1])), len(rows))
        for invalid in (rows[:-1], rows+[rows[-1]]):
            with self.assertRaises(ValueError):
                native_table(invalid, "base", [1])
        row = rows[0]
        self.assertIs(comparison_row([dict(row, scorer="0.220000"), row], "clean", "clean"), row)
        for invalid in ([row, row], [dict(row, genuine=279)], [dict(row, attempt_condition="g40")]):
            with self.assertRaises(ValueError):
                comparison_row(invalid, "clean", "clean")


if __name__ == "__main__":
    unittest.main()
