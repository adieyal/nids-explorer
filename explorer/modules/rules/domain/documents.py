"""The JSON document a stored predicate is kept as (docs/adr/0008-compound-predicates-url-and-storage.md).

The shape is the shared fixture's (`tests/fixtures/filter_syntax_cases.json`): a `kind` and camelCase fields, with
`at` either `"view"` or a wave number. New kinds are additive, so there is no version wrapper.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import assert_never

from .predicates import And, FixedWave, InRange, InStates, IsMissing, Not, Or, Predicate, ViewWave, WaveRef

type Document = dict[str, object]

FIELDS = {
    'and': ('kind', 'children'),
    'or': ('kind', 'children'),
    'not': ('kind', 'child'),
    'in': ('kind', 'concept', 'states', 'at'),
    'range': ('kind', 'concept', 'minimum', 'maximum', 'upperInclusive', 'at'),
    'missing': ('kind', 'concept', 'reasons', 'at'),
}


class PredicateDocumentError(ValueError):
    """Text that is not a predicate document: malformed JSON, an unknown kind, or a missing, unknown or mistyped
    field."""


def to_document(predicate: Predicate) -> str:
    """Compact JSON with each kind's keys in a fixed order."""
    return json.dumps(_document(predicate), separators=(',', ':'))


def from_document(text: str) -> Predicate:
    try:
        parsed: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise PredicateDocumentError(f'not JSON: {error}') from error
    return _predicate(parsed)


def _document(predicate: Predicate) -> Document:
    match predicate:
        case And(children):
            return {'kind': 'and', 'children': [_document(child) for child in children]}
        case Or(children):
            return {'kind': 'or', 'children': [_document(child) for child in children]}
        case Not(child):
            return {'kind': 'not', 'child': _document(child)}
        case InStates(concept, states, at):
            return {'kind': 'in', 'concept': concept, 'states': list(states), 'at': _at(at)}
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            return {
                'kind': 'range',
                'concept': concept,
                'minimum': minimum,
                'maximum': maximum,
                'upperInclusive': upper_inclusive,
                'at': _at(at),
            }
        case IsMissing(concept, reasons, at):
            return {'kind': 'missing', 'concept': concept, 'reasons': list(reasons), 'at': _at(at)}
        case _:
            assert_never(predicate)


def _at(at: WaveRef) -> str | int:
    match at:
        case ViewWave():
            return 'view'
        case FixedWave(number):
            return number
        case _:
            assert_never(at)


def _predicate(value: object) -> Predicate:
    if not isinstance(value, dict):
        raise PredicateDocumentError(f'expected a predicate object, got {value!r}')
    node: Mapping[str, object] = value
    kind = node.get('kind')
    if not isinstance(kind, str) or kind not in FIELDS:
        raise PredicateDocumentError(f'unknown predicate kind {kind!r}')
    fields = FIELDS[kind]
    for field in fields:
        if field not in node:
            raise PredicateDocumentError(f'a {kind!r} predicate needs {field!r}')
    unknown = sorted(str(key) for key in node if key not in fields)
    if unknown:
        raise PredicateDocumentError(f'a {kind!r} predicate has no field {unknown[0]!r}')
    match kind:
        case 'and':
            return And(_children(node, kind))
        case 'or':
            return Or(_children(node, kind))
        case 'not':
            return Not(_predicate(node['child']))
        case 'in':
            return InStates(_concept(node, kind), _keys(node, 'states', kind), _wave(node, kind))
        case 'range':
            upper_inclusive = node['upperInclusive']
            if not isinstance(upper_inclusive, bool):
                raise PredicateDocumentError("a 'range' predicate's 'upperInclusive' must be true or false")
            return InRange(
                _concept(node, kind),
                _bound(node, 'minimum'),
                _bound(node, 'maximum'),
                upper_inclusive,
                _wave(node, kind),
            )
        case _:
            return IsMissing(_concept(node, kind), _keys(node, 'reasons', kind), _wave(node, kind))


def _children(node: Mapping[str, object], kind: str) -> tuple[Predicate, ...]:
    children = node['children']
    if not isinstance(children, list):
        raise PredicateDocumentError(f"a {kind!r} predicate's 'children' must be a list")
    return tuple(_predicate(child) for child in children)


def _concept(node: Mapping[str, object], kind: str) -> str:
    concept = node['concept']
    if not isinstance(concept, str):
        raise PredicateDocumentError(f"a {kind!r} predicate's 'concept' must be a string")
    return concept


def _keys(node: Mapping[str, object], field: str, kind: str) -> tuple[str, ...]:
    keys = node[field]
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise PredicateDocumentError(f"a {kind!r} predicate's {field!r} must be a list of strings")
    return tuple(str(key) for key in keys)


def _bound(node: Mapping[str, object], field: str) -> float | None:
    bound = node[field]
    if bound is None:
        return None
    if isinstance(bound, bool) or not isinstance(bound, int | float):
        raise PredicateDocumentError(f"a 'range' predicate's {field!r} must be a number or null")
    return float(bound)


def _wave(node: Mapping[str, object], kind: str) -> WaveRef:
    at = node['at']
    if at == 'view':
        return ViewWave()
    if isinstance(at, bool) or not isinstance(at, int):
        raise PredicateDocumentError(f"a {kind!r} predicate's 'at' must be \"view\" or a wave number")
    return FixedWave(at)
