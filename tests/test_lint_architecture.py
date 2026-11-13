"""One passing and one failing fixture per rule of scripts/lint_architecture.py."""

from pathlib import Path
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import lint_architecture

FACADE = """
class Facade:
    @classmethod
    def from_ports(cls) -> 'Facade':
        return cls()
"""
FROZEN = """
from dataclasses import dataclass

@dataclass(frozen=True)
class Value:
    x: int
"""


class LintArchitectureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.modules = Path(self.temp.name)
        self.write('facade.py', FACADE)
        self.write('__init__.py', '')

    def write(self, relative: str, source: str) -> None:
        path = self.modules / 'thing' / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source), encoding='utf-8')

    def problems(self) -> list[str]:
        return lint_architecture.check(self.modules)

    def assert_one(self, fragment: str) -> None:
        problems = self.problems()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(fragment, problems[0])

    def test_clean_module_passes(self) -> None:
        self.write('domain/model.py', FROZEN)
        self.write('application/dtos.py', FROZEN)
        self.assertEqual(self.problems(), [])

    def test_a_root_holds_only_allowed_entries(self) -> None:
        self.write('helpers.py', '')
        self.assert_one('helpers.py:1: module root may hold only')

    def test_a_allowed_root_entries_pass(self) -> None:
        self.write('domain/__init__.py', '')
        self.write('application/__init__.py', '')
        self.assertEqual(self.problems(), [])

    def test_b_domain_dataclass_must_be_frozen(self) -> None:
        self.write('domain/model.py', '@dataclass\nclass Value:\n    x: int\n')
        self.assert_one('domain/model.py:2: dataclass Value must be frozen=True')

    def test_b_frozen_false_is_a_violation(self) -> None:
        self.write('application/dtos.py', '@dataclass(frozen=False)\nclass Dto:\n    x: int\n')
        self.assert_one('application/dtos.py:2: dataclass Dto must be frozen=True')

    def test_b_other_application_files_may_use_plain_dataclasses(self) -> None:
        self.write('application/use_cases.py', '@dataclass\nclass Local:\n    x: int\n')
        self.assertEqual(self.problems(), [])

    def test_c_facade_needs_from_ports_classmethod(self) -> None:
        self.write('facade.py', 'class Facade:\n    def from_ports(self) -> None: ...\n')
        self.assert_one('facade.py:1: facade.py must define a class with a from_ports classmethod')

    def test_c_missing_facade_is_a_violation(self) -> None:
        (self.modules / 'thing' / 'facade.py').unlink()
        self.assert_one('module has no facade.py')

    def test_d_typing_any_is_a_violation(self) -> None:
        self.write('domain/model.py', 'from typing import Any\n\nvalue: Any = 1\n')
        problems = self.problems()
        self.assertEqual(len(problems), 2, problems)
        self.assertIn('model.py:1: do not import Any from typing', problems[0])
        self.assertIn('model.py:3: do not use Any', problems[1])

    def test_d_qualified_cast_is_a_violation(self) -> None:
        self.write('application/use_cases.py', 'import typing\n\nvalue = typing.cast(int, 1)\n')
        self.assert_one('use_cases.py:3: do not use typing.cast')

    def test_d_type_ignore_is_a_violation(self) -> None:
        self.write('application/use_cases.py', 'value: int = "x"  # type: ignore[assignment]\n')
        self.assert_one('use_cases.py:1: do not use # type: ignore')

    def test_d_clean_typing_imports_pass(self) -> None:
        self.write('application/ports.py', 'from typing import Protocol\n\n\nclass Port(Protocol): ...\n')
        self.assertEqual(self.problems(), [])


if __name__ == '__main__':
    unittest.main()
