"""Offline regression for version/cwd, one-shot pairing and real JSON scoring."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import execute_prompt_matched_ablation_plan as executor
from scripts.benchmark_profiles import get_profile
from scripts.evaluate_committee_repair_study import evaluate_study, measured_usage
from scripts.prepare_committee_repair_study import CONDITIONS, PROFILE, compile_plan


class CommitteeRepairStudyTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.runtime = self.root / "runtime.jsonl"
        self.truth = self.root / "truth.jsonl"
        self.references = []
        runtime = []
        for mother in range(4):
            for variant, decision in enumerate(("approve", "escalate", "reject")):
                sid, mid = f"S{mother}-{variant}", f"M{mother}"
                runtime.append({"sample_id": sid, "mother_id": mid, "task_type": "goal_to_terminal"})
                self.references.append({"sample_id": sid, "mother_id": mid,
                                        "expected": {"terminal_decision": decision}})
        self.runtime.write_text("".join(json.dumps(row) + "\n" for row in runtime))
        self.truth.write_text("".join(json.dumps(row) + "\n" for row in self.references))
        self.roots = {condition: self.root / condition for condition in CONDITIONS}
        for root in self.roots.values():
            root.mkdir()
        policy = ast.parse("def _effective_sample_rounds(sample, *, task):\n    return 3 if task == 'goal' else 2\n").body[0]
        versions = lambda root: {"root": str(root), "code_head": f"{root.name}-head-full",
                                 "profile": get_profile(PROFILE).fingerprint()}
        with patch("scripts.prepare_committee_repair_study.execution_version", side_effect=versions), \
                patch("scripts.prepare_committee_repair_study.round_policy", return_value=policy), \
                patch("scripts.prepare_committee_repair_study.git_head", return_value="analysis-head"):
            self.plan = compile_plan(
                self.roots["original"], self.roots["repaired"], runtime=self.runtime, truth=self.truth,
                subset={"mother_ids": [f"M{i}" for i in range(4)], "expected_mothers": 4,
                        "expected_records": 12, "selection_method": "input_type_seed", "selection_seed": 7},
                output_root=self.root / "study", env_file=self.root / "does-not-exist.env",
                python=Path(sys.executable),
            )

    def populate(self):
        truth = {row["sample_id"]: row["expected"]["terminal_decision"] for row in self.references}
        for unit in self.plan["units"]:
            directory = Path(unit["run_dir"])
            Path(unit["raw_dir"]).mkdir(parents=True)
            decision = truth[unit["sample_id"]]
            prediction = {"sample_id": unit["sample_id"], "terminal_decision": decision,
                          "trajectory": [{"stage": "initial_planning", "decision": decision}]}
            Path(unit["predictions"]).write_text(json.dumps(prediction) + "\n")
            raw = {
                "sample_id": unit["sample_id"], "code_version": f"{unit['condition']}-head",
                "condition": {**self.plan["execution_versions"][unit["condition"]]["profile"], "max_output_tokens": 12288},
                "run_metrics": {"api_calls": 2, "elapsed_seconds": 4, "priced_cost_usd": 0.1,
                                "max_retries_per_call": 0, "rate_card": "openai",
                                "prompt_tokens": 100, "completion_tokens": 50},
                "raw_output": {"decision": decision, "rounds_taken": 1, "metadata": {
                    "goal_planning_trace": [{"attempt": 1, "accepted": False,
                                              "plan_record": {"error": "Need the exact pressure limit.", "steps": []}}],
                    "revision_trace": [{"round_decision": "escalate"}],
                }},
            }
            (Path(unit["raw_dir"]) / f"{unit['sample_id']}.json").write_text(json.dumps(raw))
            (directory / "run.log").write_text("Inconsistency Checker Response via LiteLLM Tokens: 10p/2c\n")

    def test_prepare_only_preserves_parameters_and_balances_four_mothers(self):
        self.assertEqual(len(self.plan["units"]), 24)
        self.assertFalse(self.plan["model_requests_started"])
        self.assertNotIn("required_jobs", self.plan)
        self.assertEqual(self.plan["original_round_limits"]["S0-0"], 3)
        self.assertEqual(self.plan["subset"]["selection_seed"], 7)
        for condition in CONDITIONS:
            self.assertEqual(self.plan["position_counts_by_mother"][condition], {"1": 2, "2": 2})
        self.assertEqual(len({(u["condition"], u["sample_id"]) for u in self.plan["units"]}), 24)
        for unit in self.plan["units"]:
            command = unit["command"]
            self.assertEqual(Path(command[1]).parent.parent, self.roots[unit["condition"]])
            for option, value in (("--profile", PROFILE), ("--max-retries", "0"), ("--retry-transient", "0"),
                                  ("--request-timeout", "600"), ("--temperature", "0.0"), ("--top-p", "1.0"),
                                  ("--rate-card", "openai"), ("--task", "goal")):
                self.assertEqual(command[command.index(option) + 1], value)
            self.assertEqual(command.count("--sample-id"), 1)
            self.assertNotIn("--resume-existing", command)
            self.assertFalse(Path(unit["run_dir"]).exists())

    def test_executor_jobs_two_uses_each_code_root_once_without_model_calls(self):
        plan = dict(self.plan, units=[dict(unit) for unit in self.plan["units"][:2]])
        for unit in plan["units"]:
            marker = Path(unit["run_dir"]) / "invocations.txt"
            unit["command"] = [sys.executable, "-c", (
                "from pathlib import Path\nprint(Path.cwd())\n"
                f"with Path({str(marker)!r}).open('a') as marker:\n"
                "    marker.write('ran\\n')\n"
            )]
        git_output = lambda args, cwd, text: f"{Path(cwd).name}-head-full\n" if args[1] == "rev-parse" else ""
        with patch.object(executor, "git_head", return_value="analysis-head"), \
                patch.object(executor, "worktree_is_clean", side_effect=AssertionError("analysis edits are allowed")), \
                patch.object(executor.subprocess, "check_output", side_effect=git_output):
            report = executor.execute_plan(plan, jobs=2)
        self.assertEqual(report["jobs"], 2)
        self.assertEqual(report["submitted_units"], 2)
        self.assertEqual(len(report["outcomes"]), 2)
        self.assertEqual(
            {(row["condition"], row["sample_id"]) for row in report["outcomes"]},
            {(unit["condition"], unit["sample_id"]) for unit in plan["units"]},
        )
        self.assertTrue(report["all_submitted_units_exit_zero"])
        self.assertEqual(report["schema_version"], "chemtriage_committee_repair_study_execution_v1")
        for unit in plan["units"]:
            self.assertEqual((Path(unit["run_dir"]) / "run.log").read_text().strip(), unit["execution_root"])
            self.assertEqual((Path(unit["run_dir"]) / "invocations.txt").read_text().splitlines(), ["ran"])

    def test_failures_are_not_labels_and_initial_stop_and_spend_survive(self):
        self.populate()
        unit = next(u for u in self.plan["units"] if u["condition"] == "original" and u["sample_id"] == "S0-1")
        path = Path(unit["raw_dir"]) / "S0-1.json"
        raw = json.loads(path.read_text())
        raw["failure_class"] = "provider_transient"
        raw["execution_error"] = "auth_unavailable"
        # Leave a JSONL decision alongside the failed raw record deliberately.
        path.write_text(json.dumps(raw))
        report = evaluate_study(self.plan, self.references, draws=40, seed=7)
        failure = report["failures"][0]
        self.assertIsNone(failure["actual_decision"])
        self.assertIsNone(failure["correct"])
        self.assertEqual(failure["recorded_prediction_decision"], "escalate")
        self.assertGreater(failure["usage"]["cost_usd"], 0.1)
        self.assertEqual(failure["initial_stop_reason"], "Need the exact pressure limit.")
        self.assertEqual(failure["initial_committee_decision"], "escalate")
        self.assertEqual(report["conditions"]["original"]["n"], 11)
        self.assertAlmostEqual(report["conditions"]["original"]["coverage"], 1100 / 12)
        self.assertEqual(report["paired_comparison"]["shared_terminal_records"], 11)
        self.assertEqual(report["paired_comparison"]["shared_accounted_attempts"], 12)
        self.assertEqual(len(report["by_mother"]), 4)
        self.assertEqual(report["analysis_role"], "development_validation")
        self.assertFalse(report["claim_eligible"])
        actual = next(row for row in report["rows"] if row["sample_id"] == "S0-0" and row["condition"] == "original")
        self.assertEqual(actual["actual_decision"], "approve")
        self.assertEqual(actual["initial_committee_decision"], "escalate")

    def test_checker_already_in_telemetry_is_not_charged_twice(self):
        log = self.root / "run.log"
        log.write_text("Inconsistency Checker Response via LiteLLM Tokens: 10p/2c\n")
        raw = {"run_metrics": {"api_calls": 1, "priced_cost_usd": 0.2,
                              "calls": [{"agent_key": "inconsistency_checker", "prompt_tokens": 10, "completion_tokens": 2}]}}
        usage = measured_usage(raw, log, "S0-0")
        self.assertEqual(usage["api_calls"], 1)
        self.assertEqual(usage["cost_usd"], 0.2)
        self.assertEqual(usage["checker_api_calls_added"], 0)

    def test_timeout_snapshot_preserves_initial_stop_and_cli_exports_failures(self):
        self.populate()
        unit = self.plan["units"][0]
        path = Path(unit["raw_dir"]) / f"{unit['sample_id']}.json"
        raw = json.loads(path.read_text())
        raw["failure_class"] = "local_timeout"
        raw["raw_output"] = {"rounds_taken": 1, "partial_state": {
            "goal_planning_trace": raw["raw_output"]["metadata"]["goal_planning_trace"],
            "revision_trace": [{"round_decision": "reject"}],
        }}
        path.write_text(json.dumps(raw))
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(self.plan))
        out = self.root / "evaluation"
        completed = subprocess.run([
            sys.executable, str(Path(__file__).resolve().parents[1] / "scripts/evaluate_committee_repair_study.py"),
            "--plan", str(plan_path), "--output-root", str(out), "--draws", "40", "--seed", "7",
        ], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads((out / "summary.json").read_text())
        failure = report["failures"][0]
        self.assertEqual(failure["failure_class"], "local_timeout")
        self.assertEqual(failure["initial_stop_reason"], "Need the exact pressure limit.")
        self.assertEqual(failure["initial_committee_decision"], "reject")
        self.assertIsNone(failure["actual_decision"])
        self.assertTrue((out / "per_sample.csv").is_file())
        self.assertIn("local_timeout", (out / "failures.csv").read_text())


if __name__ == "__main__":
    unittest.main()
