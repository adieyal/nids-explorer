"""The JSON document a stored predicate is kept as (docs/adr/0008-compound-predicates-url-and-storage.md,
docs/design/phase5.md §2.5).

The shape is the shared fixtures' (`tests/fixtures/filter_syntax_cases.json` and
`tests/fixtures/rule_language_cases.json`): a `kind` and camelCase fields. `at` is `"view"`, a wave number,
`{"var": name}`, `"first"`, `"last"` or `"previous"`; a constraint term is `"view"`, a wave number or `{"var": name}`;
a household wave is `"view"`, a wave number, `{"var": name}` or `"previous"`. Value nodes share the `kind` namespace
with predicates, and a kind in the wrong position is an error. New kinds and fields are additive, so there is no
version wrapper: `of` (docs/design/phase6.md §2.7) is written last and only when set.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import assert_never

from .tree import (
    Aggregate,
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    Function,
    HouseholdAt,
    HouseholdWave,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    Observed,
    ObservedWave,
    Operator,
    Or,
    Order,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    Value,
    ViewWave,
    WaveOrder,
    WaveRef,
    WaveTerm,
    WaveVar,
)

type Document = dict[str, object]

PREDICATE_FIELDS = {
    'and': ('kind', 'children'),
    'or': ('kind', 'children'),
    'not': ('kind', 'child'),
    'in': ('kind', 'concept', 'states', 'at'),
    'range': ('kind', 'concept', 'minimum', 'maximum', 'upperInclusive', 'at'),
    'missing': ('kind', 'concept', 'reasons', 'at'),
    'exists': ('kind', 'variables', 'constraints', 'body'),
    'every': ('kind', 'variables', 'constraints', 'body'),
    'compare': ('kind', 'left', 'relation', 'right'),
    'moved': ('kind', 'first', 'second'),
}
VALUE_FIELDS = {
    'reading': ('kind', 'concept', 'at'),
    'number': ('kind', 'value'),
    'arithmetic': ('kind', 'operator', 'left', 'right'),
    'call': ('kind', 'function', 'arguments'),
    'members': ('kind', 'aggregate', 'where', 'of'),
    'overlap': ('kind', 'first', 'second'),
}
OPTIONAL_FIELDS = {'in': ('of',), 'range': ('of',), 'missing': ('of',), 'reading': ('of',)}


class PredicateDocumentError(ValueError):
    """Text that is not a predicate document: malformed JSON, an unknown kind, or a missing, unknown or mistyped
    field."""


def to_document(predicate: Predicate) -> str:
    """Compact JSON with each kind's keys in a fixed order."""
    return json.dumps(predicate_document(predicate), separators=(',', ':'))


def from_document(text: str) -> Predicate:
    return predicate_from(_loads(text))


def predicate_document(predicate: Predicate) -> Document:
    match predicate:
        case And(children):
            return {'kind': 'and', 'children': [predicate_document(child) for child in children]}
        case Or(children):
            return {'kind': 'or', 'children': [predicate_document(child) for child in children]}
        case Not(child):
            return {'kind': 'not', 'child': predicate_document(child)}
        case InStates(concept, states, at, of=of):
            return _of({'kind': 'in', 'concept': concept, 'states': list(states), 'at': _at(at)}, of)
        case InRange(concept, minimum, maximum, upper_inclusive, at, of=of):
            document: Document = {
                'kind': 'range',
                'concept': concept,
                'minimum': minimum,
                'maximum': maximum,
                'upperInclusive': upper_inclusive,
                'at': _at(at),
            }
            return _of(document, of)
        case IsMissing(concept, reasons, at, of=of):
            return _of({'kind': 'missing', 'concept': concept, 'reasons': list(reasons), 'at': _at(at)}, of)
        case Exists(variables, constraints, body) | Every(variables, constraints, body):
            return {
                'kind': 'exists' if isinstance(predicate, Exists) else 'every',
                'variables': list(variables),
                'constraints': [
                    {'left': _term(item.left), 'order': item.order.value, 'right': _term(item.right)}
                    for item in constraints
                ],
                'body': predicate_document(body),
            }
        case Compare(left, relation, right):
            return {
                'kind': 'compare',
                'left': value_document(left),
                'relation': relation.value,
                'right': value_document(right),
            }
        case Moved(first, second):
            return {'kind': 'moved', 'first': _household_wave(first), 'second': _household_wave(second)}
        case _:
            assert_never(predicate)


