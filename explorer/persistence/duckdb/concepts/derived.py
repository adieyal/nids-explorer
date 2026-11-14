"""Executes derived concept value plans as DuckDB SQL (docs/design/phase5.md §5.5).

The SQL is a mechanical translation of a `DerivedPlan`: each reading of the definition is a CTE over the population of
the concept's wave (`id, reason, state, value`, built from the input's own relation), and conditions and values come
from `expressions.py`, as rule matching's do. The missing-value rules of §5.3 are written here as `CASE` expressions;
the reference they must equal is `language.derive`.
"""

from __future__ import annotations

from collections.abc import Callable
import re
from typing import assert_never

from explorer.modules.concepts import Entity, Kind, MissingReason, ValuePlan
from explorer.modules.language import (
    WAVES,
    Aggregate,
    And,
    Arithmetic,
    Bins,
    Call,
    Compare,
    FixedWave,
    Flag,
    Formula,
    Function,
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
    Overlap,
    Predicate,
    Reading,
    Recode,
    Relative,
    Value,
    ViewWave,
    WaveRef,
)
from explorer.persistence.duckdb.concepts.values import Parameter, Relation
from explorer.persistence.duckdb.concepts.values import relation as input_relation
from explorer.persistence.duckdb.expressions import (
    HouseholdPair,
    LeafKey,
    condition,
    household_tables,
    household_wave,
    leaf_key,
    parameter,
    relative_reading,
    value,
)

type Reads = tuple[
    set[tuple[str, int]],
    set[tuple[str, Observed, Relative | None]],
    set[tuple[str, int, Relative]],
    set[HouseholdPair],
]
"""The `(concept, wave)` readings of a definition, its first or last observed readings, the `(concept, wave, relative)`
readings of relatives, and the household pairs of `moved` and `resident_overlap`."""

YES = 'yes'
NO = 'no'


