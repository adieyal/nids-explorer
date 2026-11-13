"""Typed page results shared by the legacy templates and the JSON frontend."""
from dataclasses import dataclass
from typing import Literal, Sequence, TypedDict

from .cohorts import CohortHistory, CohortObservation, EmploymentState, Trajectories, WaveSnapshot
from .data import (Field, Filters, HouseholdAssociation, HouseholdWave, Member, Module,
                   Observation, Person, Sort, Summary, Transition, Variable)
from .domains import Domain, DomainDefinition, IndicatorCard
from .family import FamilyGraph

type ResidencyView = Literal['0', '1']
RESIDENCY_VIEWS: tuple[ResidencyView, ...] = ('0', '1')


@dataclass(frozen=True)
class CohortSummary:
    baseline_wave: int
    size: int
    snapshots: tuple[WaveSnapshot, ...]


@dataclass(frozen=True)
class FamilySnapshot:
    wave: int
    hhid: int
    residents: ResidencyView
    family: FamilyGraph
    family_diagram: str


class PageContext(TypedDict, total=False):
    filters: Filters
    sort: Sort
    summary: Summary
    people: list[Person]
    page: int
    pages: int
    coverage: list[tuple[int, int, int]]
    outcome_labels: dict[str, str]
    follow_wave: int
    selected_state: EmploymentState | None
    state_labels: dict[EmploymentState, str]
    records: Sequence[CohortObservation] | list[Variable]
    record_count: int
    history: CohortHistory | CohortSummary | tuple[Observation, ...] | tuple[HouseholdWave, ...]
    selected: WaveSnapshot
    states: type[EmploymentState]
    conditions: tuple[str, ...]
    trajectory_data: Trajectories
    pid: int
    current: Observation
    memberships: list[tuple[int, int, str, str]]
    selected_module: Module | str
    field_search: str
    roster_hhid: int | None
    module_exists: bool
    fields: list[Field]
    from_household: int | None
    from_wave: int | None
    from_residents: str | None
    domains: dict[Domain, DomainDefinition]
    selected_domain: Domain
    context_hhid: int | None
    context_source: str
    indicator_cards: tuple[IndicatorCard, ...]
    cohort_params: dict[str, str]
    cohort_back: str | None
    navigation_context: dict[str, str]
    snapshot: HouseholdWave
    snapshots: list[FamilySnapshot]
    chosen: HouseholdAssociation | None
    wave: int
    residency: str
    family: FamilyGraph | None
    family_diagram: str
    family_focus_pid: int
    hhid: int
    record: tuple[int | None, float | None, str]
    members: list[Member]
    total_members: int
    resident_count: int
    transitions: list[Transition]
    search: str
    catalog_wave: str
    total: int