def value_document(value: Value) -> Document:
    match value:
        case Reading(concept, at, of=of):
            return _of({'kind': 'reading', 'concept': concept, 'at': _at(at)}, of)
        case Number(number):
            return {'kind': 'number', 'value': number}
        case Arithmetic(operator, left, right):
            return {
                'kind': 'arithmetic',
                'operator': operator.value,
                'left': value_document(left),
                'right': value_document(right),
            }
        case Call(function, arguments):
            return {
                'kind': 'call',
                'function': function.value,
                'arguments': [value_document(argument) for argument in arguments],
            }
        case Members(aggregate, where, of):
            return {
                'kind': 'members',
                'aggregate': aggregate.value,
                'where': None if where is None else predicate_document(where),
                'of': None if of is None else value_document(of),
            }
        case Overlap(first, second):
            return {
                'kind': 'overlap',
                'first': {'at': _household_wave(first.at)},
                'second': {'at': _household_wave(second.at)},
            }
        case _:
            assert_never(value)


def _of(document: Document, of: Relative | None) -> Document:
    return document if of is None else {**document, 'of': of.value}


def _at(at: WaveRef) -> object:
    match at:
        case ObservedWave(which):
            return which.value
        case ViewWave() | FixedWave() | WaveVar() | PreviousWave():
            return _household_wave(at)
        case _:
            assert_never(at)


def _household_wave(at: HouseholdWave) -> object:
    match at:
        case PreviousWave():
            return 'previous'
        case ViewWave() | FixedWave() | WaveVar():
            return _term(at)
        case _:
            assert_never(at)


def _term(term: WaveTerm) -> object:
    match term:
        case ViewWave():
            return 'view'
        case FixedWave(number):
            return number
        case WaveVar(name):
            return {'var': name}
        case _:
            assert_never(term)


def _loads(text: str) -> object:
    try:
        parsed: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise PredicateDocumentError(f'not JSON: {error}') from error
    return parsed


def _node(value: object, fields: Mapping[str, tuple[str, ...]], what: str) -> tuple[str, Mapping[str, object]]:
    """The kind of a document node and the node, checked to hold exactly that kind's fields."""
    if not isinstance(value, dict):
        raise PredicateDocumentError(f'expected a {what} object, got {value!r}')
    node: Mapping[str, object] = value
    kind = node.get('kind')
    if not isinstance(kind, str) or kind not in fields:
        if isinstance(kind, str) and kind in (VALUE_FIELDS if fields is PREDICATE_FIELDS else PREDICATE_FIELDS):
            raise PredicateDocumentError(f'expected a {what}, found a {kind!r} node')
        raise PredicateDocumentError(f'unknown {what} kind {kind!r}')
    for field in fields[kind]:
        if field not in node:
            raise PredicateDocumentError(f'a {kind!r} {what} needs {field!r}')
    known = fields[kind] + OPTIONAL_FIELDS.get(kind, ())
    unknown = sorted(str(key) for key in node if key not in known)
    if unknown:
        raise PredicateDocumentError(f'a {kind!r} {what} has no field {unknown[0]!r}')
    return kind, node


def predicate_from(value: object) -> Predicate:
    kind, node = _node(value, PREDICATE_FIELDS, 'predicate')
    match kind:
        case 'and':
            return And(_children(node, kind))
        case 'or':
            return Or(_children(node, kind))
        case 'not':
            return Not(predicate_from(node['child']))
        case 'in':
            return InStates(
                _text(node, 'concept', kind),
                _keys(node, 'states', kind),
                _wave(node['at'], kind),
                of=_relative(node, kind),
            )
        case 'range':
            upper_inclusive = node['upperInclusive']
            if not isinstance(upper_inclusive, bool):
                raise PredicateDocumentError("a 'range' predicate's 'upperInclusive' must be true or false")
            return InRange(
                _text(node, 'concept', kind),
                _bound(node, 'minimum'),
                _bound(node, 'maximum'),
                upper_inclusive,
                _wave(node['at'], kind),
                of=_relative(node, kind),
            )
        case 'missing':
            return IsMissing(
                _text(node, 'concept', kind),
                _keys(node, 'reasons', kind),
                _wave(node['at'], kind),
                of=_relative(node, kind),
            )
        case 'exists':
            return Exists(_keys(node, 'variables', kind), _constraints(node, kind), predicate_from(node['body']))
        case 'every':
            return Every(_keys(node, 'variables', kind), _constraints(node, kind), predicate_from(node['body']))
        case 'moved':
            return Moved(_household_wave_from(node['first'], kind), _household_wave_from(node['second'], kind))
        case _:
            return Compare(
                value_from(node['left']),
                _choice(Relation, node, 'relation', kind),
                value_from(node['right']),
            )


def value_from(value: object) -> Value:
    kind, node = _node(value, VALUE_FIELDS, 'value')
    match kind:
        case 'reading':
            return Reading(_text(node, 'concept', kind), _wave(node['at'], kind), of=_relative(node, kind))
        case 'number':
            number = node['value']
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise PredicateDocumentError("a 'number' value's 'value' must be a number")
            return Number(float(number))
        case 'arithmetic':
            return Arithmetic(
                _choice(Operator, node, 'operator', kind), value_from(node['left']), value_from(node['right'])
            )
        case 'call':
            arguments = node['arguments']
            if not isinstance(arguments, list):
                raise PredicateDocumentError("a 'call' value's 'arguments' must be a list")
            return Call(_choice(Function, node, 'function', kind), tuple(value_from(item) for item in arguments))
        case 'overlap':
            return Overlap(_household_from(node['first'], kind), _household_from(node['second'], kind))
        case _:
            where = node['where']
            of = node['of']
            return Members(
                _choice(Aggregate, node, 'aggregate', kind),
                None if where is None else predicate_from(where),
                None if of is None else value_from(of),
            )