def relation(plan: ValuePlan, persons: frozenset[int] | None, prefix: str = '') -> Relation:
    """The concept relation of a plan with a derivation: `id, wave, value, state, missing_reason, source, record`, with
    `source` and `record` NULL; one row per person or household of the wave, or of `persons`' households.

    Parameter names start with `prefix`, as in `values.relation`.
    """
    derivation = plan.derivation
    if derivation is None:
        raise ValueError(f'{plan.concept} has no derivation')
    wave = plan.wave
    parameters: dict[str, Parameter] = {f'{prefix}wave': wave}
    households = f'SELECT DISTINCT hhid AS id FROM person_wave WHERE wave = ${prefix}wave AND hhid IS NOT NULL'
    people = f'SELECT pid AS id FROM person_wave WHERE wave = ${prefix}wave'
    if persons is not None:
        parameters[f'{prefix}persons'] = sorted(persons)
        listed = f' AND pid IN (SELECT unnest(${prefix}persons::BIGINT[]))'
        households += listed
        people += listed
    tables = [f'population AS ({people if plan.entity is Entity.PERSON else households})']
    categories = frozenset(concept for (concept, _), item in derivation.inputs.items() if item.kind is Kind.CATEGORY)
    leaves: dict[LeafKey, str] = {}

    def table(name: str, body: str) -> None:
        tables.append(f'{name} AS ({body})')

    def leaf(reading: tuple[str, int], name: str, target: Entity, source: str) -> None:
        table(name, _leaf(derivation.inputs[reading], target, source, name, prefix, parameters))
        leaves[reading] = name

    def compiled(build: Callable[[dict[str, Parameter]], str]) -> str:
        """SQL written by `expressions` with its parameters renamed under this relation's prefix."""
        found: dict[str, Parameter] = {}
        sql = build(found)
        stem = f'{prefix}e{len(parameters)}_'
        parameters.update({f'{stem}{name}': item for name, item in found.items()})
        return _renamed(sql, stem)

    match derivation.definition:
        case Formula(expression):
            lifted, aggregates, reads = _lift_value(expression, wave)
            _readings(plan, tables, parameters, prefix, leaves, categories, reads, aggregates, households)
            joins = ''.join(f' JOIN {name} USING (id)' for name in leaves.values())

            def formula(found: dict[str, Parameter]) -> str:
                total = value(lifted, wave, leaves, categories, found)
                why = _reason(lifted, wave, leaves, categories, found)
                return f'SELECT id, ({total}) AS total, ({why}) AS why FROM population{joins}'

            inner = compiled(formula)
            sql = (
                f'WITH {", ".join(tables)} SELECT id, ${prefix}wave AS wave, '
                'CASE WHEN why IS NULL THEN total END AS value, NULL::VARCHAR AS state, why AS missing_reason, '
                f'NULL::INTEGER AS source, NULL::BIGINT AS record FROM ({inner})'
            )
        case Flag(predicate):
            lifted_predicate, aggregates, reads = _lift_predicate(predicate, wave)
            _readings(plan, tables, parameters, prefix, leaves, categories, reads, aggregates, households)
            joins = ''.join(f' JOIN {name} USING (id)' for name in leaves.values())
            inner = compiled(
                lambda found: (
                    f'SELECT id, ({condition(lifted_predicate, wave, leaves, categories, found)}) AS holds '
                    f'FROM population{joins}'
                )
            )
            sql = (
                f'WITH {", ".join(tables)} SELECT id, ${prefix}wave AS wave, NULL::DOUBLE AS value, '
                f"CASE WHEN holds THEN '{YES}' WHEN NOT holds THEN '{NO}' END AS state, "
                f'CASE WHEN holds IS NULL THEN ${prefix}incomplete END AS missing_reason, '
                f'NULL::INTEGER AS source, NULL::BIGINT AS record FROM ({inner})'
            )
            parameters[f'{prefix}incomplete'] = MissingReason.INCOMPLETE.value
        case Recode(concept, groups, _):
            reading = (concept, wave)
            leaf(reading, 'r0', plan.entity, 'population')
            branches: list[str] = []
            for position, group in enumerate(groups):
                if group.states:
                    names: list[str] = []
                    for state in group.states:
                        parameters[f'{prefix}g{position}_{len(names)}'] = state
                        names.append(f'${prefix}g{position}_{len(names)}')
                    parameters[f'{prefix}k{position}'] = group.key
                    branches.append(f'WHEN r0.state IN ({", ".join(names)}) THEN ${prefix}k{position}')
            mapped = f'CASE {" ".join(branches)} END' if branches else 'NULL::VARCHAR'
            parameters[f'{prefix}unmapped'] = MissingReason.UNMAPPED.value
            sql = (
                f'WITH {", ".join(tables)} SELECT id, ${prefix}wave AS wave, NULL::DOUBLE AS value, mapped AS state, '
                f'CASE WHEN why IS NOT NULL THEN why WHEN mapped IS NULL THEN ${prefix}unmapped END AS missing_reason, '
                f'NULL::INTEGER AS source, NULL::BIGINT AS record FROM ('
                f'SELECT id, r0.reason AS why, CASE WHEN r0.reason IS NULL THEN {mapped} END AS mapped '
                f'FROM population JOIN r0 USING (id))'
            )
        case Bins(concept, bins):
            leaf((concept, wave), 'r0', plan.entity, 'population')
            branches = []
            for position, item in enumerate(bins):
                bounds = ['TRUE']
                if item.minimum is not None:
                    parameters[f'{prefix}b{position}_min'] = item.minimum
                    bounds.append(f'r0.value >= ${prefix}b{position}_min')
                if item.maximum is not None:
                    parameters[f'{prefix}b{position}_max'] = item.maximum
                    bounds.append(f'r0.value {"<=" if item.upper_inclusive else "<"} ${prefix}b{position}_max')
                parameters[f'{prefix}k{position}'] = item.key
                branches.append(f'WHEN {" AND ".join(bounds)} THEN ${prefix}k{position}')
            mapped = f'CASE {" ".join(branches)} END' if branches else 'NULL::VARCHAR'
            parameters[f'{prefix}outside'] = MissingReason.OUT_OF_RANGE.value
            sql = (
                f'WITH {", ".join(tables)} SELECT id, ${prefix}wave AS wave, NULL::DOUBLE AS value, mapped AS state, '
                f'CASE WHEN why IS NOT NULL THEN why WHEN mapped IS NULL THEN ${prefix}outside END AS missing_reason, '
                f'NULL::INTEGER AS source, NULL::BIGINT AS record FROM ('
                f'SELECT id, r0.reason AS why, CASE WHEN r0.reason IS NULL THEN {mapped} END AS mapped '
                f'FROM population JOIN r0 USING (id))'
            )
        case _:
            assert_never(derivation.definition)
    return Relation(sql, parameters)


