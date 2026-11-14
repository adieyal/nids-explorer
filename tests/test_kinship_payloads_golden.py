"""The household family payloads stay byte-equal to the ones recorded on `main` before the kinship move
(docs/design/phase6.md §7.2). Regenerate only for a deliberate payload change:
`uv run python -m scripts.capture_family_payloads_golden`."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from scripts.capture_family_payloads_golden import JSON, OUTPUT, digest, payload


class FamilyPayloadsGoldenTests(unittest.TestCase):
    def test_payloads_are_byte_equal_to_main(self) -> None:
        cases = json.loads(OUTPUT.read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            client = create_app(Path(directory) / 'cohorts.sqlite').test_client()
            for case in cases:
                with self.subTest(url=case['url']):
                    response = client.get(case['url'], headers=JSON)
                    self.assertEqual(response.status_code, 200)
                    actual = digest(payload(response.get_data(as_text=True), case['kind']))
                    self.assertEqual(actual, {'length': case['length'], 'sha256': case['sha256']})


if __name__ == '__main__':
    unittest.main()
