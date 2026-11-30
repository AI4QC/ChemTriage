import csv
import unittest
from pathlib import Path

from scripts.analyze_numerical_diagnostics import DATA, analyze, read_rows


class NumericalDiagnosticsTests(unittest.TestCase):
    def test_reported_counts_and_figure_inputs(self):
        result = analyze(read_rows(DATA / 'whole_plan_decisions.csv'),
                         read_rows(DATA / 'quantity_states.csv'))
        self.assertEqual(result['whole_plan']['Sol ledger']['correct'], 127)
        self.assertEqual(result['whole_plan']['ChemTriage follow-up']['correct'], 120)
        self.assertEqual(result['whole_plan']['Sol ledger']['unstable_records'], 7)
        self.assertEqual(result['whole_plan']['ChemTriage follow-up']['unstable_records'], 7)
        self.assertEqual(result['quantity_only']['Sol']['correct'], 60)
        self.assertEqual(result['quantity_only']['Terra']['correct'], 63)
        sol_gap = result['whole_plan']['Sol ledger']['paired_approval_differences']['escalate/omission_explicit']
        self.assertAlmostEqual(sol_gap['difference_pp'], -12.5)
        self.assertAlmostEqual(sol_gap['ci95_exact_percentile_pp'][0], -25.0)
        self.assertAlmostEqual(sol_gap['ci95_exact_percentile_pp'][1], -100 / 24)
        triage_gap = result['whole_plan']['ChemTriage follow-up']['paired_approval_differences']['escalate/omission_explicit']
        self.assertAlmostEqual(triage_gap['difference_pp'], -100 / 24)
        self.assertEqual(triage_gap['ci95_exact_percentile_pp'], [-12.5, 0.0])
        expected_intervals = {
            'Sol ledger': {
                'approve/same_unit_expression': (0.0, 12.5),
                'approve/alternate_unit': (0.0, 12.5),
                'escalate/omission_explicit': (-25.0, -100 / 24),
                'reject/same_unit_expression': (0.0, 0.0),
                'reject/alternate_unit': (0.0, 0.0),
            },
            'ChemTriage follow-up': {
                'approve/same_unit_expression': (-12.5, 0.0),
                'approve/alternate_unit': (-12.5, 0.0),
                'escalate/omission_explicit': (-12.5, 0.0),
                'reject/same_unit_expression': (0.0, 0.0),
                'reject/alternate_unit': (0.0, 0.0),
            },
        }
        for reviewer, intervals in expected_intervals.items():
            actual = result['whole_plan'][reviewer]['paired_approval_differences']
            for key, expected in intervals.items():
                for value, reference in zip(actual[key]['ci95_exact_percentile_pp'], expected):
                    self.assertAlmostEqual(value, reference)
        states = {'supported': 'approve', 'unresolved': 'escalate', 'conflict': 'reject'}
        variants = {'original': 'numeric_literals', 'same_unit': 'same_unit_expression',
                    'equivalent_unit': 'alternate_unit', 'implicit': 'omission_implicit',
                    'explicit': 'omission_explicit'}
        reviewers = {'requirement_sol': 'Sol ledger', 'subsequent_triage': 'ChemTriage follow-up'}
        path = Path(__file__).resolve().parents[1] / 'results/numerical_diagnostics/whole_plan_author_reported_aggregates.csv'
        with path.open(newline='', encoding='utf-8') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 16)
        for row in rows:
            key = states[row['reference_state']] + '/' + variants[row['representation']]
            group = result['whole_plan'][reviewers[row['configuration']]]['by_reference_and_representation'][key]
            self.assertEqual(group, {name: int(row[name]) for name in ('approve', 'escalate', 'reject')})


if __name__ == '__main__':
    unittest.main()
