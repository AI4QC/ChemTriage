import json
import unittest
from pathlib import Path

from scripts.study_paths import resolve_study_path


ROOT = Path(__file__).resolve().parents[1]


class StudyPathTests(unittest.TestCase):
    def test_historical_categories_and_unrelated_paths(self):
        root = Path('/example/project')
        cases = {
            'ideas/meor_h3_publication_prereg_20260831.json':
                'data/protocols/meor_h3_publication_prereg_20260831.json',
            'ideas/meor_h3_publication_source_bound_postbuild_review_20260830.csv':
                'data/review/benchmark/meor_h3_publication_source_bound_postbuild_review_20260830.csv',
            'ideas/human_review_targeted_20260928/answers.csv':
                'data/review/targeted/answers.csv',
            'ideas/provider_failures/example.json':
                'data/review/provider_failures/example.json',
            'data/example.json': 'data/example.json',
        }
        for old, new in cases.items():
            with self.subTest(old=old):
                self.assertEqual(resolve_study_path(old, root), root / new)
        self.assertEqual(resolve_study_path('/elsewhere/input.json', root), Path('/elsewhere/input.json'))

    def test_frozen_dataset_paths_resolve(self):
        lock = ROOT / 'data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/dataset_lock.json'
        payload = json.loads(lock.read_text(encoding='utf-8'))
        paths = [record['path'] for record in payload['files'].values()
                 if record.get('path', '').startswith('ideas/')]
        self.assertEqual(len(paths), 4)
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(resolve_study_path(path, ROOT).is_file())


if __name__ == '__main__':
    unittest.main()
