"""Counts concept values per comparison group in DuckDB, over the concept relation compiled from a value plan."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType

import duckdb

from explorer.modules.concepts import (
    DERIVED_GROUP,
    Entity,
    Kind,
    MissingReason,
    Tally,
    ValuePlan,
    WeightKind,
    WeightPlan,
)
from explorer.modules.distributions import (
    Counts,
    GroupCounts,
    Outcome,
    Reading,
    StatePeople,
    WeightedCounts,
    WeightedGroup,
    WeightedTally,
)
from explorer.persistence.duckdb.concepts.materialised import MaterialisedRelations
from explorer.persistence.duckdb.concepts.values import Parameter, concept_value, relation

# Cached tallies, keyed on the plans and the people. The survey is read-only and a plan carries its concept's whole
# reading, so the same key always counts the same rows; an edited concept or cohort is a different key.
# Weighted tallies are kept the same way, keyed also on the weight plan: its kind, wave and column.
TALLY_CACHE = 128  # a key holds the people: up to about 1 MB for a whole wave


class DuckDbValueCounts:
    def __init__(self, connection: duckdb.DuckDBPyConnection, relations: MaterialisedRelations | None = None) -> None:
        self._connection = connection
        self._relations = relations if relations is not None else MaterialisedRelations(connection)
        self._tally = lru_cache(maxsize=TALLY_CACHE)(self._count_tally)
        self._weighted = lru_cache(maxsize=TALLY_CACHE)(self._count_weighted)

    def counts(self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None) -> Counts:
        by_state = _by_state(plan)
        population = relation(plan, persons)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f"""SELECT source, missing_reason IS NULL AS usable,
                       CASE WHEN missing_reason IS NULL THEN {'state' if by_state else 'value'} END,
                       count(*), min(record) AS first
                FROM ({population.sql}) GROUP BY ALL ORDER BY source, first, 3""",
                dict(population.parameters),
            ).fetchall()
            record = _record(cursor, plan, current)
        values: dict[str, dict[float, int]] = {}
        states: dict[str, dict[str, int]] = {}
        unusable: dict[str, int] = {}
        for source, usable, value, count, _ in rows:
            group = plan.sources[int(source)].group if source is not None else DERIVED_GROUP
            values.setdefault(group, {})
            states.setdefault(group, {})
            unusable.setdefault(group, 0)
            if usable and by_state:
                states[group][str(value)] = states[group].get(str(value), 0) + int(count)
            elif usable:
                values[group][float(value)] = values[group].get(float(value), 0) + int(count)
            else:
                unusable[group] += int(count)
        groups = tuple(GroupCounts(group, values[group], unusable[group], states[group]) for group in values)
        return Counts(groups, concept_value(plan, record) if record is not None else None)

    def weighted_counts(
        self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None, weight: WeightPlan
    ) -> WeightedCounts:
        by_state = _by_state(plan)
        population = relation(plan, persons)
        weights = _weights(weight, plan.entity, 'r')
        sql = f'SELECT r.*, {weights.weight} AS weight FROM ({population.sql}) r{weights.joins}'
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f"""SELECT source, missing_reason IS NULL AS usable,
                       CASE WHEN missing_reason IS NULL AND weight IS NOT NULL
                            THEN {'state' if by_state else 'value'} END,
                       weight IS NOT NULL AS covered, count(*), sum(weight), min(record) AS first
                FROM ({sql}) GROUP BY ALL ORDER BY source, first, 3""",
                {**population.parameters, **weights.parameters},
            ).fetchall()
            record = _record(cursor, plan, current)
        values: dict[str, dict[float, Tally]] = {}
        states: dict[str, dict[str, Tally]] = {}
        unusable: dict[str, Tally] = {}
        uncovered = 0
        for source, usable, value, covered, count, total, _ in rows:
            if not covered:
                uncovered += int(count)
                continue
            group = plan.sources[int(source)].group if source is not None else DERIVED_GROUP
            values.setdefault(group, {})
            states.setdefault(group, {})
            unusable.setdefault(group, Tally(0, 0.0))
            found = Tally(int(count), float(total))
            if usable and by_state:
                states[group][str(value)] = _plus(states[group].get(str(value)), found)
            elif usable:
                values[group][float(value)] = _plus(values[group].get(float(value)), found)
            else:
                unusable[group] = _plus(unusable[group], found)
        groups = tuple(WeightedGroup(group, values[group], unusable[group], states[group]) for group in values)
        return WeightedCounts(groups, concept_value(plan, record) if record is not None else None, uncovered)

    def outcomes(self, plan: ValuePlan) -> Mapping[Outcome, int]:
        population = relation(plan, None)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT state, missing_reason, count(*) FROM ({population.sql}) GROUP BY ALL',
                dict(population.parameters),
            ).fetchall()
        return {
            (
                str(state) if state is not None else None,
                MissingReason(str(reason)) if reason is not None else None,
            ): int(count)
            for state, reason, count in rows
        }

    def state_people(self, plan: ValuePlan) -> StatePeople:
        states = self._relations.people_by_state(plan)
        return StatePeople(states, frozenset().union(*states.values()))

    def tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        return self._tally(plans, wave, persons, unit)

    def weighted_tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity, weight: WeightPlan
    ) -> WeightedTally:
        return self._weighted(plans, wave, persons, unit, weight)

    def _count_tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        parameters: dict[str, Parameter] = {'wave': wave}
        units = _units(wave, persons, unit, parameters)
        joins, columns = _readings(plans, wave, persons, unit, parameters)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT {", ".join(columns)}, count(*) FROM ({units}) u{joins} GROUP BY ALL', parameters
            ).fetchall()
        counts: dict[tuple[Reading, ...], int] = {}
        for row in rows:
            readings = tuple(_reading(plan, row[2 * index], row[2 * index + 1]) for index, plan in enumerate(plans))
            counts[readings] = counts.get(readings, 0) + int(row[-1])
        return MappingProxyType(counts)  # shared by every hit of the cache

    def _count_weighted(
        self,
        plans: tuple[ValuePlan, ...],
        wave: int,
        persons: frozenset[int] | None,
        unit: Entity,
        weight: WeightPlan,
    ) -> WeightedTally:
        weights = _weights(weight, unit, 'b')
        parameters: dict[str, Parameter] = {'wave': wave, **weights.parameters}
        units = _units(wave, persons, unit, parameters)
        joins, columns = _readings(plans, wave, persons, unit, parameters)
        weighted = f'SELECT b.id, b.hhid, {weights.weight} AS weight FROM ({units}) b{weights.joins}'
        # A unit that lacks the weight is only counted: its readings are blanked, so that they make one group.
        blanked = ', '.join(f'CASE WHEN u.weight IS NULL THEN NULL ELSE {column} END' for column in columns)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT {blanked}, u.weight IS NOT NULL AS covered, count(*), sum(u.weight) '
                f'FROM ({weighted}) u{joins} GROUP BY ALL',
                parameters,
            ).fetchall()
        tallies: dict[tuple[Reading, ...], Tally] = {}
        uncovered = 0
        for row in rows:
            if not row[-3]:
                uncovered += int(row[-2])
                continue
            readings = tuple(_reading(plan, row[2 * index], row[2 * index + 1]) for index, plan in enumerate(plans))
            tallies[readings] = _plus(tallies.get(readings), Tally(int(row[-2]), float(row[-1])))
        return WeightedTally(MappingProxyType(tallies), uncovered)  # shared by every hit of the cache


def _by_state(plan: ValuePlan) -> bool:
    """A derived or relation category has no source codes: its rows count by state key."""
    return (plan.derivation is not None or plan.relation is not None) and plan.kind is Kind.CATEGORY


@dataclass(frozen=True)
class _Weights:
    """SQL that reads a unit's weight: LEFT JOINs against the alias of its rows, and the weight, NULL when the unit
    does not carry one."""

    joins: str
    weight: str
    parameters: Mapping[str, Parameter]


def _weights(weight: WeightPlan, unit: Entity, alias: str) -> _Weights:
    """A cross-sectional weight is the household's `wgt`, read for the person's household in the weight's wave (only
    when they are resident, if the plan says so) or for the household unit; a panel weight is the person's own."""
    if not weight.value.collected:
        raise ValueError(f'{weight.value.concept} is not collected in wave {weight.wave}')
    values = relation(weight.value, None, prefix='w_')
    parameters: dict[str, Parameter] = {**values.parameters}
    condition = 'w.missing_reason IS NULL AND w.value > 0'
    if weight.kind is WeightKind.PANEL and unit is Entity.HOUSEHOLD:
        raise ValueError('a panel weight belongs to a person, which households cannot be counted by')
    if weight.kind is WeightKind.PANEL or unit is Entity.HOUSEHOLD:
        joins = f' LEFT JOIN ({values.sql}) w ON w.id = {alias}.id'
    else:
        parameters['weight_wave'] = weight.wave
        joins = (
            f' LEFT JOIN person_wave pw ON pw.pid = {alias}.id AND pw.wave = $weight_wave'
            f' LEFT JOIN ({values.sql}) w ON w.id = pw.hhid'
        )
        if weight.resident_only:
            condition += ' AND coalesce(pw.is_resident, FALSE)'
    return _Weights(joins, f'CASE WHEN {condition} THEN w.value END', parameters)