def _what(kind: str) -> str:
    return 'predicate' if kind in PREDICATE_FIELDS else 'value'


def _children(node: Mapping[str, object], kind: str) -> tuple[Predicate, ...]:
    children = node['children']
    if not isinstance(children, list):
        raise PredicateDocumentError(f"a {kind!r} predicate's 'children' must be a list")
    return tuple(predicate_from(child) for child in children)


def _text(node: Mapping[str, object], field: str, kind: str) -> str:
    text = node[field]
    if not isinstance(text, str):
        raise PredicateDocumentError(f"a {kind!r} {_what(kind)}'s {field!r} must be a string")
    return text


def _keys(node: Mapping[str, object], field: str, kind: str) -> tuple[str, ...]:
    keys = node[field]
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise PredicateDocumentError(f"a {kind!r} predicate's {field!r} must be a list of strings")
    return tuple(str(key) for key in keys)


def _choice[E: (Relation, Operator, Function, Aggregate, Order)](
    choices: type[E], node: Mapping[str, object], field: str, kind: str
) -> E:
    written = node[field]
    for choice in choices:
        if written == choice.value:
            return choice
    listed = ', '.join(choice.value for choice in choices)
    raise PredicateDocumentError(f"a {kind!r} {_what(kind)}'s {field!r} must be one of {listed}")


def _bound(node: Mapping[str, object], field: str) -> float | None:
    bound = node[field]
    if bound is None:
        return None
    if isinstance(bound, bool) or not isinstance(bound, int | float):
        raise PredicateDocumentError(f"a 'range' predicate's {field!r} must be a number or null")
    return float(bound)


def _constraints(node: Mapping[str, object], kind: str) -> tuple[WaveOrder, ...]:
    written = node['constraints']
    if not isinstance(written, list):
        raise PredicateDocumentError(f"a {kind!r} predicate's 'constraints' must be a list")
    constraints: list[WaveOrder] = []
    for item in written:
        if not isinstance(item, dict) or set(item) != {'left', 'order', 'right'}:
            raise PredicateDocumentError(f"a {kind!r} constraint needs exactly 'left', 'order' and 'right'")
        constraint: Mapping[str, object] = item
        constraints.append(
            WaveOrder(
                _wave_term(constraint['left'], kind),
                _choice(Order, constraint, 'order', kind),
                _wave_term(constraint['right'], kind),
            )
        )
    return tuple(constraints)


def _relative(node: Mapping[str, object], kind: str) -> Relative | None:
    if 'of' not in node:
        return None
    written = node['of']
    for relative in Relative:
        if written == relative.value:
            return relative
    listed = ', '.join(relative.value for relative in Relative)
    raise PredicateDocumentError(f"a {kind!r} {_what(kind)}'s 'of' must be one of {listed}")


def _wave(at: object, kind: str) -> WaveRef:
    for which in Observed:
        if at == which.value:
            return ObservedWave(which)
    if at == 'previous':
        return PreviousWave()
    try:
        return _wave_term(at, kind)
    except PredicateDocumentError:
        raise PredicateDocumentError(
            f'a {kind!r} {_what(kind)}\'s \'at\' must be "view", a wave number, {{"var": name}}, "first", "last" or '
            '"previous"'
        ) from None


def _household_from(value: object, kind: str) -> HouseholdAt:
    if not isinstance(value, dict) or set(value) != {'at'}:
        raise PredicateDocumentError(f"an {kind!r} value's households need exactly 'at'")
    return HouseholdAt(_household_wave_from(value['at'], kind))


def _household_wave_from(at: object, kind: str) -> HouseholdWave:
    if at == 'previous':
        return PreviousWave()
    try:
        return _wave_term(at, kind)
    except PredicateDocumentError:
        raise PredicateDocumentError(
            f'a {kind!r} household wave must be "view", a wave number, {{"var": name}} or "previous"'
        ) from None


def _wave_term(term: object, kind: str) -> WaveTerm:
    if term == 'view':
        return ViewWave()
    if isinstance(term, int) and not isinstance(term, bool):
        return FixedWave(term)
    if isinstance(term, dict) and set(term) == {'var'}:
        name = term['var']
        if isinstance(name, str):
            return WaveVar(name)
    raise PredicateDocumentError(f'a {kind!r} wave term must be "view", a wave number or {{"var": name}}')
