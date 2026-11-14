"""Counts concept values per comparison group in DuckDB, over the concept relation compiled from a value plan."""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType

import duckdb

from explorer.modules.concepts import DERIVED_GROUP, Entity, Kind, MissingReason, ValuePlan
from explorer.modules.distributions import Counts, GroupCounts, Outcome, Reading, StatePeople
from explorer.persistence.duckdb.concepts.materialised import Frames, MaterialisedRelations, register
from explorer.persistence.duckdb.concepts.values import Parameter, concept_value, relation

# Cached tallies, keyed on the plans and the people. The survey is read-only and a plan carries its concept's whole
# reading, so the same key always counts the same rows; an edited concept or cohort is a different key.
TALLY_CACHE = 128  # a key holds the people: up to about 1 MB for a whole wave


class DuckDbValueCounts:
    def __init__(self, connection: duckdb.DuckDBPyConnection, relations: MaterialisedRelations | None = None) -> None:
        self._connection = connection
        self._relations = relations if relations is not None else MaterialisedRelations(connection)
        self._tally = lru_cache(maxsize=TALLY_CACHE)(self._count_tally)

    def counts(self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None) -> Counts:
        by_state = plan.derivation is not None and plan.kind is Kind.CATEGORY  # no codes to count by
        population = relation(plan, persons)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f"""SELECT source, missing_reason IS NULL AS usable,
                       CASE WHEN missing_reason IS NULL THEN {'state' if by_state else 'value'} END,
                       count(*), min(record) AS first
                FROM ({population.sql}) GROUP BY ALL ORDER BY source, first, 3""",
                dict(population.parameters),
            ).fetchall()
            record = None
            if current is not None:
                everyone = relation(plan, None)
                record = cursor.execute(
                    f'SELECT id, value, state, missing_reason, source FROM ({everyone.sql}) WHERE id = $current',
                    {**everyone.parameters, 'current': current},
                ).fetchone()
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
        frames: Frames = {}
        population = self._relations.relation(plan, None, '', frames)
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            rows = cursor.execute(
                f'SELECT state, list(id) FROM ({population.sql}) WHERE state IS NOT NULL GROUP BY state',
                dict(population.parameters),
            ).fetchall()
        states = {str(state): frozenset(int(person) for person in people) for state, people in rows}
        return StatePeople(states, frozenset().union(*states.values()))

    def tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        return self._tally(plans, wave, persons, unit)

    def _count_tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        parameters: dict[str, Parameter] = {'wave': wave}
        scope = ''
        if persons is not None:
            parameters['persons'] = sorted(persons)
            scope = ' AND pid IN (SELECT unnest($persons::BIGINT[]))'
        units = (
            f'SELECT pid AS id, hhid FROM person_wave WHERE wave = $wave{scope}'
            if unit is Entity.PERSON
            else f'SELECT DISTINCT hhid AS id, hhid FROM person_wave WHERE wave = $wave AND hhid IS NOT NULL{scope}'
        )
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
                columns.append(f'$absent{index}, NULL')
                continue
            parameters[f'absent{index}'] = MissingReason.NO_RECORD.value
            values = relation(plan, persons, prefix=f'p{index}_')
            parameters.update(values.parameters)
            key = 'u.id' if plan.entity is Entity.PERSON else 'u.hhid'
            joins.append(f' LEFT JOIN ({values.sql}) v{index} ON v{index}.id = {key}')
            columns.append(
                f'CASE WHEN v{index}.id IS NULL THEN $absent{index} ELSE v{index}.missing_reason END, '
                f'CASE WHEN v{index}.missing_reason IS NULL THEN v{index}.{reading} END'
            )
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT {", ".join(columns)}, count(*) FROM ({units}) u{"".join(joins)} GROUP BY ALL',
                parameters,
            ).fetchall()
        counts: dict[tuple[Reading, ...], int] = {}
        for row in rows:
            readings = tuple(_reading(plan, row[2 * index], row[2 * index + 1]) for index, plan in enumerate(plans))
            counts[readings] = counts.get(readings, 0) + int(row[-1])
        return MappingProxyType(counts)  # shared by every hit of the cache


def _reading(plan: ValuePlan, reason: object, observed: object) -> Reading:
    if reason is not None:
        return Reading(missing=MissingReason(str(reason)))
    if plan.kind is Kind.CATEGORY:
        return Reading(state=str(observed))
    if not isinstance(observed, (int, float)):
        raise TypeError(f'unexpected {plan.concept} value {observed!r}')
    return Reading(value=float(observed))