def _readings(
    plan: ValuePlan,
    tables: list[str],
    parameters: dict[str, Parameter],
    prefix: str,
    leaves: dict[LeafKey, str],
    categories: frozenset[str],
    reads: Reads,
    aggregates: list[Members],
    households: str,
) -> None:
    """Adds the CTEs a formula or flag reads: one per reading, one per first or last observed reading, one per
    relative's reading, the household CTEs of its `moved` and `resident_overlap`, and one per member aggregate, to
    `tables`, and names them in `leaves`."""
    direct, observed, relatives, pairs = reads
    derivation = plan.derivation
    if derivation is None:
        raise ValueError(f'{plan.concept} has no derivation')
    wave = plan.wave
    if plan.entity is Entity.HOUSEHOLD and (relatives or pairs):
        raise ValueError(f'{plan.concept} is a household concept, which reads no relative and no moved household')
    for index, reading in enumerate(sorted(direct)):
        name = f'r{index}'
        body = _leaf(derivation.inputs[reading], plan.entity, 'population', name, prefix, parameters)
        tables.append(f'{name} AS ({body})')
        leaves[reading] = name
    for index, (concept, number, relative) in enumerate(sorted(relatives)):
        name = f'k{index}'
        stem = f'{prefix}{name}_'
        body = relative_reading(derivation.inputs[(concept, number)], 'population', 'id', stem, relative, parameters)
        tables.append(f'{name} AS ({body})')
        leaves[(concept, number, relative)] = name
    for index, (concept, which, whose) in enumerate(
        sorted(observed, key=lambda item: (item[0], item[1], item[2] or ''))
    ):
        name = f'o{index}'
        order = WAVES if which is Observed.FIRST else tuple(reversed(WAVES))
        waves = [leaves[leaf_key(concept, FixedWave(at), 0, whose)] for at in order]
        tables.append(f'{name} AS ({_observed(waves)})')
        leaves[leaf_key(concept, ObservedWave(which), 0, whose)] = name
    household, names = household_tables(pairs, 'id', parameters, prefix)
    tables.extend(household)
    leaves.update(names)
    if not aggregates:
        return
    tables.append(f'households AS ({households})')
    tables.append(
        f'members AS (SELECT pid AS id, hhid FROM person_wave WHERE wave = ${prefix}wave AND is_resident '
        'AND hhid IN (SELECT id FROM households))'
    )
    for number, aggregate in enumerate(aggregates):
        member_leaves: dict[LeafKey, str] = {}
        member_reads = _member_reads(aggregate, wave)
        for index, reading in enumerate(sorted(member_reads)):
            name = f'm{number}_{index}'
            body = _leaf(derivation.inputs[reading], Entity.PERSON, 'members', name, prefix, parameters)
            tables.append(f'{name} AS ({body})')
            member_leaves[reading] = name
        joins = ''.join(f' JOIN {name} USING (id)' for name in member_leaves.values())
        found_parameters: dict[str, Parameter] = {}
        match aggregate:
            case Members(Aggregate.COUNT, None, _):
                measured, bad, total = 'NULL::BOOLEAN', 'FALSE', 'count(x.pid)::DOUBLE'
            case Members(Aggregate.COUNT, where, _) if where is not None:
                measured = condition(where, wave, member_leaves, categories, found_parameters)
                bad = 'coalesce(bool_or(x.pid IS NOT NULL AND x.measured IS NULL), FALSE)'
                total = 'count(*) FILTER (WHERE x.measured)::DOUBLE'
            case Members(function, _, of) if of is not None:
                measured = value(of, wave, member_leaves, categories, found_parameters)
                bad = 'coalesce(bool_or(x.pid IS NOT NULL AND x.measured IS NULL), FALSE)'
                total = {
                    Aggregate.SUM: 'coalesce(sum(x.measured), 0)::DOUBLE',
                    Aggregate.MEAN: 'avg(x.measured)::DOUBLE',
                    Aggregate.MIN: 'min(x.measured)::DOUBLE',
                    Aggregate.MAX: 'max(x.measured)::DOUBLE',
                }[function]
            case _:
                raise ValueError(f'{aggregate.aggregate.value}(members, …) needs a value')
        stem = f'{prefix}a{number}_'
        parameters.update({f'{stem}{name}': item for name, item in found_parameters.items()})
        measured = _renamed(measured, stem)
        parameters[f'{stem}incomplete'] = MissingReason.INCOMPLETE.value
        needs_members = aggregate.aggregate in (Aggregate.MEAN, Aggregate.MIN, Aggregate.MAX)
        unknown = '(bad OR n = 0)' if needs_members else 'bad'
        tables.append(
            f'mem{number} AS (SELECT members.hhid, members.id AS pid, {measured} AS measured FROM members{joins})'
        )
        tables.append(
            f'g{number} AS (SELECT h.id, count(x.pid) AS n, {bad} AS bad, {total} AS total '
            f'FROM households h LEFT JOIN mem{number} x ON x.hhid = h.id GROUP BY h.id)'
        )
        tables.append(
            f'x{number} AS (SELECT id, CASE WHEN {unknown} THEN ${stem}incomplete END AS reason, '
            f'CASE WHEN NOT {unknown} THEN total END AS value FROM g{number})'
        )
        name = f'a{number}'
        if plan.entity is Entity.HOUSEHOLD:
            tables.append(f'{name} AS (SELECT id, reason, NULL::VARCHAR AS state, value FROM x{number})')
        else:
            parameters[f'{stem}absent'] = MissingReason.NO_RECORD.value
            tables.append(
                f'{name} AS (SELECT p.id, CASE WHEN v.id IS NULL THEN ${stem}absent ELSE v.reason END AS reason, '
                f'NULL::VARCHAR AS state, v.value AS value FROM population p '
                f'LEFT JOIN person_wave link ON link.pid = p.id AND link.wave = ${prefix}wave '
                f'LEFT JOIN x{number} v ON v.id = link.hhid)'
            )
        leaves[(_member_key(number), wave)] = name


