"""Derived concept definitions and their JSON documents (docs/adr/0014-derived-concepts.md, docs/design/phase5.md
§5)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from typing import assert_never

from .documents import PredicateDocumentError, predicate_document, predicate_from, value_document, value_from
from .tree import Predicate, Value


@dataclass(frozen=True)
class Formula:
    expression: Value


@dataclass(frozen=True)
class Flag:
    predicate: Predicate


@dataclass(frozen=True)
class Group:
    key: str
    label: str | None
    states: tuple[str, ...]


@dataclass(frozen=True)
class Recode:
    concept: str
    groups: tuple[Group, ...]
    drop: tuple[str, ...]


@dataclass(frozen=True)
class Bin:
    key: str
    label: str | None
    minimum: float | None
    maximum: float | None
    upper_inclusive: bool


@dataclass(frozen=True)
class Bins:
    concept: str
    bins: tuple[Bin, ...]


type Definition = Formula | Flag | Recode | Bins

FIELDS = {
    'formula': ('kind', 'expression'),
    'flag': ('kind', 'predicate'),
    'recode': ('kind', 'concept', 'groups', 'drop'),
    'bins': ('kind', 'concept', 'bins'),
}


def definition_to_document(definition: Definition) -> str:
    """Compact JSON with each kind's keys in a fixed order."""
    return json.dumps(_document(definition), separators=(',', ':'))


def definition_from_document(text: str) -> Definition:
    """Raises `PredicateDocumentError` when `text` is not a definition document."""
    try:
        parsed: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise PredicateDocumentError(f'not JSON: {error}') from error
    return _definition(parsed)


def _document(definition: Definition) -> dict[str, object]:
    match definition:
        case Formula(expression):
            return {'kind': 'formula', 'expression': value_document(expression)}
        case Flag(predicate):
            return {'kind': 'flag', 'predicate': predicate_document(predicate)}
        case Recode(concept, groups, drop):
            return {
                'kind': 'recode',
                'concept': concept,
                'groups': [{'key': group.key, 'label': group.label, 'states': list(group.states)} for group in groups],
                'drop': list(drop),
            }
        case Bins(concept, bins):
            return {
                'kind': 'bins',
                'concept': concept,
                'bins': [
                    {
                        'key': item.key,
                        'label': item.label,
                        'minimum': item.minimum,
                        'maximum': item.maximum,
                        'upperInclusive': item.upper_inclusive,
                    }
                    for item in bins
                ],
            }
        case _:
            assert_never(definition)


def _definition(value: object) -> Definition:
    node = _fields(value, FIELDS, 'definition')
    kind = node['kind']
    if kind == 'formula':
        return Formula(value_from(node['expression']))
    if kind == 'flag':
        return Flag(predicate_from(node['predicate']))
    concept = node['concept']
    if not isinstance(concept, str):
        raise PredicateDocumentError(f"a {kind!r} definition's 'concept' must be a string")
    if kind == 'recode':
        groups = tuple(
            Group(_string(item, 'key'), _label(item), _strings(item, 'states'))
            for item in _list(node, 'groups', ('key', 'label', 'states'))
        )
        return Recode(concept, groups, _strings(node, 'drop'))
    bins = tuple(
        Bin(
            _string(item, 'key'),
            _label(item),
            _bound(item, 'minimum'),
            _bound(item, 'maximum'),
            _flag(item, 'upperInclusive'),
        )
        for item in _list(node, 'bins', ('key', 'label', 'minimum', 'maximum', 'upperInclusive'))
    )
    return Bins(concept, bins)


def _fields(value: object, fields: Mapping[str, tuple[str, ...]], what: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise PredicateDocumentError(f'expected a {what} object, got {value!r}')
    node: Mapping[str, object] = value
    kind = node.get('kind')
    if not isinstance(kind, str) or kind not in fields:
        raise PredicateDocumentError(f'unknown {what} kind {kind!r}')
    if set(node) != set(fields[kind]):
        raise PredicateDocumentError(f'a {kind!r} {what} needs exactly the fields {", ".join(fields[kind])}')
    return node


def _list(node: Mapping[str, object], field: str, keys: tuple[str, ...]) -> tuple[Mapping[str, object], ...]:
    items = node[field]
    if not isinstance(items, list) or not all(isinstance(item, dict) and set(item) == set(keys) for item in items):
        raise PredicateDocumentError(f"a definition's {field!r} must be a list of objects with {', '.join(keys)}")
    return tuple(items)


def _string(node: Mapping[str, object], field: str) -> str:
    text = node[field]
    if not isinstance(text, str):
        raise PredicateDocumentError(f'{field!r} must be a string')
    return text


def _label(node: Mapping[str, object]) -> str | None:
    label = node['label']
    if label is not None and not isinstance(label, str):
        raise PredicateDocumentError("'label' must be a string or null")
    return label


def _strings(node: Mapping[str, object], field: str) -> tuple[str, ...]:
    items = node[field]
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise PredicateDocumentError(f'{field!r} must be a list of strings')
    return tuple(str(item) for item in items)


def _bound(node: Mapping[str, object], field: str) -> float | None:
    bound = node[field]
    if bound is None:
        return None
    if isinstance(bound, bool) or not isinstance(bound, int | float):
        raise PredicateDocumentError(f'{field!r} must be a number or null')
    return float(bound)


def _flag(node: Mapping[str, object], field: str) -> bool:
    flag = node[field]
    if not isinstance(flag, bool):
        raise PredicateDocumentError(f'{field!r} must be true or false')
    return flag
