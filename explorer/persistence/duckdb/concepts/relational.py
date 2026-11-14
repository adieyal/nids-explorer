"""Executes relation concepts as DuckDB SQL (docs/design/phase6.md §4.1, §9.1).

A relation concept (`mother_coresidence`, `father_coresidence`, `partner_coresidence`) takes its value from the
household graph rather than from a column: whether the person's linked relative lives in the person's household in the
wave. The SQL is §4.1's table written as a `CASE`; `kinship.coresidence` is the reference it must equal.
"""

from __future__ import annotations

from explorer.modules.concepts import Entity, MissingReason, ValuePlan
from explorer.modules.kinship import Coresidence, Relative
from explorer.persistence.duckdb.concepts.values import Parameter, Relation
from explorer.persistence.duckdb.households.graph import KIN_SQL, RESIDENT_SQL
from explorer.persistence.duckdb.kinship.relatives import DEATH_OUTCOMES

ABSENT_CODES = (77,)
PARTNER_ABSENT_CODES = (66, 77)
DECEASED_CODE = 44
NO_PARTNER_CODE = 0


def relation(plan: ValuePlan, persons: frozenset[int] | None, prefix: str = '') -> Relation:
    """The concept relation of a plan with a `relation`: `id, wave, value, state, missing_reason, source, record`, with
    `value`, `source` and `record` NULL; one row per `person_wave` row of the wave, or of `persons`.

    Parameter names start with `prefix`, as in `values.relation`.
    """
    relative = plan.relation
    if relative is None:
        raise ValueError(f'{plan.concept} has no relation')
    if plan.entity is not Entity.PERSON:
        raise ValueError(f'{plan.concept} is a relation concept, which is a person concept')
    parameters: dict[str, Parameter] = {f'{prefix}wave': plan.wave}
    scope = ''
    if persons is not None:
        parameters[f'{prefix}persons'] = sorted(persons)
        scope = f' AND pid IN (SELECT unnest(${prefix}persons::BIGINT[]))'
    absent = ', '.join(str(code) for code in (PARTNER_ABSENT_CODES if relative is Relative.PARTNER else ABSENT_CODES))
    no_partner = (
        f"WHEN k.roster_code = {NO_PARTNER_CODE} THEN '{Coresidence.NO_PARTNER.value}' "
        if relative is Relative.PARTNER
        else ''
    )
    deaths = ', '.join(str(outcome) for outcome in DEATH_OUTCOMES)
    state = (
        'CASE WHEN NOT m.is_resident THEN NULL '
        'WHEN k.kin_pid IS NOT NULL THEN CASE '
        f"WHEN kin.hhid = m.hhid THEN '{Coresidence.CO_RESIDENT.value}' "
        f"WHEN kin.hhid IS NOT NULL THEN '{Coresidence.IN_OTHER_HOUSEHOLD.value}' "
        f"WHEN coalesce(l.ind_outcome IN ({deaths}), FALSE) THEN '{Coresidence.DECEASED.value}' "
        f"ELSE '{Coresidence.ABSENT.value}' END "
        f"WHEN k.roster_code IN ({absent}) THEN '{Coresidence.ABSENT.value}' "
        f"WHEN k.roster_code = {DECEASED_CODE} THEN '{Coresidence.DECEASED.value}' "
        f'{no_partner}END'
    )
    sql = (
        f'WITH kin_rows AS ({KIN_SQL}), resident AS ({RESIDENT_SQL}) '
        f'SELECT pid AS id, ${prefix}wave AS wave, NULL::DOUBLE AS value, state, '
        f"CASE WHEN NOT is_resident THEN '{MissingReason.NO_RECORD.value}' "
        f"WHEN state IS NULL THEN '{MissingReason.MISSING_CODE.value}' END AS missing_reason, "
        'NULL::INTEGER AS source, NULL::BIGINT AS record '
        f'FROM (SELECT m.pid, m.is_resident, {state} AS state FROM '
        f'(SELECT pid, hhid, is_resident FROM person_wave WHERE wave = ${prefix}wave{scope}) m '
        f"LEFT JOIN kin_rows k ON k.pid = m.pid AND k.wave = ${prefix}wave AND k.relative = '{relative.value}' "
        f'LEFT JOIN resident kin ON kin.pid = k.kin_pid AND kin.wave = ${prefix}wave '
        f'LEFT JOIN link_person_wave l ON l.pid = k.kin_pid AND l.wave = ${prefix}wave)'
    )
    return Relation(sql, parameters)