def _units(wave: int, persons: frozenset[int] | None, unit: Entity, parameters: dict[str, Parameter]) -> str:
    """SQL for the units counted in `wave`: `id` and `hhid`; adds the scope to `parameters`."""
    scope = ''
    if persons is not None:
        parameters['persons'] = sorted(persons)
        scope = ' AND pid IN (SELECT unnest($persons::BIGINT[]))'
    if unit is Entity.PERSON:
        return f'SELECT pid AS id, hhid FROM person_wave WHERE wave = $wave{scope}'
    return f'SELECT DISTINCT hhid AS id, hhid FROM person_wave WHERE wave = $wave AND hhid IS NOT NULL{scope}'


def _readings(
    plans: tuple[ValuePlan, ...],
    wave: int,
    persons: frozenset[int] | None,
    unit: Entity,
    parameters: dict[str, Parameter],
) -> tuple[str, list[str]]:
    """The joins that read each plan for the units `u`, and the two columns each gives (missing reason, then state or
    value); adds their parameters to `parameters`."""
    joins: list[str] = []
    columns: list[str] = []
    for index, plan in enumerate(plans):
        if plan.wave != wave:
            raise ValueError(f'{plan.concept} is planned for wave {plan.wave}, not {wave}')
        if unit is Entity.HOUSEHOLD and plan.entity is Entity.PERSON:
            raise ValueError(f'{plan.concept} is a person concept, which households cannot be counted by')
        reading = 'state' if plan.kind is Kind.CATEGORY else 'value'
        if not plan.collected:
            parameters[f'absent{index}'] = MissingReason.NOT_COLLECTED.value
            columns.extend((f'$absent{index}', 'NULL'))
            continue
        parameters[f'absent{index}'] = MissingReason.NO_RECORD.value
        values = relation(plan, persons, prefix=f'p{index}_')
        parameters.update(values.parameters)
        key = 'u.id' if plan.entity is Entity.PERSON else 'u.hhid'
        joins.append(f' LEFT JOIN ({values.sql}) v{index} ON v{index}.id = {key}')
        columns.append(f'CASE WHEN v{index}.id IS NULL THEN $absent{index} ELSE v{index}.missing_reason END')
        columns.append(f'CASE WHEN v{index}.missing_reason IS NULL THEN v{index}.{reading} END')
    return ''.join(joins), columns


def _record(cursor: duckdb.DuckDBPyConnection, plan: ValuePlan, current: int | None) -> tuple[object, ...] | None:
    """The concept relation's row for record `current`, over everyone."""
    if current is None:
        return None
    everyone = relation(plan, None)
    return cursor.execute(
        f'SELECT id, value, state, missing_reason, source FROM ({everyone.sql}) WHERE id = $current',
        {**everyone.parameters, 'current': current},
    ).fetchone()


def _plus(first: Tally | None, second: Tally) -> Tally:
    return second if first is None else Tally(first.n + second.n, first.weight + second.weight)


def _reading(plan: ValuePlan, reason: object, observed: object) -> Reading:
    if reason is not None:
        return Reading(missing=MissingReason(str(reason)))
    if plan.kind is Kind.CATEGORY:
        return Reading(state=str(observed))
    if not isinstance(observed, (int, float)):
        raise TypeError(f'unexpected {plan.concept} value {observed!r}')
    return Reading(value=float(observed))