def _leaf(
    plan: ValuePlan, target: Entity, population: str, name: str, prefix: str, parameters: dict[str, Parameter]
) -> str:
    """SQL selecting `id, reason, state, value` for each row of `population` (a CTE of `id`): the plan's concept as read
    for that person or household, or for the person's household in the plan's wave. A person or household the plan has
    no value for is `no_record`, and a plan that is not collected is `not_collected`, as in rule matching."""
    stem = f'{prefix}{name}_'
    if not plan.collected:
        parameters[f'{stem}absent'] = MissingReason.NOT_COLLECTED.value
        return f'SELECT id, ${stem}absent AS reason, NULL::VARCHAR AS state, NULL::DOUBLE AS value FROM {population}'
    parameters[f'{stem}absent'] = MissingReason.NO_RECORD.value
    values = input_relation(plan, None, prefix=stem)
    parameters.update(values.parameters)
    if plan.entity is target:
        source = f'{population} p LEFT JOIN ({values.sql}) v ON v.id = p.id'
    elif target is Entity.PERSON:
        parameters[f'{stem}link_wave'] = plan.wave
        source = (
            f'{population} p LEFT JOIN person_wave link ON link.pid = p.id AND link.wave = ${stem}link_wave '
            f'LEFT JOIN ({values.sql}) v ON v.id = link.hhid'
        )
    else:
        raise ValueError(f'{plan.concept} is a person concept, which a household reads only in members')
    return (
        f'SELECT p.id, CASE WHEN v.id IS NULL THEN ${stem}absent ELSE v.missing_reason END AS reason, '
        'v.state AS state, '
        f'CASE WHEN v.id IS NOT NULL AND v.missing_reason IS NULL THEN v.value END AS value FROM {source}'
    )


def _renamed(sql: str, stem: str) -> str:
    """`sql` from `expressions`, whose parameters are `$c0`, `$c1` …, with each placed under `stem`."""
    return re.sub(r'\$(c\d+)\b', lambda match: f'${stem}{match.group(1)}', sql)


def _observed(leaves: list[str]) -> str:
    """The first of `leaves` with a value, per person or household, or the first leaf when none has one."""
    columns = []
    for column in ('reason', 'state', 'value'):
        cases = ' '.join(f'WHEN {leaf}.reason IS NULL THEN {leaf}.{column}' for leaf in leaves)
        columns.append(f'CASE {cases} ELSE {leaves[0]}.{column} END AS {column}')
    joins = ''.join(f' JOIN {leaf} USING (id)' for leaf in leaves)
    return f'SELECT id, {", ".join(columns)} FROM population{joins}'


def _reason(
    expression: Value,
    view_wave: int,
    leaves: dict[LeafKey, str],
    categories: frozenset[str],
    parameters: dict[str, Parameter],
) -> str:
    """SQL for why a formula's value is missing: NULL when it is not, else the first missing operand's reason from left
    to right, and `out_of_range` for a division by zero."""
    match expression:
        case Reading(concept, at, of=relative):
            return f'{leaves[leaf_key(concept, at, view_wave, relative)]}.reason'
        case Number():
            return 'NULL::VARCHAR'
        case Arithmetic(operator, left, right):
            reasons = [
                _reason(left, view_wave, leaves, categories, parameters),
                _reason(right, view_wave, leaves, categories, parameters),
            ]
            if operator is Operator.DIVIDE:
                divisor = value(right, view_wave, leaves, categories, parameters)
                reasons.append(
                    f'CASE WHEN ({divisor}) = 0 THEN {parameter(parameters, MissingReason.OUT_OF_RANGE.value)} END'
                )
            return f'coalesce({", ".join(reasons)})'
        case Call(function, arguments):
            operands = arguments[:1] if function in (Function.ABS, Function.ROUND) else arguments
            reasons = [_reason(operand, view_wave, leaves, categories, parameters) for operand in operands]
            return f'coalesce({", ".join(reasons)})'
        case Members():
            raise ValueError('a member aggregate is read through its own CTE')
        case Overlap(first, second):
            pair = HouseholdPair(household_wave(first.at, view_wave), household_wave(second.at, view_wave))
            absent = parameter(parameters, MissingReason.INCOMPLETE.value)
            return f'CASE WHEN {leaves[pair]}.overlap IS NULL THEN {absent} END'
        case _:
            assert_never(expression)


