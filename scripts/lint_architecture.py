"""Check the architecture rules that import-linter cannot express (docs/ARCHITECTURE.md).

Run over explorer/modules/*: uv run python scripts/lint_architecture.py [modules_dir]
Prints one `file:line: message` per violation and exits 1 if there are any.
"""

import ast
from collections.abc import Iterator
from pathlib import Path
import re
import sys
import tokenize

ROOT_ENTRIES = {'__init__.py', 'facade.py', 'domain', 'application'}
TYPE_IGNORE = re.compile(r'#\s*type:\s*ignore')
FORBIDDEN_TYPING_NAMES = {'Any', 'cast'}


def module_dirs(modules_dir: Path) -> list[Path]:
    return sorted(path for path in modules_dir.iterdir() if path.is_dir() and path.name != '__pycache__')


def parse(path: Path, problems: list[str]) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    except SyntaxError as error:
        problems.append(f'{path}:{error.lineno or 1}: cannot parse: {error.msg}')
        return None


def check_root_entries(module: Path) -> list[str]:
    return [
        f'{module / entry.name}:1: module root may hold only __init__.py, facade.py, domain/, application/'
        for entry in sorted(module.iterdir())
        if entry.name not in ROOT_ENTRIES and entry.name != '__pycache__'
    ]


def is_dataclass_decorator(node: ast.expr) -> bool:
    target = node.func if isinstance(node, ast.Call) else node
    if isinstance(target, ast.Attribute):
        return target.attr == 'dataclass'
    return isinstance(target, ast.Name) and target.id == 'dataclass'


def is_frozen(node: ast.expr) -> bool:
    if not isinstance(node, ast.Call):
        return False
    return any(
        keyword.arg == 'frozen' and isinstance(keyword.value, ast.Constant) and keyword.value.value is True
        for keyword in node.keywords
    )


def check_frozen_dataclasses(path: Path, tree: ast.Module) -> list[str]:
    return [
        f'{path}:{node.lineno}: dataclass {node.name} must be frozen=True'
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
        for decorator in node.decorator_list
        if is_dataclass_decorator(decorator) and not is_frozen(decorator)
    ]


def frozen_dataclass_files(module: Path) -> Iterator[Path]:
    yield from sorted((module / 'domain').rglob('*.py'))
    dtos = module / 'application' / 'dtos.py'
    if dtos.is_file():
        yield dtos


def has_from_ports_classmethod(tree: ast.Module) -> bool:
    return any(
        isinstance(method, ast.FunctionDef)
        and method.name == 'from_ports'
        and any(
            isinstance(decorator, ast.Name) and decorator.id == 'classmethod' for decorator in method.decorator_list
        )
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        for method in node.body
    )


def check_facade(module: Path, problems: list[str]) -> None:
    facade = module / 'facade.py'
    if not facade.is_file():
        problems.append(f'{facade}:1: module has no facade.py')
        return
    tree = parse(facade, problems)
    if tree is not None and not has_from_ports_classmethod(tree):
        problems.append(f'{facade}:1: facade.py must define a class with a from_ports classmethod')


def check_no_escape_hatches(path: Path, tree: ast.Module) -> list[str]:
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in {'typing', 'typing_extensions'}:
            problems.extend(
                f'{path}:{node.lineno}: do not import {alias.name} from {node.module}'
                for alias in node.names
                if alias.name in FORBIDDEN_TYPING_NAMES
            )
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_TYPING_NAMES:
            problems.append(f'{path}:{node.lineno}: do not use {node.id}')
        elif (
            isinstance(node, ast.Attribute)
            and node.attr in FORBIDDEN_TYPING_NAMES
            and isinstance(node.value, ast.Name)
            and node.value.id in {'typing', 'typing_extensions'}
        ):
            problems.append(f'{path}:{node.lineno}: do not use {node.value.id}.{node.attr}')
    with path.open('rb') as handle:
        problems.extend(
            f'{path}:{token.start[0]}: do not use # type: ignore'
            for token in tokenize.tokenize(handle.readline)
            if token.type == tokenize.COMMENT and TYPE_IGNORE.search(token.string)
        )
    return problems


def check(modules_dir: Path) -> list[str]:
    problems: list[str] = []
    for module in module_dirs(modules_dir):
        problems.extend(check_root_entries(module))
        check_facade(module, problems)
        for path in frozen_dataclass_files(module):
            tree = parse(path, problems)
            if tree is not None:
                problems.extend(check_frozen_dataclasses(path, tree))
        for path in sorted(module.rglob('*.py')):
            tree = parse(path, problems)
            if tree is not None:
                problems.extend(check_no_escape_hatches(path, tree))
    return sorted(set(problems))


def main(argv: list[str]) -> int:
    modules_dir = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / 'explorer' / 'modules'
    problems = check(modules_dir)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
