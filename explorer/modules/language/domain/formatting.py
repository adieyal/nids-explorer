"""The two canonical text styles of the rule language (docs/design/phase5.md §1.5).

The compact style is phase 4's `f=` syntax extended to every node; the readable style uses words, spaces and line
breaks. Parsing either canonical text gives back the same tree. A compound inside a compound of the other kind, or
under `not`, is parenthesised; so is a quantifier that is an operand of `and`, `or` or `not`; arithmetic is
parenthesised only where precedence requires it.
"""

from __future__ import annotations

from typing import assert_never

from .compact import STATE, format_atom, format_bounds, format_number, relative_key, wave_suffix
from .definitions import Bins, Definition, Flag, Formula, Recode
from .tree import (
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    HouseholdAt,
    HouseholdWave,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    Operator,
    Or,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Value,
    ViewWave,
    WaveOrder,
    WaveTerm,
    WaveVar,
)

LINE = 80
PRECEDENCE = {Operator.ADD: 1, Operator.SUBTRACT: 1, Operator.MULTIPLY: 2, Operator.DIVIDE: 2}


def format_filters(predicate: And) -> tuple[str, ...]:
    """Write an AND as URL filters, one compact text per child, with nested ANDs spliced; an empty AND or OR raises
    `ValueError`."""
    filters: list[str] = []
    for child in predicate.children:
        if isinstance(child, And):
            filters.extend(format_filters(child))
        else:
            filters.append(format_compact(child))
    return tuple(filters)


def format_compact(predicate: Predicate) -> str:
    """One compact text (an `f=` value)."""
    return _Writer(compact=True).predicate(predicate)


def format_readable(predicate: Predicate) -> str:
    """The readable text. When the one-line text exceeds 80 characters, a top-level AND or OR puts each operand on
    its own line with the operator leading, and a top-level quantifier puts its body on the next line, indented two
    spaces; nested nodes stay on one line."""
    writer = _Writer(compact=False)
    one_line = writer.predicate(predicate)
    if len(one_line) <= LINE:
        return one_line
    match predicate:
        case And(children) | Or(children):
            word = 'and' if isinstance(predicate, And) else 'or'
            operands = [writer.operand(child, predicate) for child in children]
            return '\n'.join([operands[0], *(f'{word} {operand}' for operand in operands[1:])])
        case Exists(variables, constraints, body) | Every(variables, constraints, body):
            return f'{writer.binder(predicate, variables, constraints)}:\n  {writer.predicate(body)}'
        case _:
            return one_line


def format_value(value: Value) -> str:
    """A value in the readable style."""
    return _Writer(compact=False).value(value)


def format_binding(variables: tuple[str, ...], constraints: tuple[WaveOrder, ...]) -> str:
    """A quantifier's binding in the readable style: `a < b, c`."""
    return _Writer(compact=False).binding(variables, constraints)


def format_definition(definition: Definition) -> str:
    """The readable text of a definition; recode and bins put each group or bin on its own line."""
    writer = _Writer(compact=False)
    match definition:
        case Formula(expression):
            return writer.value(expression)
        case Flag(predicate):
            return format_readable(predicate)
        case Recode(concept, groups, drop):
            lines = [f'recode {concept}:']
            for group in groups:
                lines.append(f'  {group.key}{_label(group.label)} = {{{", ".join(group.states)}}}')
            if drop:
                lines.append(f'  drop {{{", ".join(drop)}}}')
            return '\n'.join(lines)
        case Bins(concept, bins):
            lines = [f'bins {concept}:']
            for item in bins:
                bounds = format_bounds(item.minimum, item.maximum, item.upper_inclusive)
                lines.append(f'  {item.key}{_label(item.label)} = {bounds}')
            return '\n'.join(lines)
        case _:
            assert_never(definition)


def _label(label: str | None) -> str:
    if label is None:
        return ''
    escaped = label.replace('\\', '\\\\').replace('"', '\\"')
    return f' "{escaped}"'