def _member_key(number: int) -> str:
    """The name under which member aggregate `number` is read once it replaces its node in the definition."""
    return f'#members{number}'


def _lift_value(expression: Value, wave: int) -> tuple[Value, list[Members], Reads]:
    """The value with each member aggregate replaced by a reading of its own CTE, the aggregates in order, and the
    readings outside them."""
    aggregates: list[Members] = []
    reads: Reads = (set(), set(), set(), set())
    return _lift(expression, wave, aggregates, reads), aggregates, reads


def _lift_predicate(predicate: Predicate, wave: int) -> tuple[Predicate, list[Members], Reads]:
    aggregates: list[Members] = []
    reads: Reads = (set(), set(), set(), set())
    return _lift_condition(predicate, wave, aggregates, reads), aggregates, reads


def _lift(expression: Value, wave: int, aggregates: list[Members], reads: Reads) -> Value:
    match expression:
        case Reading(concept, at, of=relative):
            _read(concept, at, relative, wave, reads)
            return expression
        case Number():
            return expression
        case Arithmetic(operator, left, right):
            return Arithmetic(operator, _lift(left, wave, aggregates, reads), _lift(right, wave, aggregates, reads))
        case Call(function, arguments):
            return Call(function, tuple(_lift(argument, wave, aggregates, reads) for argument in arguments))
        case Members():
            aggregates.append(expression)
            return Reading(_member_key(len(aggregates) - 1), ViewWave())
        case Overlap(first, second):
            reads[3].add(HouseholdPair(household_wave(first.at, wave), household_wave(second.at, wave)))
            return expression
        case _:
            assert_never(expression)


def _lift_condition(predicate: Predicate, wave: int, aggregates: list[Members], reads: Reads) -> Predicate:
    match predicate:
        case And(children):
            return And(tuple(_lift_condition(child, wave, aggregates, reads) for child in children))
        case Or(children):
            return Or(tuple(_lift_condition(child, wave, aggregates, reads) for child in children))
        case Not(child):
            return Not(_lift_condition(child, wave, aggregates, reads))
        case (
            InStates(concept, _, at, of=relative)
            | InRange(concept, _, _, _, at, of=relative)
            | IsMissing(concept, _, at, of=relative)
        ):
            _read(concept, at, relative, wave, reads)
            return predicate
        case Compare(left, relation_, right):
            return Compare(_lift(left, wave, aggregates, reads), relation_, _lift(right, wave, aggregates, reads))
        case Moved(first, second):
            reads[3].add(HouseholdPair(household_wave(first, wave), household_wave(second, wave)))
            return predicate
        case _:
            raise ValueError('a quantifier is not ground; ground the predicate first')


def _read(concept: str, at: WaveRef, relative: Relative | None, wave: int, reads: Reads) -> None:
    direct, observed, relatives, _ = reads
    match leaf_key(concept, at, wave, relative):
        case (str(), Observed() as which, *_):
            observed.add((concept, which, relative))
            if relative is None:
                direct.update((concept, number) for number in WAVES)
            else:
                relatives.update((concept, number, relative) for number in WAVES)
        case (str(), int() as number, Relative() as whose):
            relatives.add((concept, number, whose))
        case (str(), int() as number):
            direct.add((concept, number))


def _member_reads(aggregate: Members, wave: int) -> set[tuple[str, int]]:
    """The `(concept, wave)` readings inside a member aggregate, which holds no aggregate and no observed reading."""
    found: set[tuple[str, int]] = set()
    inside: list[tuple[list[Members], Reads]] = []
    if aggregate.where is not None:
        _, nested, reads = _lift_predicate(aggregate.where, wave)
        inside.append((nested, reads))
    if aggregate.of is not None:
        _, nested, reads = _lift_value(aggregate.of, wave)
        inside.append((nested, reads))
    for nested, (direct, observed, relatives, pairs) in inside:
        if nested or observed or relatives or pairs:
            raise ValueError(
                'a member aggregate holds no aggregate, no first or last observed reading, no relative and no household'
            )
        found |= direct
    return found
