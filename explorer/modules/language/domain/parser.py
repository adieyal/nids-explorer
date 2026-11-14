"""The rule parser: one grammar with a compact and a readable style (docs/adr/0012-rule-language-one-grammar.md,
docs/design/phase5.md §1).

A precedence-climbing parser over one expression grammar, reading tokens on demand because a compact condition atom is
scanned by phase 4's rule rather than tokenised. Each parse step returns a node of the tree with its span and the spans
of its descendants; combining steps checks kinds ("expected a condition, found a number"), resolves state tests and
level 1 conditions, desugars `in every wave`, `in any wave` and `in N consecutive waves`, and normalises: a one-term
group is that term, and an AND directly in an AND (or an OR in an OR) is spliced.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import assert_never

from .compact import CONCEPT, KEY, RESERVED, STATE, WAVE, parse_atom, relative_prefix
from .definitions import Bin, Bins, Definition, Flag, Formula, Group, Recode
from .spans import FilterSyntaxError, Path, RuleSyntaxError, Span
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
    Value,
    ViewWave,
    WaveOrder,
    WaveRef,
    WaveTerm,
    WaveVar,
)

MAX_DEPTH = 16
"""Groups, negations, calls and quantifiers nested in one text."""
MAX_LABEL = 80
WHITESPACE = ' \t\n\r'
STOPS = '|;()'
SYMBOLS = (
    '!=',
    '<=',
    '>=',
    '->',
    '..',
    '|',
    ';',
    '!',
    '(',
    ')',
    '=',
    '<',
    '>',
    '+',
    '-',
    '*',
    '/',
    '{',
    '}',
    ',',
    ':',
    '@',
)
LOGICAL = frozenset(('and', 'or', 'not', '|', ';', '!', ':', 'where'))
"""Tokens after which a condition, not a value, is expected."""
OPERATORS = frozenset(
    ('|', ';', ')', ',', ':', '=', '!=', '<', '<=', '>', '>=', '+', '*', '/', '..', '}', 'and', 'or', 'in', 'is')
)
RELATIONS = {relation.value: relation for relation in Relation}
ORDERS = {'<': Order.BEFORE, '<=': Order.NOT_AFTER, '->': Order.NEXT}
FUNCTIONS = {function.value: function for function in Function}
AGGREGATES = {aggregate.value: aggregate for aggregate in Aggregate}
PREDICATES = (And, Or, Not, InStates, InRange, IsMissing, Compare, Moved, Exists, Every)


@dataclass(frozen=True)
class ParsedRule:
    predicate: Predicate
    spans: Mapping[Path, Span]


@dataclass(frozen=True)
class ParsedDefinition:
    definition: Definition
    spans: Mapping[Path, Span]


def parse_rule(text: str) -> ParsedRule:
    """Parse a rule in either style, or both mixed; raises `RuleSyntaxError`."""
    parser = _Parser(text, 'rule')
    node = parser.expression()
    parser.expect_end()
    return ParsedRule(parser.predicate(node), node.spans)


def parse_definition(text: str) -> ParsedDefinition:
    """Parse a derived concept definition: a recode, bins, or an expression (a predicate is a flag, a value a
    formula); raises `RuleSyntaxError`."""
    parser = _Parser(text, 'definition')
    definition, spans = parser.definition()
    parser.expect_end()
    return ParsedDefinition(definition, spans)


def parse_filters(texts: Iterable[str]) -> And | None:
    """Parse URL filters, each one rule, into one AND whose children are never ANDs; `None` when there are no
    filters. Raises `FilterSyntaxError`, which also refuses a wave variable no quantifier binds."""
    children = tuple(_spliced(And, tuple(parse_expression(text) for text in texts)))
    return And(children) if children else None


def parse_expression(text: str) -> Predicate:
    """Parse one `f=` value; raises `FilterSyntaxError`."""
    try:
        parsed = parse_rule(text)
    except RuleSyntaxError as error:
        raise FilterSyntaxError(error.text, error.start, error.end, error.message) from None
    free = _free_variable(parsed.predicate, (), frozenset(), parsed.spans, text)
    if free is not None:
        name, span = free
        raise FilterSyntaxError(text, span.start, span.end, f'wave variable {name!r} is not bound by exists or every')
    return parsed.predicate


@dataclass(frozen=True)
class _Token:
    kind: str
    """'ident', 'number', 'string', 'symbol', 'atom', 'end' or 'bad'."""
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class _Node:
    """A parsed predicate or value with its span, the spans of its descendants by path (the root `()` included), and
    the bare text of an unparenthesised identifier or number with no wave, which may be a state key."""

    item: Predicate | Value
    span: Span
    spans: Mapping[Path, Span]
    bare: str | None = None


class _Parser:
    """`position` is the next unread character; `last` is the last token read, which error messages refer to."""

    def __init__(self, text: str, mode: str) -> None:
        self.text = text
        self.mode = mode
        self.position = 0
        self.last: _Token | None = None
        self.depth = 0
        self.scope: list[tuple[str, ...]] = []

    # Scanning

    def skip(self) -> int:
        while self.position < len(self.text) and self.text[self.position] in WHITESPACE:
            self.position += 1
        return self.position

    def token_at(self, start: int, signed: bool) -> _Token:
        text = self.text
        if start >= len(text):
            return _Token('end', '', start, start)
        character = text[start]
        if character == '"':
            return self.string(start)
        if character.isascii() and (character.isdigit() or (signed and character == '-' and _digit(text, start + 1))):
            end = start + 1
            while end < len(text) and text[end].isascii() and text[end].isdigit():
                end += 1
            if end + 1 < len(text) and text[end] == '.' and _digit(text, end + 1):
                end += 2
                while end < len(text) and text[end].isascii() and text[end].isdigit():
                    end += 1
            return _Token('number', text[start:end], start, end)
        if character.isascii() and (character.isalpha() or character == '_'):
            end = _word_end(text, start)
            while end + 1 < len(text) and text[end] == '.' and _word_start(text[end + 1]):
                end = _word_end(text, end + 1)
            return _Token('ident', text[start:end], start, end)
        for symbol in SYMBOLS:
            if text.startswith(symbol, start):
                return _Token('symbol', symbol, start, start + len(symbol))
        end = start + 1
        while end < len(text) and text[end] not in WHITESPACE and text[end] not in STOPS:
            end += 1
        return _Token('bad', text[start:end], start, end)

    def string(self, start: int) -> _Token:
        text = self.text
        end = start + 1
        content: list[str] = []
        while end < len(text) and text[end] != '"':
            if text[end] == '\n':
                raise self.error(start, end, "a string can't hold a line break")
            if text[end] == '\\' and end + 1 < len(text) and text[end + 1] in '"\\':
                end += 1
            content.append(text[end])
            end += 1
        if end >= len(text):
            raise self.error(start, len(text), f"'{text[start:]}' has no closing '\"'")
        if len(content) > MAX_LABEL:
            raise self.error(start, end + 1, f'a label has at most {MAX_LABEL} characters')
        return _Token('string', ''.join(content), start, end + 1)

    def peek(self, signed: bool = False) -> _Token:
        return self.token_at(self.skip(), signed)

    def peek_second(self) -> _Token:
        first = self.peek()
        position = first.end
        while position < len(self.text) and self.text[position] in WHITESPACE:
            position += 1
        return self.token_at(position, False)

    def take(self, signed: bool = False) -> _Token:
        token = self.peek(signed)
        self.position = token.end
        self.last = token
        return token

    def run_at(self, start: int) -> str:
        """The text from `start` to the next whitespace, `|`, `;`, `(` or `)`, or that one character."""
        end = start
        while end < len(self.text) and self.text[end] not in WHITESPACE and self.text[end] not in STOPS:
            end += 1
        return self.text[start : max(end, start + 1)]

    def atom_at(self, start: int) -> _Token | None:
        """A compact condition atom starting at `start`: a run holding `:` that isn't a negation. The run ends at the
        first whitespace, `|`, `;`, `(` or `)`; a `(` right after `:missing` opens the reason list, which is consumed
        through the next `)` (phase 4's rule)."""
        text = self.text
        if start >= len(text) or text[start] in '!-"{':
            return None
        end = start
        while True:
            while end < len(text) and text[end] not in WHITESPACE and text[end] not in STOPS:
                end += 1
            if end < len(text) and text[end] == '(' and text[start:end].endswith(':missing'):
                closing = text.find(')', end)
                end = len(text) if closing < 0 else closing + 1
                continue
            break
        if ':' not in text[start:end]:
            return None
        return _Token('atom', text[start:end], start, end)

    def error(self, start: int, end: int, message: str) -> RuleSyntaxError:
        return RuleSyntaxError(self.text, start, end, message)

    def deeper(self, token: _Token) -> None:
        if self.depth == MAX_DEPTH:
            raise self.error(
                token.start, token.end, f'groups, negations, calls and quantifiers nest at most {MAX_DEPTH} deep'
            )
        self.depth += 1

    def end_word(self) -> str:
        return 'the end of the definition' if self.mode == 'definition' else 'the end of the rule'

    def expect_end(self) -> None:
        token = self.peek()
        if token.kind == 'end':
            return
        if token.text == ')':
            raise self.error(token.start, token.end, "')' has no matching '('")
        raise self.unexpected_after_term(token, self.end_word())

    def unexpected_after_term(self, token: _Token, alternative: str) -> RuleSyntaxError:
        if token.text == '(':
            return self.error(token.start, token.end, "'(' follows a complete condition")
        run = self.run_at(token.start)
        return self.error(token.start, token.start + len(run), f"expected 'and', 'or' or {alternative}, found {run!r}")

    # Kinds

    def predicate(self, node: _Node) -> Predicate:
        if isinstance(node.item, PREDICATES):
            return node.item
        found = (
            'a number'
            if isinstance(node.item, Number)
            else 'a reading'
            if isinstance(node.item, Reading)
            else 'a value'
        )
        raise self.error(node.span.start, node.span.end, f'expected a condition, found {found}')

    def value(self, node: _Node) -> Value:
        if isinstance(node.item, PREDICATES):
            raise self.error(node.span.start, node.span.end, 'expected a value, found a condition')
        return node.item

    # Expressions

    def expression(self) -> _Node:
        token = self.peek()
        if token.kind == 'ident' and token.text in ('exists', 'every'):
            return self.quantified()
        return self.disjunction()

    def disjunction(self) -> _Node:
        nodes = [self.conjunction()]
        while (token := self.peek()).text in ('|', 'or') and token.kind in ('symbol', 'ident'):
            self.take()
            nodes.append(self.conjunction())
        return nodes[0] if len(nodes) == 1 else self.compound(Or, nodes)

    def conjunction(self) -> _Node:
        nodes = [self.negation()]
        while (token := self.peek()).text in (';', 'and') and token.kind in ('symbol', 'ident'):
            self.take()
            nodes.append(self.negation())
        return nodes[0] if len(nodes) == 1 else self.compound(And, nodes)

    def compound(self, kind: type[And] | type[Or], nodes: list[_Node]) -> _Node:
        children: list[Predicate] = []
        spans: dict[Path, Span] = {}
        for node in nodes:
            item = self.predicate(node)
            if isinstance(item, kind):
                for path, span in node.spans.items():
                    if path:
                        spans[(len(children) + path[0], *path[1:])] = span
                children.extend(item.children)
            else:
                spans.update(_under(len(children), node.spans))
                children.append(item)
        span = Span(nodes[0].span.start, nodes[-1].span.end)
        spans[()] = span
        return _Node(kind(tuple(children)), span, spans)

    def negation(self) -> _Node:
        token = self.peek()
        if token.kind == 'ident' and token.text in ('exists', 'every'):
            node = self.quantified()
            raise self.error(node.span.start, node.span.end, f'put the {token.text} … in parentheses to combine it')
        if (token.kind == 'symbol' and token.text == '!') or (token.kind == 'ident' and token.text == 'not'):
            self.deeper(token)
            self.take()
            child = self.negation()
            self.depth -= 1
            span = Span(token.start, child.span.end)
            return _Node(Not(self.predicate(child)), span, {(): span, **_under(0, child.spans)})
        return self.postfixed()

    def postfixed(self) -> _Node:
        node = self.comparison()
        token = self.peek()
        if not (token.kind == 'ident' and token.text == 'in' and self.sugar_follows()):
            return node
        self.take()
        word = self.take()
        if word.text == 'every' or word.text == 'any':
            end = self.expect_word('wave', word)
            body = self.predicate(node)
            name = _fresh(body, self.bound(), 1)[0]
            replaced = _replace_view(body, WaveVar(name))
            span = Span(node.span.start, end)
            quantifier = Every((name,), (), replaced) if word.text == 'every' else Exists((name,), (), replaced)
            return _Node(quantifier, span, {(): span, **_under(0, node.spans)})
        count = int(word.text)
        if not 2 <= count <= 4:
            raise self.error(word.start, word.end, 'consecutive waves count from 2 to 4')
        consecutive = self.take()
        end = self.expect_word('waves', consecutive)
        body = self.predicate(node)
        names = _fresh(body, self.bound(), count)
        span = Span(node.span.start, end)
        children: list[Predicate] = []
        spans: dict[Path, Span] = {(): span, (0,): span}
        for name in names:
            replaced = _replace_view(body, WaveVar(name))
            if isinstance(replaced, And):
                for path, child_span in node.spans.items():
                    if path:
                        spans[(0, len(children) + path[0], *path[1:])] = child_span
                children.extend(replaced.children)
            else:
                spans.update({(0, *path): child_span for path, child_span in _under(len(children), node.spans).items()})
                children.append(replaced)
        constraints = tuple(WaveOrder(WaveVar(a), Order.NEXT, WaveVar(b)) for a, b in pairwise(names))
        return _Node(Exists(names, constraints, And(tuple(children))), span, spans)

    def sugar_follows(self) -> bool:
        """After `in`: `every`, `any` or an integer followed by `consecutive`."""
        after_in = self.peek_second()
        if after_in.kind == 'ident' and after_in.text in ('every', 'any'):
            return True
        if after_in.kind != 'number' or not WAVE.fullmatch(after_in.text):
            return False
        position = after_in.end
        while position < len(self.text) and self.text[position] in WHITESPACE:
            position += 1
        following = self.token_at(position, False)
        return following.kind == 'ident' and following.text == 'consecutive'

    def expect_word(self, word: str, after: _Token) -> int:
        token = self.peek()
        if token.kind != 'ident' or token.text != word:
            if token.kind == 'end':
                raise self.error(after.start, after.end, f'{word!r} is missing after {after.text!r}')
            raise self.error(token.start, token.end, f'expected {word!r}, found {token.text!r}')
        self.take()
        return token.end

    def comparison(self) -> _Node:
        left = self.sum()
        token = self.peek()
        if token.kind == 'symbol' and token.text in RELATIONS:
            self.take()
            right = self.sum()
            return self.test(left, token, right)
        if token.kind == 'ident' and token.text == 'in' and not self.sugar_follows():
            self.take()
            return self.membership(left, token, negated=False)
        if token.kind == 'ident' and token.text == 'not':
            following = self.peek_second()
            if following.kind == 'ident' and following.text == 'in':
                self.take()
                in_token = self.take()
                return self.membership(left, in_token, negated=True)
        if token.kind == 'ident' and token.text == 'is':
            self.take()
            return self.missing(left, token)
        return left

    def reading(self, node: _Node, operator: _Token) -> Reading:
        if isinstance(node.item, Reading):
            return node.item
        self.value(node)
        raise self.error(node.span.start, node.span.end, f'{operator.text!r} tests a reading, found a value')

    def test(self, left: _Node, operator: _Token, right: _Node) -> _Node:
        relation = RELATIONS[operator.text]
        span = Span(left.span.start, right.span.end)
        if relation in (Relation.EQUAL, Relation.NOT_EQUAL) and right.bare is not None:
            state = right.bare
            if isinstance(right.item, Reading) and not STATE.fullmatch(state):
                raise self.error(
                    right.span.start, right.span.end, f'write a wave on a reading on the right: {state}@view'
                )
            if isinstance(right.item, Reading) and not isinstance(left.item, Reading):
                raise self.error(right.span.start, right.span.end, f'{state!r} is a state; only a reading can equal it')
            if isinstance(left.item, Reading) and STATE.fullmatch(state):
                condition = InStates(left.item.concept, (state,), left.item.at, of=left.item.of)
                if relation is Relation.EQUAL:
                    return _Node(condition, span, {(): span})
                return _Node(Not(condition), span, {(): span, (0,): span})
        left_value = self.value(left)
        right_value = self.value(right)
        if isinstance(left_value, Reading) and isinstance(right_value, Number) and right.bare is not None:
            number = right_value.value
            concept, at, of = left_value.concept, left_value.at, left_value.of
            match relation:
                case Relation.AT_LEAST:
                    return _Node(InRange(concept, number, None, True, at, of=of), span, {(): span})
                case Relation.AT_MOST:
                    return _Node(InRange(concept, None, number, True, at, of=of), span, {(): span})
                case Relation.LESS:
                    return _Node(InRange(concept, None, number, False, at, of=of), span, {(): span})
                case Relation.GREATER:
                    condition_range = InRange(concept, None, number, True, at, of=of)
                    return _Node(Not(condition_range), span, {(): span, (0,): span})
                case Relation.EQUAL | Relation.NOT_EQUAL:
                    pass
                case _:
                    assert_never(relation)
        return _Node(
            Compare(left_value, relation, right_value),
            span,
            {(): span, **_under(0, left.spans), **_under(1, right.spans)},
        )

    def membership(self, left: _Node, operator: _Token, negated: bool) -> _Node:
        reading = self.reading(left, operator)
        token = self.peek(signed=True)
        condition: Predicate
        if token.kind == 'symbol' and token.text == '{':
            states, end = self.states()
            condition = InStates(reading.concept, states, reading.at, of=reading.of)
        else:
            minimum, maximum, upper_inclusive, end = self.range(operator, 'a set {…} or a range a..b')
            condition = InRange(reading.concept, minimum, maximum, upper_inclusive, reading.at, of=reading.of)
        span = Span(left.span.start, end)
        if negated:
            return _Node(Not(condition), span, {(): span, (0,): span})
        return _Node(condition, span, {(): span})

    def states(self) -> tuple[tuple[str, ...], int]:
        opening = self.take()
        states: list[str] = []
        after = opening
        while True:
            token = self.peek(signed=True)
            if token.kind == 'end':
                raise self.error(opening.start, len(self.text), f"{self.text[opening.start :]!r} has no closing '}}'")
            if token.text == '}' and token.kind == 'symbol':
                if not states:
                    raise self.error(opening.start, token.end, 'the set is empty')
                raise self.error(after.start, after.end, "a state is missing after ','")
            if token.text == ',' and token.kind == 'symbol':
                raise self.error(after.start, after.end, f'a state is missing after {after.text!r}')
            self.take(signed=True)
            if token.kind not in ('ident', 'number') or not STATE.fullmatch(token.text):
                raise self.error(token.start, token.end, f'{token.text!r} is not a state key')
            if token.text in RESERVED:
                raise self.error(token.start, token.end, f'{token.text!r} is a reserved word, not a state key')
            states.append(token.text)
            separator = self.peek()
            if separator.kind == 'symbol' and separator.text == '}':
                self.take()
                return tuple(states), separator.end
            if separator.kind == 'symbol' and separator.text == ',':
                after = self.take()
                continue
            if separator.kind == 'end':
                raise self.error(opening.start, len(self.text), f"{self.text[opening.start :]!r} has no closing '}}'")
            raise self.error(separator.start, separator.end, f"expected ',' or '}}', found {separator.text!r}")

    def range(self, after: _Token, expected: str) -> tuple[float | None, float | None, bool, int]:
        """`[NUMBER] '..' ['<'] [NUMBER]`, with at least one bound."""
        token = self.peek(signed=True)
        minimum: float | None = None
        start = token.start
        where = f' after {after.text!r}' if after.text == 'in' else ''
        if token.kind == 'number':
            self.take(signed=True)
            minimum = float(token.text)
            dots = self.peek()
            if dots.kind != 'symbol' or dots.text != '..':
                raise self.error(token.start, token.end, f'expected {expected}{where}, found {token.text!r}')
        elif token.kind != 'symbol' or token.text != '..':
            if token.kind == 'end':
                raise self.error(after.start, after.end, f'{expected} is missing after {after.text!r}')
            raise self.error(token.start, token.end, f'expected {expected}{where}, found {token.text!r}')
        dots = self.take()
        end = dots.end
        upper_inclusive = True
        less = self.peek()
        if less.kind == 'symbol' and less.text == '<' and less.start == end:
            self.take()
            upper_inclusive = False
            end = less.end
        bound = self.peek(signed=True)
        maximum: float | None = None
        if bound.kind == 'number' and bound.start == end:
            self.take(signed=True)
            maximum = float(bound.text)
            end = bound.end
        elif not upper_inclusive:
            raise self.error(dots.start, end, "a range needs an upper bound after '<'")
        if minimum is None and maximum is None:
            raise self.error(start, end, 'a range needs at least one bound')
        return minimum, maximum, upper_inclusive, end

    def missing(self, left: _Node, operator: _Token) -> _Node:
        reading = self.reading(left, operator)
        negated = False
        token = self.peek()
        if token.kind == 'ident' and token.text == 'not':
            self.take()
            negated = True
            token = self.peek()
        if token.kind != 'ident' or token.text != 'missing':
            if token.kind == 'end':
                raise self.error(operator.start, operator.end, "'missing' is missing after 'is'")
            raise self.error(token.start, token.end, f"expected 'missing' after 'is', found {token.text!r}")
        self.take()
        end = token.end
        reasons: tuple[str, ...] = ()
        opening = self.peek()
        if opening.kind == 'symbol' and opening.text == '(':
            reasons, end = self.reasons()
        span = Span(left.span.start, end)
        condition = IsMissing(reading.concept, reasons, reading.at, of=reading.of)
        if negated:
            return _Node(Not(condition), span, {(): span, (0,): span})
        return _Node(condition, span, {(): span})

    def reasons(self) -> tuple[tuple[str, ...], int]:
        opening = self.take()
        reasons: list[str] = []
        while True:
            token = self.peek()
            if token.kind == 'end':
                raise self.error(opening.start, len(self.text), f"{self.text[opening.start :]!r} has no closing ')'")
            if token.kind == 'symbol' and token.text == ')' and not reasons:
                raise self.error(opening.start, token.end, 'the reason list is empty')
            self.take()
            if token.kind != 'ident' or not KEY.fullmatch(token.text):
                raise self.error(token.start, token.end, f'{token.text!r} is not a missing reason key')
            reasons.append(token.text)
            separator = self.peek()
            if separator.kind == 'symbol' and separator.text == ')':
                self.take()
                return tuple(reasons), separator.end
            if separator.kind == 'symbol' and separator.text == ',':
                self.take()
                continue
            if separator.kind == 'end':
                raise self.error(opening.start, len(self.text), f"{self.text[opening.start :]!r} has no closing ')'")
            raise self.error(separator.start, separator.end, f"expected ',' or ')', found {separator.text!r}")

    # Values

    def sum(self) -> _Node:
        node = self.term()
        while (token := self.peek()).kind == 'symbol' and token.text in ('+', '-'):
            self.take()
            node = self.arithmetic(node, token, self.term())
        return node

    def term(self) -> _Node:
        node = self.factor()
        while (token := self.peek()).kind == 'symbol' and token.text in ('*', '/'):
            self.take()
            node = self.arithmetic(node, token, self.factor())
        return node

    def arithmetic(self, left: _Node, operator: _Token, right: _Node) -> _Node:
        span = Span(left.span.start, right.span.end)
        item = Arithmetic(Operator(operator.text), self.value(left), self.value(right))
        return _Node(item, span, {(): span, **_under(0, left.spans), **_under(1, right.spans)})

    def factor(self) -> _Node:
        start = self.skip()
        atom = self.atom_at(start)
        if atom is not None:
            return self.atom(atom)
        token = self.peek(signed=True)
        if token.kind == 'number':
            self.take(signed=True)
            span = Span(token.start, token.end)
            return _Node(Number(float(token.text)), span, {(): span}, token.text)
        if token.kind == 'ident' and token.text not in RESERVED:
            if token.end < len(self.text) and self.text[token.end] == '(':
                raise self.error(token.start, token.end, f'unknown function {token.text!r}')
            return self.reading_node()
        if token.kind == 'ident' and token.text in FUNCTIONS.keys() | AGGREGATES.keys():
            if token.end < len(self.text) and self.text[token.end] == '(':
                return self.call()
        if token.kind == 'ident' and token.text in ('moved', 'resident_overlap'):
            if token.end < len(self.text) and self.text[token.end] == '(':
                return self.moved() if token.text == 'moved' else self.overlap()
        if token.kind == 'symbol' and token.text == '(':
            return self.group()
        if token.kind == 'symbol' and token.text == '-':
            following = self.token_at(token.end, False)
            raise self.error(token.start, max(following.end, token.end), 'negate a number only; write 0 - x')
        if token.kind == 'string':
            raise self.error(token.start, token.end, 'a string is only allowed as a label')
        raise self.missing_operand(token)

    def missing_operand(self, token: _Token) -> RuleSyntaxError:
        last = self.last
        is_operator = token.kind == 'end' or token.text in OPERATORS
        if last is None:
            if token.kind == 'end':
                return self.error(token.start, token.end, 'the rule is empty')
            if token.text == ')':
                return self.error(token.start, token.end, "')' has no matching '('")
            if is_operator:
                return self.error(token.start, token.end, f'a condition is missing before {token.text!r}')
            return self.error(token.start, token.end, f'expected a condition, found {token.text!r}')
        if last.kind == 'symbol' and last.text == '(':
            if token.text == ')':
                return self.error(last.start, token.end, 'the group is empty')
            if token.kind == 'end':
                return self.error(last.start, len(self.text), f"{self.text[last.start :]!r} has no closing ')'")
            if is_operator:
                return self.error(token.start, token.end, f'a condition is missing before {token.text!r}')
            return self.error(token.start, token.end, f'expected a condition, found {token.text!r}')
        expected = 'a condition' if last.text in LOGICAL else 'a value'
        if is_operator:
            return self.error(last.start, last.end, f'{expected} is missing after {last.text!r}')
        if token.kind == 'ident' and token.text in RESERVED:
            return self.error(token.start, token.end, f'{token.text!r} is a reserved word')
        return self.error(token.start, token.end, f'expected {expected}, found {token.text!r}')

    def atom(self, token: _Token) -> _Node:
        self.position = token.end
        self.last = token
        try:
            condition = parse_atom(token.text)
        except RuleSyntaxError as error:
            raise self.error(token.start + error.start, token.start + error.end, error.message) from None
        span = Span(token.start, token.end)
        return _Node(condition, span, {(): span})

    def reading_node(self) -> _Node:
        token = self.take()
        of, prefix = relative_prefix(self.text, token.start, token.text)
        concept = token.text[prefix:]
        if not CONCEPT.fullmatch(concept):
            raise self.error(token.start + prefix, token.end, f'{concept!r} is not a concept key')
        at: WaveRef = ViewWave()
        end = token.end
        bare: str | None = token.text
        sign = self.peek()
        if sign.kind == 'symbol' and sign.text == '@':
            self.take()
            at, end = self.wave_ref(sign)
            bare = None
        span = Span(token.start, end)
        return _Node(Reading(concept, at, of=of), span, {(): span}, bare)

    def wave_ref(self, sign: _Token) -> tuple[WaveRef, int]:
        start = sign.end
        end = start
        while end < len(self.text) and (self.text[end].isalnum() or self.text[end] == '_'):
            end += 1
        written = self.text[start:end]
        self.position = end
        if not written:
            raise self.error(sign.start, sign.end, "a wave is missing after '@'")
        if WAVE.fullmatch(written):
            return FixedWave(int(written)), end
        if written == 'view':
            return ViewWave(), end
        if written == 'previous':
            return PreviousWave(), end
        for which in Observed:
            if written == which.value:
                return ObservedWave(which), end
        if written in RESERVED:
            raise self.error(start, end, f'{written!r} is a reserved word, not a wave variable')
        if KEY.fullmatch(written):
            return WaveVar(written), end
        raise self.error(start, end, f'{written!r} is not a wave')

    def group(self) -> _Node:
        opening = self.peek()
        self.deeper(opening)
        self.take()
        node = self.expression()
        closing = self.peek()
        if closing.kind == 'end':
            raise self.error(opening.start, len(self.text), f"{self.text[opening.start :]!r} has no closing ')'")
        if closing.text != ')':
            raise self.unexpected_after_term(closing, "')'")
        self.take()
        self.depth -= 1
        span = Span(opening.start, closing.end)
        return _Node(node.item, span, {**node.spans, (): span})

    def call(self) -> _Node:
        name = self.take()
        self.deeper(name)
        self.take()  # (
        first = self.peek()
        node: _Node
        if name.text in AGGREGATES and (
            name.text not in FUNCTIONS or (first.kind == 'ident' and first.text == 'members')
        ):
            node = self.aggregate(name)
        else:
            arguments: list[_Node] = [self.argument()]
            while (separator := self.peek()).kind == 'symbol' and separator.text == ',':
                self.take()
                arguments.append(self.argument())
            end = self.close_call(name)
            span = Span(name.start, end)
            node = self.function(name, arguments, span)
        self.depth -= 1
        return node

    def argument(self) -> _Node:
        node = self.expression()
        self.value(node)
        return node

    def close_call(self, name: _Token) -> int:
        closing = self.peek()
        if closing.kind == 'end':
            raise self.error(name.start, len(self.text), f"{self.text[name.start :]!r} has no closing ')'")
        if closing.kind != 'symbol' or closing.text != ')':
            raise self.error(closing.start, closing.end, f"expected ',' or ')', found {closing.text!r}")
        self.take()
        return closing.end

    def function(self, name: _Token, arguments: list[_Node], span: Span) -> _Node:
        function = FUNCTIONS[name.text]
        values = tuple(self.value(argument) for argument in arguments)
        match function:
            case Function.MIN | Function.MAX:
                if len(values) != 2:
                    raise self.error(span.start, span.end, f'{name.text} needs two values: {name.text}(a, b)')
            case Function.ABS:
                if len(values) != 1:
                    raise self.error(span.start, span.end, 'abs needs one value: abs(x)')
            case Function.ROUND:
                if len(values) != 2:
                    raise self.error(span.start, span.end, 'round needs the number of digits: round(x, 0)')
                digits = values[1]
                if not isinstance(digits, Number) or arguments[1].bare is None or not digits.value.is_integer():
                    raise self.error(
                        arguments[1].span.start, arguments[1].span.end, 'round needs a whole number of digits'
                    )
            case _:
                assert_never(function)
        spans: dict[Path, Span] = {(): span}
        for index, argument in enumerate(arguments):
            spans.update(_under(index, argument.spans))
        return _Node(Call(function, values), span, spans)

    def aggregate(self, name: _Token) -> _Node:
        aggregate = AGGREGATES[name.text]
        members = self.peek()
        if members.kind != 'ident' or members.text != 'members':
            raise self.error(members.start, members.end, f"expected 'members', found {members.text!r}")
        self.take()
        separator = self.peek()
        where: Predicate | None = None
        of: Value | None = None
        child: _Node | None = None
        if aggregate is Aggregate.COUNT:
            if separator.kind == 'ident' and separator.text == 'where':
                self.take()
                child = self.expression()
                where = self.predicate(child)
            elif separator.kind == 'symbol' and separator.text == ',':
                raise self.error(separator.start, separator.end, 'count takes a condition: count(members where …)')
        else:
            if separator.kind != 'symbol' or separator.text != ',':
                raise self.error(separator.start, separator.end, f'{name.text} takes a value: {name.text}(members, x)')
            self.take()
            child = self.argument()
            of = self.value(child)
        end = self.close_call(name)
        span = Span(name.start, end)
        spans: dict[Path, Span] = {(): span}
        if child is not None:
            spans.update(_under(0, child.spans))
        return _Node(Members(aggregate, where, of), span, spans)

    # Households (docs/design/phase6.md §2.2)

    def moved(self) -> _Node:
        name = self.take()
        self.deeper(name)
        opening = self.take()
        waves: list[HouseholdWave] = []
        if not ((closing := self.peek()).kind == 'symbol' and closing.text == ')'):
            waves.append(self.household_wave(opening))
            while (separator := self.peek()).kind == 'symbol' and separator.text == ',':
                waves.append(self.household_wave(self.take()))
        end = self.close_call(name)
        self.depth -= 1
        span = Span(name.start, end)
        if len(waves) != 2:
            raise self.error(span.start, span.end, 'moved needs two waves: moved(a, b)')
        return _Node(Moved(waves[0], waves[1]), span, {(): span})

    def household_wave(self, after: _Token) -> HouseholdWave:
        """`INT | VAR | view | previous`, an argument of `moved`."""
        token = self.peek()
        if token.kind == 'number' and WAVE.fullmatch(token.text):
            self.take()
            return FixedWave(int(token.text))
        if token.kind == 'ident' and token.text == 'view':
            self.take()
            return ViewWave()
        if token.kind == 'ident' and token.text == 'previous':
            self.take()
            return PreviousWave()
        if token.kind == 'ident' and token.text in RESERVED:
            raise self.error(token.start, token.end, f'{token.text!r} is a reserved word, not a wave variable')
        if token.kind == 'ident' and KEY.fullmatch(token.text):
            self.take()
            return WaveVar(token.text)
        if token.kind == 'end':
            raise self.error(after.start, after.end, f'a wave is missing after {after.text!r}')
        raise self.error(token.start, token.end, f'expected a wave, found {token.text!r}')

    def overlap(self) -> _Node:
        name = self.take()
        self.deeper(name)
        self.take()  # (
        households = [self.household(name)]
        while (separator := self.peek()).kind == 'symbol' and separator.text == ',':
            self.take()
            households.append(self.household(name))
        end = self.close_call(name)
        self.depth -= 1
        span = Span(name.start, end)
        if len(households) != 2:
            message = 'resident_overlap needs two households: resident_overlap(household@a, household@b)'
            raise self.error(span.start, span.end, message)
        return _Node(Overlap(households[0], households[1]), span, {(): span})

    def household(self, name: _Token) -> HouseholdAt:
        """`household [@ wave]`, an argument of `resident_overlap`; `household` alone is the view wave."""
        token = self.peek()
        if token.kind != 'ident' or token.text != 'household':
            if token.kind == 'end':
                raise self.error(name.start, len(self.text), f"{self.text[name.start :]!r} has no closing ')'")
            raise self.error(token.start, token.end, f'expected household or household@wave, found {token.text!r}')
        self.take()
        sign = self.peek()
        if not (sign.kind == 'symbol' and sign.text == '@'):
            return HouseholdAt(ViewWave())
        self.take()
        at, _ = self.wave_ref(sign)
        if isinstance(at, ObservedWave):
            raise self.error(sign.end, self.position, f'{at.which.value!r} is not a household wave')
        return HouseholdAt(at)

    # Quantifiers

    def bound(self) -> frozenset[str]:
        return frozenset(name for names in self.scope for name in names)

    def quantified(self) -> _Node:
        keyword = self.take()
        self.deeper(keyword)
        word = self.peek()
        if word.kind != 'ident' or word.text not in ('wave', 'waves'):
            raise self.error(word.start, word.end, f"expected 'wave' or 'waves', found {word.text!r}")
        self.take()
        variables, constraints = self.binding(word)
        colon = self.peek()
        if colon.kind != 'symbol' or colon.text != ':':
            raise self.error(colon.start, colon.end, f"expected ':' after the waves, found {colon.text!r}")
        self.take()
        self.scope.append(variables)
        body = self.expression()
        self.scope.pop()
        self.depth -= 1
        span = Span(keyword.start, body.span.end)
        kind = Exists if keyword.text == 'exists' else Every
        return _Node(kind(variables, constraints, self.predicate(body)), span, {(): span, **_under(0, body.spans)})

    def binding(self, word: _Token) -> tuple[tuple[str, ...], tuple[WaveOrder, ...]]:
        outer = self.bound()
        variables: list[str] = []
        constraints: list[WaveOrder] = []
        after = word
        first_start: int | None = None
        last_end = word.end
        while True:
            left, left_token = self.wave_term(after)
            first_start = left_token.start if first_start is None else first_start
            last_end = left_token.end
            self.declare(left, outer, variables)
            while (order := self.peek()).kind == 'symbol' and order.text in ('<', '<=', '->', '>', '>='):
                self.take()
                right, right_token = self.wave_term(order)
                last_end = right_token.end
                if order.text in ('>', '>='):
                    flipped = '<' if order.text == '>' else '<='
                    raise self.error(
                        left_token.start,
                        right_token.end,
                        f'write the waves in ascending order: {right_token.text} {flipped} {left_token.text}',
                    )
                if order.text == '->' and isinstance(left, FixedWave) and isinstance(right, FixedWave):
                    written = self.text[left_token.start : right_token.end]
                    raise self.error(
                        left_token.start,
                        right_token.end,
                        f"{written!r} joins two fixed waves; '->' needs a wave variable",
                    )
                self.declare(right, outer, variables)
                constraints.append(WaveOrder(left, ORDERS[order.text], right))
                left, left_token = right, right_token
            separator = self.peek()
            if separator.kind == 'symbol' and separator.text == ',':
                after = self.take()
                continue
            break
        if not variables:
            raise self.error(first_start, last_end, 'a binder needs a wave variable')
        return tuple(variables), tuple(constraints)

    def declare(self, term: WaveTerm, outer: frozenset[str], variables: list[str]) -> None:
        if isinstance(term, WaveVar) and term.name not in outer and term.name not in variables:
            variables.append(term.name)

    def wave_term(self, after: _Token) -> tuple[WaveTerm, _Token]:
        token = self.peek()
        if token.kind == 'ident' and token.text == 'view':
            self.take()
            return ViewWave(), token
        if token.kind == 'ident' and token.text in RESERVED:
            raise self.error(token.start, token.end, f'{token.text!r} is a reserved word, not a wave variable')
        if token.kind == 'ident':
            if not KEY.fullmatch(token.text):
                raise self.error(token.start, token.end, f'{token.text!r} is not a wave variable')
            self.take()
            return WaveVar(token.text), token
        if token.kind == 'number':
            if not WAVE.fullmatch(token.text):
                raise self.error(token.start, token.end, f'{token.text!r} is not a wave')
            self.take()
            return FixedWave(int(token.text)), token
        if token.kind == 'end' or token.text in OPERATORS:
            what = 'a wave variable' if after.text in ('wave', 'waves') else 'a wave'
            raise self.error(after.start, after.end, f'{what} is missing after {after.text!r}')
        raise self.error(token.start, token.end, f'expected a wave variable, found {token.text!r}')

    # Definitions

    def definition(self) -> tuple[Definition, dict[Path, Span]]:
        token = self.peek()
        if token.kind == 'ident' and token.text in ('recode', 'bins'):
            return self.recode() if token.text == 'recode' else self.bins()
        node = self.expression()
        if isinstance(node.item, PREDICATES):
            return Flag(node.item), dict(node.spans)
        return Formula(node.item), dict(node.spans)

    def header(self) -> tuple[_Token, str]:
        keyword = self.take()
        concept = self.peek()
        if concept.kind != 'ident' or not CONCEPT.fullmatch(concept.text) or concept.text in RESERVED:
            if concept.kind == 'end':
                raise self.error(keyword.start, keyword.end, f'a concept is missing after {keyword.text!r}')
            raise self.error(concept.start, concept.end, f'{concept.text!r} is not a concept key')
        self.take()
        colon = self.peek()
        if colon.kind != 'symbol' or colon.text != ':':
            raise self.error(colon.start, colon.end, f"expected ':' after {concept.text}, found {colon.text!r}")
        self.take()
        return keyword, concept.text

    def entry(self) -> tuple[_Token, str | None]:
        key = self.take()
        if key.kind != 'ident' or not KEY.fullmatch(key.text) or key.text in RESERVED:
            raise self.error(key.start, key.end, f'{key.text!r} is not a state key')
        label: str | None = None
        if self.peek().kind == 'string':
            label = self.take().text
        equals = self.peek()
        if equals.kind != 'symbol' or equals.text != '=':
            raise self.error(equals.start, equals.end, f"expected '=' after {key.text}, found {equals.text!r}")
        self.take()
        return key, label

    def recode(self) -> tuple[Definition, dict[Path, Span]]:
        keyword, concept = self.header()
        groups: list[Group] = []
        spans: dict[Path, Span] = {}
        while (token := self.peek()).kind == 'ident' and token.text != 'drop':
            key, label = self.entry()
            opening = self.peek()
            if opening.kind != 'symbol' or opening.text != '{':
                raise self.error(opening.start, opening.end, f'expected a set {{…}}, found {opening.text!r}')
            states, end = self.states()
            spans[(len(groups),)] = Span(key.start, end)
            groups.append(Group(key.text, label, states))
        if not groups:
            token = self.peek()
            if token.kind == 'end':
                raise self.error(token.start, token.end, 'a recode needs at least one group')
            raise self.error(token.start, token.end, f'expected a group, found {token.text!r}')
        drop: tuple[str, ...] = ()
        end = max(span.end for span in spans.values())
        token = self.peek()
        if token.kind == 'ident' and token.text == 'drop':
            self.take()
            opening = self.peek()
            if opening.kind != 'symbol' or opening.text != '{':
                raise self.error(token.start, token.end, "a set {…} is missing after 'drop'")
            drop, end = self.states()
        spans[()] = Span(keyword.start, end)
        return Recode(concept, tuple(groups), drop), spans

    def bins(self) -> tuple[Definition, dict[Path, Span]]:
        keyword, concept = self.header()
        bins: list[Bin] = []
        spans: dict[Path, Span] = {}
        while self.peek().kind == 'ident':
            key, label = self.entry()
            equals = self.last
            assert equals is not None
            minimum, maximum, upper_inclusive, end = self.range(equals, 'a range a..b')
            spans[(len(bins),)] = Span(key.start, end)
            bins.append(Bin(key.text, label, minimum, maximum, upper_inclusive))
        if not bins:
            token = self.peek()
            if token.kind == 'end':
                raise self.error(token.start, token.end, 'bins need at least one bin')
            raise self.error(token.start, token.end, f'expected a bin, found {token.text!r}')
        spans[()] = Span(keyword.start, max(span.end for span in spans.values()))
        return Bins(concept, tuple(bins)), spans


def _digit(text: str, position: int) -> bool:
    return position < len(text) and text[position].isascii() and text[position].isdigit()


def _word_start(character: str) -> bool:
    return character.isascii() and (character.isalpha() or character == '_')


def _word_end(text: str, start: int) -> int:
    end = start
    while end < len(text) and text[end].isascii() and (text[end].isalnum() or text[end] == '_'):
        end += 1
    return end


def _under(index: int, spans: Mapping[Path, Span]) -> dict[Path, Span]:
    return {(index, *path): span for path, span in spans.items()}


def _spliced(kind: type[And] | type[Or], children: tuple[Predicate, ...]) -> Iterator[Predicate]:
    """`children` with each child of the same kind replaced by its own children."""
    for child in children:
        if isinstance(child, kind):
            yield from child.children
        else:
            yield child


def _names(predicate: Predicate) -> Iterator[str]:
    """Every wave variable the predicate binds or names."""
    match predicate:
        case And(children) | Or(children):
            for child in children:
                yield from _names(child)
        case Not(child):
            yield from _names(child)
        case Exists(variables, constraints, body) | Every(variables, constraints, body):
            yield from variables
            for constraint in constraints:
                for term in (constraint.left, constraint.right):
                    if isinstance(term, WaveVar):
                        yield term.name
            yield from _names(body)
        case InStates(_, _, at) | InRange(_, _, _, _, at) | IsMissing(_, _, at):
            if isinstance(at, WaveVar):
                yield at.name
        case Compare(left, _, right):
            yield from _value_names(left)
            yield from _value_names(right)
        case Moved(first, second):
            for at in (first, second):
                if isinstance(at, WaveVar):
                    yield at.name
        case _:
            assert_never(predicate)


def _value_names(value: Value) -> Iterator[str]:
    match value:
        case Reading(_, at):
            if isinstance(at, WaveVar):
                yield at.name
        case Number():
            return
        case Arithmetic(_, left, right):
            yield from _value_names(left)
            yield from _value_names(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from _value_names(argument)
        case Members(_, where, of):
            if where is not None:
                yield from _names(where)
            if of is not None:
                yield from _value_names(of)
        case Overlap(first, second):
            for household in (first, second):
                if isinstance(household.at, WaveVar):
                    yield household.at.name
        case _:
            assert_never(value)


def _fresh(body: Predicate, bound: frozenset[str], count: int) -> tuple[str, ...]:
    """`w` (or `w1`…`wN` for consecutive waves), skipping names already bound or used in `body`."""
    used = bound | set(_names(body))
    if count == 1:
        candidates: Iterator[str] = iter(['w', *(f'w{number}' for number in range(1, 64))])
        return (next(name for name in candidates if name not in used),)
    names: list[str] = []
    number = 1
    while len(names) < count:
        if f'w{number}' not in used:
            names.append(f'w{number}')
        number += 1
    return tuple(names)


def _replace_view(predicate: Predicate, variable: WaveVar) -> Predicate:
    """`predicate` with every view wave reference, in readings and in binders, replaced by `variable`."""

    def at(reference: WaveRef) -> WaveRef:
        return variable if isinstance(reference, ViewWave) else reference

    def term(reference: WaveTerm) -> WaveTerm:
        return variable if isinstance(reference, ViewWave) else reference

    def household(reference: HouseholdWave) -> HouseholdWave:
        return variable if isinstance(reference, ViewWave) else reference

    def value(node: Value) -> Value:
        match node:
            case Reading(concept, reference):
                return Reading(concept, at(reference), of=node.of)
            case Number():
                return node
            case Arithmetic(operator, left, right):
                return Arithmetic(operator, value(left), value(right))
            case Call(function, arguments):
                return Call(function, tuple(value(argument) for argument in arguments))
            case Members(aggregate, where, of):
                return Members(aggregate, None if where is None else walk(where), None if of is None else value(of))
            case Overlap(first, second):
                return Overlap(HouseholdAt(household(first.at)), HouseholdAt(household(second.at)))
            case _:
                assert_never(node)

    def walk(node: Predicate) -> Predicate:
        match node:
            case And(children):
                return And(tuple(walk(child) for child in children))
            case Or(children):
                return Or(tuple(walk(child) for child in children))
            case Not(child):
                return Not(walk(child))
            case Exists(variables, constraints, body) | Every(variables, constraints, body):
                replaced = tuple(WaveOrder(term(item.left), item.order, term(item.right)) for item in constraints)
                return type(node)(variables, replaced, walk(body))
            case InStates(concept, states, reference):
                return InStates(concept, states, at(reference), of=node.of)
            case InRange(concept, minimum, maximum, upper_inclusive, reference):
                return InRange(concept, minimum, maximum, upper_inclusive, at(reference), of=node.of)
            case IsMissing(concept, reasons, reference):
                return IsMissing(concept, reasons, at(reference), of=node.of)
            case Compare(left, relation, right):
                return Compare(value(left), relation, value(right))
            case Moved(first, second):
                return Moved(household(first), household(second))
            case _:
                assert_never(node)

    return walk(predicate)


def _free_variable(
    predicate: Predicate, path: Path, bound: frozenset[str], spans: Mapping[Path, Span], text: str
) -> tuple[str, Span] | None:
    """The first wave variable no enclosing quantifier binds, with the span of its name in `text`."""
    match predicate:
        case And(children) | Or(children):
            for index, child in enumerate(children):
                found = _free_variable(child, (*path, index), bound, spans, text)
                if found is not None:
                    return found
            return None
        case Not(child):
            return _free_variable(child, (*path, 0), bound, spans, text)
        case Exists(variables, constraints, body) | Every(variables, constraints, body):
            inner = bound | set(variables)
            for constraint in constraints:
                for term in (constraint.left, constraint.right):
                    if isinstance(term, WaveVar) and term.name not in inner:
                        return term.name, _name_span(term.name, spans.get(path), text, '')
            return _free_variable(body, (*path, 0), inner, spans, text)
        case InStates() | InRange() | IsMissing() | Compare() | Moved():
            for name in _names(predicate):
                if name not in bound:
                    return name, _name_span(name, spans.get(path), text, '@')
            return None
        case _:
            assert_never(predicate)


def _name_span(name: str, within: Span | None, text: str, prefix: str) -> Span:
    """Where `name` is written (after `prefix`) inside `within`; all of `within` if it can't be found."""
    start, end = (within.start, within.end) if within is not None else (0, len(text))
    position = start
    while True:
        found = text.find(prefix + name, position, end)
        if found < 0:
            return Span(start, end)
        after = found + len(prefix) + len(name)
        if after >= len(text) or not (text[after].isalnum() or text[after] == '_'):
            return Span(found + len(prefix), after)
        position = found + 1