class _Writer:
    def __init__(self, *, compact: bool) -> None:
        self.compact = compact
        self.space = '' if compact else ' '
        self.comma = ',' if compact else ', '

    def predicate(self, predicate: Predicate) -> str:
        match predicate:
            case And(children):
                word = ';' if self.compact else ' and '
                return word.join(self.operand(child, predicate) for child in _nonempty(children, 'an AND'))
            case Or(children):
                word = '|' if self.compact else ' or '
                return word.join(self.operand(child, predicate) for child in _nonempty(children, 'an OR'))
            case Not(child):
                return self.negation(predicate, child)
            case InStates() | InRange() | IsMissing():
                return format_atom(predicate) if self.compact else self.condition(predicate)
            case Compare(left, relation, right):
                return self.compare(left, relation, right)
            case Moved(first, second):
                return f'moved({_household_term(first)}{self.comma}{_household_term(second)})'
            case Exists(variables, constraints, body) | Every(variables, constraints, body):
                return f'{self.binder(predicate, variables, constraints)}:{self.space}{self.predicate(body)}'
            case _:
                assert_never(predicate)

    def operand(self, child: Predicate, parent: And | Or | Not) -> str:
        written = self.predicate(child)
        grouped = isinstance(child, Exists | Every) or (
            isinstance(child, And | Or) and (isinstance(parent, Not) or type(child) is not type(parent))
        )
        return f'({written})' if grouped else written

    def negation(self, predicate: Not, child: Predicate) -> str:
        if self.compact:
            return '!' + self.operand(child, predicate)
        match child:
            case InStates(concept, states, at) if len(states) == 1:
                return f'{relative_key(concept, child.of)}{wave_suffix(at)} != {states[0]}'
            case InStates(concept, states, at):
                return f'{relative_key(concept, child.of)}{wave_suffix(at)} not in {{{", ".join(states)}}}'
            case InRange(concept, None, maximum, True, at) if maximum is not None:
                return f'{relative_key(concept, child.of)}{wave_suffix(at)} > {format_number(maximum)}'
            case IsMissing(concept, reasons, at):
                return f'{relative_key(concept, child.of)}{wave_suffix(at)} is not missing{self.reasons(reasons)}'
            case _:
                return 'not ' + self.operand(child, predicate)

    def condition(self, condition: InStates | InRange | IsMissing) -> str:
        key = relative_key(condition.concept, condition.of)
        match condition:
            case InStates(_, states, at) if len(states) == 1:
                return f'{key}{wave_suffix(at)} = {states[0]}'
            case InStates(_, states, at):
                return f'{key}{wave_suffix(at)} in {{{", ".join(states)}}}'
            case InRange(_, minimum, maximum, upper_inclusive, at):
                reading = f'{key}{wave_suffix(at)}'
                if minimum is not None and maximum is None:
                    return f'{reading} >= {format_number(minimum)}'
                if minimum is None and maximum is not None:
                    return f'{reading} {"<=" if upper_inclusive else "<"} {format_number(maximum)}'
                return f'{reading} in {format_bounds(minimum, maximum, upper_inclusive)}'
            case IsMissing(_, reasons, at):
                return f'{key}{wave_suffix(at)} is missing{self.reasons(reasons)}'
            case _:
                assert_never(condition)

    def reasons(self, reasons: tuple[str, ...]) -> str:
        return f'({", ".join(reasons)})' if reasons else ''

    def compare(self, left: Value, relation: Relation, right: Value) -> str:
        """A reading on the right of `=` or `!=` carries its wave, and a number right of a reading is parenthesised
        where it would otherwise read as a state or a level 1 condition, so the text parses back to a comparison."""
        written = self.value(right)
        if relation in (Relation.EQUAL, Relation.NOT_EQUAL) and isinstance(right, Reading):
            if isinstance(right.at, ViewWave):
                written += '@view'
        if isinstance(left, Reading) and isinstance(right, Number):
            ordering = relation not in (Relation.EQUAL, Relation.NOT_EQUAL)
            if ordering or STATE.fullmatch(written):
                written = f'({written})'
        return f'{self.value(left)}{self.space}{relation.value}{self.space}{written}'

    def value(self, value: Value) -> str:
        match value:
            case Reading(concept, at):
                return f'{relative_key(concept, value.of)}{wave_suffix(at)}'
            case Number(number):
                return format_number(number)
            case Arithmetic(operator, left, right):
                precedence = PRECEDENCE[operator]
                left_text = self.value(left)
                if isinstance(left, Arithmetic) and PRECEDENCE[left.operator] < precedence:
                    left_text = f'({left_text})'
                right_text = self.value(right)
                if isinstance(right, Arithmetic) and PRECEDENCE[right.operator] <= precedence:
                    right_text = f'({right_text})'
                return f'{left_text}{self.space}{operator.value}{self.space}{right_text}'
            case Call(function, arguments):
                return f'{function.value}({self.comma.join(self.value(argument) for argument in arguments)})'
            case Members(aggregate, where, of):
                if of is not None:
                    return f'{aggregate.value}(members{self.comma}{self.value(of)})'
                if where is not None:
                    return f'{aggregate.value}(members where {self.predicate(where)})'
                return f'{aggregate.value}(members)'
            case Overlap(first, second):
                return f'resident_overlap({_household(first)}{self.comma}{_household(second)})'
            case _:
                assert_never(value)

    def binder(self, quantifier: Exists | Every, variables: tuple[str, ...], constraints: tuple[WaveOrder, ...]) -> str:
        keyword = 'exists' if isinstance(quantifier, Exists) else 'every'
        word = 'wave' if len(variables) == 1 else 'waves'
        return f'{keyword} {word} {self.binding(variables, constraints)}'

    def binding(self, variables: tuple[str, ...], constraints: tuple[WaveOrder, ...]) -> str:
        return self.comma.join(
            ''.join(
                _term(term) if index == 0 else f'{self.space}{order}{self.space}{_term(term)}'
                for index, (order, term) in enumerate(chain)
            )
            for chain in _chains(variables, constraints)
        )


