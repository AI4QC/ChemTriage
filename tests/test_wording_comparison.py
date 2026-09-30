"""One offline workflow check: real input construction, fake calls, real scoring."""

from __future__ import annotations

import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import execute_prompt_matched_ablation_plan as executor
from scripts import prepare_wording_comparison as preparation
from scripts.build_wording_control_pilot import _pivot, _read_jsonl
from scripts.evaluate_wording_comparison import evaluate, write_outputs


class WordingComparisonTest(unittest.TestCase):
    def test_offline_workflow_keeps_facts_identity_pairing_and_failed_spend(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            checkout = root / "frozen"
            checkout.mkdir()
            git_output = lambda args, cwd, text: preparation.EXECUTION_HEAD if args[1] == "rev-parse" else ""
            with patch.object(preparation.subprocess, "check_output", side_effect=git_output), \
                    patch.object(preparation, "_surface_audit", return_value={"offline_fixture": True}) as audit:
                plan = preparation.prepare(
                    execution_root=checkout, rewrites_path=preparation.DEFAULT_REWRITES,
                    env_file=root / "unread-and-absent.env", output_root=root / "prepared", python=Path(sys.executable),
                )
                self.assertEqual(audit.call_count, 2)
            self.assertEqual(plan["planned_units"], 288)
            self.assertEqual(plan["records_per_variant"], 36)
            self.assertEqual(plan["independent_mothers"], 12)
            self.assertEqual(plan["status"], "exploratory_pilot")
            self.assertFalse(plan["claim_eligible"])
            self.assertFalse(plan["rewrite_review"]["new_human_review"])
            self.assertFalse(plan["rewrite_review"]["independent_blinded_label_review"])
            self.assertEqual(plan["recorded_condition_names"]["Ledger-Router"], "MEOR-S-Terra-S-Sol-v3")
            self.assertEqual(len({unit["run_dir"] for unit in plan["units"]}), 288)
            self.assertEqual(len({(unit["reporting_condition"], unit["sample_id"]) for unit in plan["units"]}), 288)
            for counts in plan["position_counts_by_mother"].values():
                self.assertEqual(set(counts.values()), {1, 2})
                self.assertEqual(sum(counts.values()), 12)
            by_unit = {(unit["condition"], unit["variant"], unit["sample_id"]): unit for unit in plan["units"]}
            def comparable(command):
                result = list(command)
                for flag in ("--runtime-jsonl", "--output", "--raw-dir"):
                    result[result.index(flag) + 1] = "variant-path"
                return result
            for condition in preparation.CONDITIONS:
                for sid in plan["sample_ids"]:
                    old, new = (by_unit[(condition, variant, sid)] for variant in preparation.VARIANTS)
                    self.assertEqual(comparable(old["command"]), comparable(new["command"]))
                    self.assertEqual(Path(old["command"][1]).parent.parent, checkout)
                    self.assertEqual(old["command"][old["command"].index("--max-retries") + 1], "0")
                    if condition != "Sol-Compact":
                        self.assertEqual(old["command"][old["command"].index("--prompt-mode") + 1], "obligation_router_v2")
            original = _read_jsonl(Path(plan["variants"]["original"]["runtime"]))
            reworded = _read_jsonl(Path(plan["variants"]["reworded"]["runtime"]))
            references = _read_jsonl(Path(plan["variants"]["original"]["truth"]))
            self.assertEqual(references, _read_jsonl(Path(plan["variants"]["reworded"]["truth"])))
            parents = _read_jsonl(Path(plan["source_runtime"]))
            parent_truth = _read_jsonl(Path(plan["source_truth"]))
            rewrites = {row["mother_id"]: row for row in json.loads(preparation.DEFAULT_REWRITES.read_text())["records"]}
            for sid, row in original.items():
                self.assertEqual(row, parents[sid])
                self.assertEqual(references[sid], parent_truth[sid])
                restored = copy.deepcopy(reworded[sid])
                pivot_id = rewrites[row["mother_id"]]["pivot_resource_id"]
                _pivot(restored["input"]["context"]["resources"], pivot_id)["description"] = _pivot(
                    row["input"]["context"]["resources"], pivot_id)["description"]
                self.assertEqual(restored, row)
                self.assertEqual(reworded[sid]["metadata"], row["metadata"])
            # Exercise the actual bounded pool and outcome identities; commands
            # only print cwd and append a per-directory invocation marker.
            smoke = dict(plan, units=[dict(unit) for unit in plan["units"][:8]])
            for unit in smoke["units"]:
                unit["run_dir"] = str(root / "smoke" / unit["reporting_condition"])
                marker = str(Path(unit["run_dir"]) / "invocations.txt")
                unit["command"] = [sys.executable, "-c", (
                    "from pathlib import Path\nprint(Path.cwd())\n"
                    f"with Path({marker!r}).open('a') as marker:\n    marker.write('once\\n')\n"
                )]
            with patch.object(executor.subprocess, "check_output", side_effect=git_output):
                execution = executor.execute_plan(smoke, jobs=8)
            self.assertEqual(execution["submitted_units"], 8)
            self.assertEqual(len({row["reporting_condition"] for row in execution["outcomes"]}), 8)
            for unit in smoke["units"]:
                self.assertEqual((Path(unit["run_dir"]) / "run.log").read_text().strip(), str(checkout))
                self.assertEqual((Path(unit["run_dir"]) / "invocations.txt").read_text().splitlines(), ["once"])
            first_mother = sorted({row["mother_id"] for row in references.values()})[0]
            for unit in plan["units"]:
                sid, condition = unit["sample_id"], unit["condition"]
                wanted = references[sid]["expected"]["terminal_decision"]
                actual = wanted
                affected = unit["variant"] == "reworded" and unit["mother_id"] == first_mother
                if affected and wanted == "approve":
                    actual = "reject"
                elif affected and wanted == "escalate":
                    actual = "approve"
                usage = {"api_calls": 1, "elapsed_seconds": 2, "priced_cost_usd": 0.1,
                         "prompt_tokens": 100, "completion_tokens": 10, "max_retries_per_call": 0}
                prediction = {"sample_id": sid, "terminal_decision": actual}
                raw = {"sample_id": sid, "code_version": "dbb43e8", "run_metrics": usage}
                if condition == "Sol-Compact":
                    raw["condition"] = {"profile": "S-Sol"}
                    prediction["run_metadata"] = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 12288}
                else:
                    raw["condition"] = {"name": plan["recorded_condition_names"][condition]}
                    raw["decoding"] = {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 12288,
                                       "request_timeout_seconds": 600.0, "per_call_max_retries": 0}
                    if condition == "Ledger-Router":
                        raw["decoding"]["prompt_mode"] = "obligation_router_v2"
                    else:
                        raw["prompt_mode"] = "obligation_router_v2"
                if affected and wanted == "reject":
                    raw["failure_class"] = "provider_transient"
                raw_dir = Path(unit["raw_dir"])
                raw_dir.mkdir(parents=True)
                (raw_dir / f"{sid}.json").write_text(json.dumps(raw))
                Path(unit["predictions"]).write_text(json.dumps(prediction) + "\n")
            report = evaluate(plan, draws=40, seed=7)
            for condition in preparation.CONDITIONS:
                self.assertEqual(report["conditions"][condition]["original"]["n"], 36)
                self.assertEqual(report["conditions"][condition]["reworded"]["n"], 35)
                comparison = report["paired_comparisons"][condition]
                self.assertEqual(comparison["shared_terminal_records"], 35)
                self.assertEqual(comparison["shared_accounted_attempts"], 36)
                self.assertEqual(comparison["correctness_change_counts"]["correct_to_wrong"], 2)
                self.assertEqual(comparison["correctness_change_counts"]["unpaired"], 1)
                self.assertAlmostEqual(report["conditions"][condition]["reworded"]["observed_total_cost_usd"], 3.6)
            self.assertEqual(len(report["failures"]), 4)
            self.assertTrue(all(row["actual_decision"] is None and row["correct"] is None for row in report["failures"]))
            out = root / "evaluation"
            write_outputs(out, report)
            with (out / "per_sample.csv").open() as handle:
                reader = csv.DictReader(handle)
                self.assertNotIn("description", reader.fieldnames)
                self.assertNotIn("raw_response", reader.fieldnames)
                self.assertEqual(len(list(reader)), 288)
            with (out / "paired_changes.csv").open() as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 144)


if __name__ == "__main__":
    unittest.main()
