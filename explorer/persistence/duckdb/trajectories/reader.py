"""Reads trajectory observations from DuckDB: per cohort member and wave, the raw evidence, death flag and reading.

The SQL is a mechanical translation of a `TrajectoryPlan` (docs/design/phase3.md §2.5). It reports what it sees and
decides nothing: no precedence, no folding, no bin edges. The only arithmetic is counting the plan's edges at or below
a value, and, for the weighted read, summing the weight of each path's covered people.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from types import MappingProxyType

import duckdb

from explorer.modules.concepts import Entity, Kind, MissingReason, Tally, ValuePlan, WeightPlan
from explorer.modules.trajectories import (
    WAVES,
    Cohort,
    MemberPage,
    Observation,
    PersonMarks,
    Selection,
    TrajectoryPlan,
    WaveCondition,
    WavePlan,
    WeightedPaths,
)
from explorer.persistence.duckdb.concepts.materialised import Frames, MaterialisedRelations, register
from explorer.persistence.duckdb.concepts.values import Parameter

# Per wave, the columns each plan's observation is read from: evidence, deceased, missing reason, state, bin, value.
FIELDS = ('e', 'd', 'm', 's', 'b', 'x')
READING_FIELDS = {'state': 's', 'bin': 'b', 'missing': 'm'}

type Row = Sequence[object]

# Cached reads, keyed on the plan and the people (a weighted read also on the weight plan). The survey is read-only and
# a plan carries its concept's whole reading (sources, codes, range, bins), so the same key always reads the same rows;
# an edited concept compiles to a different plan, hence a different key.
PATHS_CACHE = 32  # a key holds the cohort's members: up to about 1 MB for a whole wave
PERSON_CACHE = 4096  # one plan for one person: four observations
# Every concept relation in a statement costs a few milliseconds to plan, so one person's plans are read as separate
# statements, concurrently, each on its own cursor.
_PERSON_READS = ThreadPoolExecutor(max_workers=8, thread_name_prefix='trajectory-person')


class DuckDbTrajectoryReader:
    def __init__(self, connection: duckdb.DuckDBPyConnection, relations: MaterialisedRelations | None = None) -> None:
        self._connection = connection
        self._relations = relations if relations is not None else MaterialisedRelations(connection)
        self._paths = lru_cache(maxsize=PATHS_CACHE)(self._read_paths)
        self._weighted = lru_cache(maxsize=PATHS_CACHE)(self._read_weighted)
        self._person = lru_cache(maxsize=PERSON_CACHE)(self._read_person)

    def values(self, plan: TrajectoryPlan, cohort: Cohort, waves: tuple[int, ...]) -> Mapping[int, Mapping[float, int]]:
        raw = TrajectoryPlan(
            plan.concept,
            tuple(WavePlan(wave.wave, wave.value, wave.death, None) for wave in plan.waves),
            plan.death_states,
        )
        parameters: dict[str, Parameter] = {}
        frames: Frames = {}
        observed = _observations(raw, cohort, self._relations, parameters, frames)
        found: dict[int, dict[float, int]] = {wave: {} for wave in waves}
        if not waves:
            return found
        counts = ' UNION ALL '.join(
            f'SELECT {wave} AS wave, x{wave} AS value, count(*) FROM observed '
            f'WHERE e{wave} AND NOT d{wave} AND m{wave} IS NULL GROUP BY ALL'
            for wave in waves
        )
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            rows = cursor.execute(f'WITH observed AS ({observed}) {counts}', parameters).fetchall()
        for wave, value, count in rows:
            found[int(wave)][float(value)] = int(count)
        return found

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        return self._paths(plan, cohort)

    def _read_paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        _require_edges(plan)
        parameters: dict[str, Parameter] = {}
        frames: Frames = {}
        observed = _observations(plan, cohort, self._relations, parameters, frames)
        columns = ', '.join(_columns(plan))
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            rows = cursor.execute(f'SELECT {columns}, count(*) FROM ({observed}) GROUP BY ALL', parameters).fetchall()
        paths: dict[tuple[Observation, ...], int] = {}
        known: dict[tuple[object, ...], Observation] = {}
        for row in rows:
            key = tuple(_observation(row, position * len(FIELDS), known) for position in range(len(plan.waves)))
            paths[key] = paths.get(key, 0) + int(row[-1])
        return MappingProxyType(paths)  # shared by every hit of the cache

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        return self._weighted(plan, cohort, weight)

    def _read_weighted(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        """Joins the weight relation to each member: on `pid` for a person weight, else on their `person_wave` household
        in the weight's wave (and, when `resident_only`, only if they are resident there). A member with no row, or a
        weight that is null or not above zero, is uncovered."""
        _require_edges(plan)
        parameters: dict[str, Parameter] = {}
        frames: Frames = {}
        observed = _observations(plan, cohort, self._relations, parameters, frames)
        compiled = self._relations.relation(weight.value, cohort.persons, 'wt_', frames)
        parameters.update(compiled.parameters)
        household = weight.value.entity is Entity.HOUSEHOLD
        joins = ''
        if household or weight.resident_only:
            parameters['weight_wave'] = weight.wave
            joins = 'LEFT JOIN person_wave pww ON pww.pid = o.pid AND pww.wave = $weight_wave'
        resident = ' AND coalesce(pww.is_resident, FALSE)' if weight.resident_only else ''
        covered = f'coalesce(wr.value > 0{resident}, FALSE)'
        key = 'pww.hhid' if household else 'o.pid'
        columns = ', '.join(_columns(plan))
        sql = (
            f'SELECT {columns}, count(*) FILTER (WHERE {covered}), '
            f'coalesce(sum(wr.value) FILTER (WHERE {covered}), 0), count(*) FILTER (WHERE NOT {covered}) '
            f'FROM ({observed}) o {joins} LEFT JOIN ({compiled.sql}) wr ON wr.id = {key} GROUP BY ALL'
        )
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            rows = cursor.execute(sql, parameters).fetchall()
        paths: dict[tuple[Observation, ...], Tally] = {}
        known: dict[tuple[object, ...], Observation] = {}
        uncovered = 0
        for row in rows:
            uncovered += _identifier(row[-1])
            if _identifier(row[-3]) == 0:
                continue
            key_ = tuple(_observation(row, position * len(FIELDS), known) for position in range(len(plan.waves)))
            before = paths.get(key_)
            tally = Tally(_identifier(row[-3]), float(row[-2]))
            paths[key_] = tally if before is None else Tally(before.n + tally.n, before.weight + tally.weight)
        return WeightedPaths(MappingProxyType(paths), uncovered)  # shared by every hit of the cache

    def members(
        self, plan: TrajectoryPlan, cohort: Cohort, selection: Selection, limit: int | None, offset: int
    ) -> MemberPage:
        parameters: dict[str, Parameter] = {}
        frames: Frames = {}
        observed = _observations(plan, cohort, self._relations, parameters, frames)
        terms = [_condition(condition, index, parameters) for index, condition in enumerate(selection.conditions)]
        if selection.pid is not None:
            parameters['pid'] = selection.pid
            terms.append('pid = $pid')
        where = ' AND '.join(terms) or 'TRUE'
        window = ''
        if limit is not None:
            parameters['limit'] = limit
            window = ' LIMIT $limit'
        parameters['offset'] = offset
        columns = ', '.join(_columns(plan))
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            total = cursor.execute(
                f'SELECT count(*) FROM ({observed}) WHERE {where}',
                {key: value for key, value in parameters.items() if key not in ('limit', 'offset')},
            ).fetchone()
            rows = cursor.execute(
                f'SELECT pid, {columns} FROM ({observed}) WHERE {where} ORDER BY pid{window} OFFSET $offset',
                parameters,
            ).fetchall()
        known: dict[tuple[object, ...], Observation] = {}
        members = tuple(
            (
                _identifier(row[0]),
                tuple(_observation(row[1:], position * len(FIELDS), known) for position in range(len(plan.waves))),
            )
            for row in rows
        )
        return MemberPage(int(_identifier(total[0])) if total is not None else 0, members)

    def person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        if len(plans) <= 1:
            return self._person(plans, pid)
        read = list(_PERSON_READS.map(lambda plan: self._person((plan,), pid), plans))
        return PersonMarks(read[0].evidence, read[0].households, tuple(marks.observations[0] for marks in read))

    def _read_person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        parameters: dict[str, Parameter] = {}
        frames: Frames = {}
        cohort = Cohort(None, frozenset({pid}))
        sql = _observations_of(plans, cohort, self._relations, parameters, frames)
        with self._connection.cursor() as cursor:
            register(cursor, frames)
            row = cursor.execute(sql, parameters).fetchone()
        if row is None:
            raise ValueError(f'no row for person {pid}')
        evidence = tuple(bool(row[1 + 2 * position]) for position in range(len(WAVES)))
        households = tuple(_household(row[2 + 2 * position]) for position in range(len(WAVES)))
        start = 1 + 2 * len(WAVES)
        known: dict[tuple[object, ...], Observation] = {}
        observations: list[tuple[Observation, ...]] = []
        for index, plan in enumerate(plans):
            first = start + index * len(WAVES) * len(FIELDS)
            observations.append(
                tuple(_observation(row, first + position * len(FIELDS), known) for position in range(len(plan.waves)))
            )
        return PersonMarks(evidence, households, tuple(observations))


def _require_edges(plan: TrajectoryPlan) -> None:
    for wave in plan.waves:
        if wave.value.kind is not Kind.CATEGORY and wave.edges is None:
            raise ValueError(f'{plan.concept} is a number and needs bin edges in wave {wave.wave}')


def _observations(
    plan: TrajectoryPlan,
    cohort: Cohort,
    relations: MaterialisedRelations,
    parameters: dict[str, Parameter],
    frames: Frames,
) -> str:
    """SQL selecting `pid` and, per wave w, `e<w>, d<w>, m<w>, s<w>, b<w>, x<w>` for every cohort member; the frames
    it reads are added to `frames`."""
    joins, columns = _plan_reading(plan, cohort, '', relations, parameters, frames)
    return (
        f'SELECT c.pid, {", ".join(columns)} FROM ({_cohort(cohort, parameters)}) c '
        f'{" ".join(_evidence_joins())} {" ".join(joins)}'
    )


def _observations_of(
    plans: tuple[TrajectoryPlan, ...],
    cohort: Cohort,
    relations: MaterialisedRelations,
    parameters: dict[str, Parameter],
    frames: Frames,
) -> str:
    """SQL selecting `pid`, then each wave's evidence and `person_wave` household, then each plan's columns as in
    `_observations`, for every cohort member."""
    joins: list[str] = []
    columns = [f'pw{wave}.pid IS NOT NULL, pw{wave}.hhid' for wave in WAVES]
    for index, plan in enumerate(plans):
        plan_joins, plan_columns = _plan_reading(plan, cohort, f'p{index}', relations, parameters, frames)
        joins.extend(plan_joins)
        columns.extend(plan_columns)
    return (
        f'SELECT c.pid, {", ".join(columns)} FROM ({_cohort(cohort, parameters)}) c '
        f'{" ".join(_evidence_joins())} {" ".join(joins)}'
    )


def _cohort(cohort: Cohort, parameters: dict[str, Parameter]) -> str:
    if cohort.persons is not None:
        parameters['cohort_persons'] = sorted(cohort.persons)
    if cohort.baseline_wave is None:
        if cohort.persons is None:
            raise ValueError('a cohort without a baseline wave needs persons')
        return 'SELECT DISTINCT unnest($cohort_persons::BIGINT[]) AS pid'
    parameters['cohort_baseline'] = cohort.baseline_wave
    scope = ' AND pid IN (SELECT unnest($cohort_persons::BIGINT[]))' if cohort.persons is not None else ''
    return f'SELECT pid FROM person_wave WHERE wave = $cohort_baseline{scope}'


def _evidence_joins() -> list[str]:
    return [f'LEFT JOIN person_wave pw{wave} ON pw{wave}.pid = c.pid AND pw{wave}.wave = {wave}' for wave in WAVES]


def _plan_reading(
    plan: TrajectoryPlan,
    cohort: Cohort,
    prefix: str,
    relations: MaterialisedRelations,
    parameters: dict[str, Parameter],
    frames: Frames,
) -> tuple[list[str], list[str]]:
    """The joins and the per-wave columns (aliased `<prefix><field><wave>`) of one plan."""
    deaths = sorted(plan.death_states)
    for index, state in enumerate(deaths):
        parameters[f'{prefix}death{index}'] = state
    death_list = ', '.join(f'${prefix}death{index}' for index in range(len(deaths))) or 'NULL'
    joins: list[str] = []
    columns: list[str] = []
    for wave in plan.waves:
        w = wave.wave
        death = _join(wave.death, cohort, f'{prefix}dr{w}', f'{prefix}d{w}_', w, relations, parameters, frames, joins)
        deceased = f'coalesce({death}.state IN ({death_list}), FALSE)' if death else 'FALSE'
        value = _join(wave.value, cohort, f'{prefix}vr{w}', f'{prefix}v{w}_', w, relations, parameters, frames, joins)
        columns.append(f'pw{w}.pid IS NOT NULL AS {prefix}e{w}')
        columns.append(f'{deceased} AS {prefix}d{w}')
        if value is None:
            parameters[f'{prefix}absent{w}'] = MissingReason.NOT_COLLECTED.value
            columns.append(f'${prefix}absent{w} AS {prefix}m{w}')
            columns.extend(f'NULL AS {prefix}{field}{w}' for field in 'sbx')
            continue
        parameters[f'{prefix}absent{w}'] = MissingReason.NO_RECORD.value
        usable = f'{value}.id IS NOT NULL AND {value}.missing_reason IS NULL'
        columns.append(
            f'CASE WHEN {value}.id IS NULL THEN ${prefix}absent{w} ELSE {value}.missing_reason END AS {prefix}m{w}'
        )
        category = wave.value.kind is Kind.CATEGORY
        columns.append(f'{value}.state AS {prefix}s{w}' if category else f'NULL AS {prefix}s{w}')
        if category or wave.edges is None:
            columns.append(f'NULL AS {prefix}b{w}')
        else:
            count = _edge_count(wave.edges, f'{value}.value', f'{prefix}edge{w}_', parameters)
            columns.append(f'CASE WHEN {usable} THEN {count} END AS {prefix}b{w}')
        if category or wave.edges is not None:
            columns.append(f'NULL AS {prefix}x{w}')
        else:
            columns.append(f'CASE WHEN {usable} THEN {value}.value END AS {prefix}x{w}')
    return joins, columns


def _join(
    plan: ValuePlan,
    cohort: Cohort,
    alias: str,
    prefix: str,
    wave: int,
    relations: MaterialisedRelations,
    parameters: dict[str, Parameter],
    frames: Frames,
    joins: list[str],
) -> str | None:
    """Joins the plan's concept relation for the cohort, on the person or their `person_wave` household in `wave`;
    None when the plan is not collected."""
    if not plan.collected:
        return None
    compiled = relations.relation(plan, cohort.persons, prefix, frames)
    parameters.update(compiled.parameters)
    key = 'c.pid' if plan.entity is Entity.PERSON else f'pw{wave}.hhid'
    joins.append(f'LEFT JOIN ({compiled.sql}) {alias} ON {alias}.id = {key}')
    return alias


def _edge_count(edges: tuple[float, ...], value: str, prefix: str, parameters: dict[str, Parameter]) -> str:
    """How many of `edges` are at or below `value`."""
    terms: list[str] = []
    for index, edge in enumerate(edges):
        parameters[f'{prefix}{index}'] = edge
        terms.append(f'CAST(${prefix}{index} <= {value} AS INTEGER)')
    return ' + '.join(terms) or '0'


def _columns(plan: TrajectoryPlan) -> list[str]:
    return [f'{field}{wave.wave}' for wave in plan.waves for field in FIELDS]


def _condition(condition: WaveCondition, index: int, parameters: dict[str, Parameter]) -> str:
    """One `WHERE` term per set field of the condition, ANDed; the readings ORed."""
    w = condition.wave
    terms: list[str] = []
    if condition.evidence is not None:
        terms.append(f'e{w}' if condition.evidence else f'NOT e{w}')
    if condition.deceased is not None:
        terms.append(f'd{w}' if condition.deceased else f'NOT d{w}')
    if condition.readings is not None:
        options: list[str] = []
        for position, (kind, reading) in enumerate(sorted(condition.readings, key=str)):
            if kind not in READING_FIELDS:
                raise ValueError(f'unknown reading kind {kind!r}')
            name = f'c{index}_{position}'
            parameters[name] = str(reading) if kind != 'bin' else int(reading)
            options.append(f'{READING_FIELDS[kind]}{w} = ${name}')
        terms.append(f'({" OR ".join(options) or "FALSE"})')
    return ' AND '.join(terms) or 'TRUE'


def _observation(row: Row, start: int, known: dict[tuple[object, ...], Observation]) -> Observation:
    fields = tuple(row[start : start + len(FIELDS)])
    found = known.get(fields)
    if found is None:
        evidence, deceased, missing, state, bin_, value = fields
        found = known[fields] = Observation(
            evidence=bool(evidence),
            deceased=bool(deceased),
            state=str(state) if state is not None else None,
            bin=int(_identifier(bin_)) if bin_ is not None else None,
            value=float(value) if isinstance(value, (int, float)) else None,
            missing=MissingReason(str(missing)) if missing is not None else None,
        )
    return found


def _identifier(value: object) -> int:
    if not isinstance(value, int):
        raise TypeError(f'expected an integer, not {value!r}')
    return value


def _household(value: object) -> int | None:
    return None if value is None else _identifier(value)