def _chains(variables: tuple[str, ...], constraints: tuple[WaveOrder, ...]) -> list[list[tuple[str, WaveTerm]]]:
    """The binding as chains of `(order, term)`, the first order empty: each constraint continues the chain whose last
    term is its left term, and a variable in no constraint is a chain of its own. Chains are ordered by the first
    variable they name, so the variables keep their binding order."""
    chains: list[list[tuple[str, WaveTerm]]] = []
    for constraint in constraints:
        if chains and chains[-1][-1][1] == constraint.left:
            chains[-1].append((constraint.order.value, constraint.right))
        else:
            chains.append([('', constraint.left), (constraint.order.value, constraint.right)])
    named = {term.name for chain in chains for _, term in chain if isinstance(term, WaveVar)}
    chains.extend([[('', WaveVar(name))] for name in variables if name not in named])

    def first(chain: list[tuple[str, WaveTerm]]) -> int:
        positions = [
            variables.index(term.name) for _, term in chain if isinstance(term, WaveVar) and term.name in variables
        ]
        return min(positions, default=-1)

    return sorted(chains, key=first)


def _term(term: WaveTerm) -> str:
    match term:
        case ViewWave():
            return 'view'
        case FixedWave(number):
            return str(number)
        case WaveVar(name):
            return name
        case _:
            assert_never(term)


def _household_term(at: HouseholdWave) -> str:
    match at:
        case ViewWave():
            return 'view'
        case FixedWave(number):
            return str(number)
        case WaveVar(name):
            return name
        case PreviousWave():
            return 'previous'
        case _:
            assert_never(at)


def _household(household: HouseholdAt) -> str:
    """`household@wave`, or `household` for the view wave (docs/design/phase6.md §2.2)."""
    return 'household' if isinstance(household.at, ViewWave) else f'household@{_household_term(household.at)}'


def _nonempty(children: tuple[Predicate, ...], what: str) -> tuple[Predicate, ...]:
    if not children:
        raise ValueError(f'{what} needs at least one condition')
    return children
