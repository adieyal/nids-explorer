"""The `c=` chart codec on the cases shared with `frontend/features/charts/params.test.ts`."""

import json
from pathlib import Path
import unittest

from explorer.modules.views import ChartSpec, format_chart, parse_chart

CASES = json.loads((Path(__file__).parent / 'fixtures/chart_syntax_cases.json').read_text())


class SharedChartCases(unittest.TestCase):
    def test_valid(self) -> None:
        for case in CASES['valid']:
            with self.subTest(text=case['text']):
                spec = parse_chart(case['text'])
                self.assertEqual(spec, ChartSpec(case['concept'], case['by'], case['waves'], case['pct']))
                assert spec is not None
                self.assertEqual(format_chart(spec), case['text'])

    def test_invalid(self) -> None:
        for text in CASES['invalid']:
            with self.subTest(text=text):
                self.assertIsNone(parse_chart(text))


if __name__ == '__main__':
    unittest.main()
