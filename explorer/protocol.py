"""Value-only JSON projections and the immutable survey metadata catalog."""
from dataclasses import dataclass
from typing import Literal

from .api import TRAJECTORY_STATE_LABELS
from .cohorts import CohortObservation, EmploymentState, STATE_LABELS, WaveSnapshot
from .data import (Dataset, Employment, Field, Filters, Gender, HouseholdWave, Member, Module,
                   Observation, Outcome, Person, Sort, Summary, Transition, Variable,
                   MODULE_LABELS, PERSON_MODULES, HOUSEHOLD_MODULES, Relationship)
from .modules.concepts import Concept, ConceptNotFound, ConceptsFacade, State
from .modules.distributions import NumericPosition
from .modules.domains import CategoryBar, ConceptCard, Domain, DomainEntry, DomainsFacade
from .modules.rules import Issue
from .family import FamilyGraph, FamilyNode, LinkKind, Reading
from .layout import FamilyLayout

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
    layout: FamilyLayout


@dataclass(frozen=True)
class IndicatorSource:
    module: str
    column: str


@dataclass(frozen=True)
class IndicatorMetadata:
    title: str
    sources: tuple[IndicatorSource, ...]
    measure: str
    unit: str
    minimum: float | None
    maximum: float | None
    note: str


def indicator_metadata(concept: Concept) -> IndicatorMetadata:
    """A concept as the wave-independent indicator entry the frontend catalogue carries: its distinct sources in
    binding order, and the range of its first binding (every binding of a seeded concept has the same range)."""
    sources = dict.fromkeys(IndicatorSource(source.module.value, source.column) for binding in concept.bindings for source in binding.sources)
    first = concept.bindings[0]
    return IndicatorMetadata(concept.title, tuple(sources), concept.kind.value, concept.unit, first.minimum, first.maximum, concept.note)


@dataclass(frozen=True)
class ConceptSourceMetadata:
    module: str
    column: str
    group: str
    codes: dict[str, str]
    missing: tuple[int, ...]
    dropped: dict[str, str]


@dataclass(frozen=True)
class ConceptBindingMetadata:
    waves: tuple[int, ...]
    minimum: float | None
    maximum: float | None
    sources: tuple[ConceptSourceMetadata, ...]


@dataclass(frozen=True)
class ConceptMetadata:
    """A curated concept as the catalogue carries it: `waves` are its bound waves; sources keep priority order;
    `buckets` are its chart bucket edges, empty when charts choose their own."""
    key: str
    title: str
    entity: str
    kind: str
    unit: str
    note: str
    states: tuple[State, ...]
    waves: tuple[int, ...]
    bindings: tuple[ConceptBindingMetadata, ...]
    buckets: tuple[float, ...]


def concept_metadata(concept: Concept, waves: tuple[int, ...]) -> ConceptMetadata:
    return ConceptMetadata(concept.key, concept.title, concept.entity.value, concept.kind.value, concept.unit, concept.note,
        concept.states, waves, tuple(ConceptBindingMetadata(binding.waves, binding.minimum, binding.maximum,
            tuple(ConceptSourceMetadata(source.module.value, source.column, source.group,
                {str(code): state for code, state in source.codes.items()}, tuple(sorted(source.missing)),
                {str(code): reason for code, reason in source.dropped.items()}) for source in binding.sources))
            for binding in concept.bindings),concept.buckets)


@dataclass(frozen=True)
class ConceptDetail(ConceptMetadata):
    """Any concept, curated or automatic, as its catalogue entry plus where its definition comes from."""
    provenance: str


def concept_detail(concept: Concept, waves: tuple[int, ...]) -> ConceptDetail:
    return ConceptDetail(**vars(concept_metadata(concept, waves)), provenance=concept.provenance.value)


def domain_indicators(domain: DomainEntry, concepts: ConceptsFacade) -> dict[str, IndicatorMetadata]:
    """The indicator entries of a domain's cards, keyed like `indicator_values`; for user domains these are not in
    the catalogue. A concept that no longer exists is titled by its key; its card says it is gone."""
    def entry(key: str) -> IndicatorMetadata:
        try:
            return indicator_metadata(concepts.get_concept(key))
        except ConceptNotFound:
            return IndicatorMetadata(key, (), 'removed', '', None, None, '')
    return {f'{domain.id}:{index}': entry(key) for index, key in enumerate(domain.concepts)}


@dataclass(frozen=True)
class DomainMetadata:
    title: str
    description: str
    indicators: tuple[str, ...]


@dataclass(frozen=True)
class VariableMetadata:
    wave: int
    module: str
    name: str
    source_name: str
    label: str
    source_id: int
    codebook_id: int


@dataclass(frozen=True)
class Metadata:
    variables: dict[str, VariableMetadata]
    sources: list[str]
    codebooks: list[dict[str, str]]
    indicators: dict[str, IndicatorMetadata]
    domains: dict[Domain, DomainMetadata]
    modules: dict[Module, str]
    person_modules: tuple[Module, ...]
    household_modules: tuple[Module, ...]
    genders: tuple[Gender, ...]
    employments: tuple[Employment, ...]
    outcomes: tuple[Outcome, ...]
    state_labels: dict[EmploymentState, str]
    states: tuple[EmploymentState, ...]
    trajectory_states: dict[str, str]
    outcome_labels: dict[int, dict[str, str]]
    coverage: list[tuple[int, int, int]]
    concepts: tuple[ConceptMetadata, ...]


def variable_id(variable: Variable) -> str:
    return f'{variable.wave}:{variable.module}:{variable.source_name}'


class MetadataCatalog:
    def __init__(self, data: Dataset, concepts: ConceptsFacade, domains: DomainsFacade) -> None:
        total, definitions = data.variables('', None, None, limit=100_000)
        if total != len(definitions):
            raise ValueError('The metadata catalog must contain every source definition.')
        variables = {variable_id(variable): variable for variable in definitions}
        if len(variables) != total:
            raise ValueError('Source definition IDs must be unique within their wave and module.')
        self.by_field = {(v.wave, v.module, v.name): variable_id(v) for v in definitions}
        sources: list[str] = []
        source_ids: dict[str, int] = {}
        codebooks: list[dict[str, str]] = []
        codebook_ids: dict[tuple[tuple[str, str], ...], int] = {}
        references: dict[str, VariableMetadata] = {}
        for identifier, variable in variables.items():
            source_id = source_ids.get(variable.source)
            if source_id is None:
                source_id = len(sources)
                source_ids[variable.source] = source_id
                sources.append(variable.source)
            codes = tuple(sorted(variable.codes.items()))
            codebook_id = codebook_ids.get(codes)
            if codebook_id is None:
                codebook_id = len(codebooks)
                codebook_ids[codes] = codebook_id
                codebooks.append(variable.codes)
            references[identifier] = VariableMetadata(variable.wave,variable.module,variable.name,variable.source_name,variable.label,source_id,codebook_id)
        self.data = Metadata(references,sources,codebooks,
            {f'{definition.key}:{index}': indicator_metadata(concepts.get_concept(key)) for definition in domains.definitions() for index, key in enumerate(definition.concepts)},
            {definition.key: DomainMetadata(definition.title, definition.description, tuple(f'{definition.key}:{index}' for index in range(len(definition.concepts)))) for definition in domains.definitions()},
            MODULE_LABELS, PERSON_MODULES, HOUSEHOLD_MODULES, tuple(Gender), tuple(Employment), tuple(Outcome),
            STATE_LABELS, tuple(EmploymentState), TRAJECTORY_STATE_LABELS, {wave: data.outcome_labels(wave) for wave in range(1, 5)}, data.coverage(),
            tuple(concept_metadata(concept, concepts.bound_waves(concept.key)) for concept in concepts.list_concepts()))


@dataclass(frozen=True)
class WireField:
    variable_id: str
    value: str


def field_values(fields: list[Field]) -> tuple[WireField, ...]:
    return tuple(WireField(variable_id(field.variable), field.raw) for field in fields)


@dataclass(frozen=True)
class WireIndicatorCard:
    indicator_id: str
    variable_id: str | None
    value: str
    raw: str
    available: bool
    population: str
    total: int
    excluded: int
    numeric: NumericPosition | None
    categories: tuple[CategoryBar, ...]
    same_percent: float | None
    median_display: str
    explanation: str


def indicator_values(domain: str, cards: tuple[ConceptCard, ...], wave: int, catalog: MetadataCatalog) -> tuple[WireIndicatorCard, ...]:
    return tuple(WireIndicatorCard(f'{domain}:{index}',catalog.by_field[(wave,card.source.module.value,card.source.column)] if card.source else None,
        card.value,card.raw,card.available,card.population,card.total,card.excluded,card.numeric,card.categories,
        card.same_percent,card.median_display,card.explanation) for index, card in enumerate(cards))


@dataclass(frozen=True)
class WireReading:
    person: int
    variable_id: str
    value: str
    relationship: Relationship


@dataclass(frozen=True)
class UnresolvedReading:
    person: int
    variable_id: None
    field: str
    value: str
    relationship: Relationship


type ReadingValue = WireReading | UnresolvedReading


@dataclass(frozen=True)
class WireFamilyLink:
    source: int
    target: int
    kind: LinkKind
    label: str
    evidence: tuple[int, ...]
    generations: int | None


@dataclass(frozen=True)
class FamilyReferences:
    nodes: tuple[int, ...]
    links: tuple[int, ...]
    readings: tuple[int, ...]
    notes: tuple[str, ...]


@dataclass
class FamilyTables:
    nodes: list[FamilyNode]
    readings: list[ReadingValue]
    links: list[WireFamilyLink]


class FamilyTableBuilder:
    """Preserve ordered graph evidence while sharing repeated records across views."""
    def __init__(self, catalog: MetadataCatalog) -> None:
        self.catalog = catalog
        self.tables = FamilyTables([], [], [])
        self.nodes: dict[FamilyNode, int] = {}
        self.readings: dict[ReadingValue, int] = {}
        self.links: dict[WireFamilyLink, int] = {}

    def reading(self, wave: int, reading: Reading) -> int:
        module, _, field = reading.field.partition('.')
        identifier = self.catalog.by_field.get((wave, module, field))
        value: ReadingValue = WireReading(reading.person,identifier,reading.raw,reading.relationship) if identifier is not None else UnresolvedReading(reading.person,None,reading.field,reading.raw,reading.relationship)
        index = self.readings.get(value)
        if index is None:
            index = len(self.tables.readings)
            self.readings[value] = index
            self.tables.readings.append(value)
        return index

    def graph(self, wave: int, family: FamilyGraph) -> FamilyReferences:
        node_ids: list[int] = []
        for node in family.nodes:
            index = self.nodes.get(node)
            if index is None:
                index = len(self.tables.nodes)
                self.nodes[node] = index
                self.tables.nodes.append(node)
            node_ids.append(index)
        link_ids: list[int] = []
        for link in family.links:
            value = WireFamilyLink(link.source,link.target,link.kind,link.label,tuple(self.reading(wave,reading) for reading in link.evidence),link.generations)
            index = self.links.get(value)
            if index is None:
                index = len(self.tables.links)
                self.links[value] = index
                self.tables.links.append(value)
            link_ids.append(index)
        return FamilyReferences(tuple(node_ids),tuple(link_ids),tuple(self.reading(wave,reading) for reading in family.readings),family.notes)


@dataclass(frozen=True)
class WireSnapshot:
    wave: int
    hhid: int
    residents: ResidencyView
    family: FamilyReferences
    layout: int


def story_snapshots(snapshots: list[FamilySnapshot], catalog: MetadataCatalog) -> tuple[tuple[WireSnapshot, ...], FamilyTables, tuple[FamilyLayout, ...]]:
    builder = FamilyTableBuilder(catalog)
    values: list[WireSnapshot] = []
    layouts: list[FamilyLayout] = []
    layout_ids: dict[FamilyLayout, int] = {}
    for snapshot in snapshots:
        layout = snapshot.layout
        index = layout_ids.get(layout)
        if index is None:
            index = len(layouts)
            layout_ids[layout] = index
            layouts.append(layout)
        values.append(WireSnapshot(snapshot.wave,snapshot.hhid,snapshot.residents,
            builder.graph(snapshot.wave,snapshot.family),index))
    return tuple(values),builder.tables,tuple(layouts)


@dataclass(frozen=True)
class PredicateData:
    """The filters a page applied, as canonical `f=` filters, and their validation warnings."""
    filters: tuple[str, ...]
    warnings: tuple[Issue, ...]


@dataclass(frozen=True)
class OverviewData:
    filters: Filters
    sort: Sort
    summary: Summary
    people: list[Person]
    page: int
    pages: int
    predicate: PredicateData


@dataclass(frozen=True)
class PersonData:
    filters: Filters
    pid: int
    history: tuple[Observation, ...]
    memberships: list[tuple[int, int, str, str]]
    selected_module: Module
    field_search: str
    roster_hhid: int | None
    module_exists: bool
    fields: tuple[WireField, ...]
    selected_domain: str
    context_hhid: int | None
    context_source: str
    indicator_cards: tuple[WireIndicatorCard, ...]
    navigation_context: dict[str, str]
    domain_tabs: tuple[DomainEntry, ...]
    domain_indicators: dict[str, IndicatorMetadata]


@dataclass(frozen=True)
class StoryData:
    filters: Filters
    pid: int
    history: tuple[HouseholdWave, ...]
    snapshots: tuple[WireSnapshot, ...]
    family_tables: FamilyTables
    layouts: tuple[FamilyLayout, ...]
    navigation_context: dict[str, str]


@dataclass(frozen=True)
class HouseholdData:
    filters: Filters
    wave: int
    hhid: int
    record: tuple[int | None, float | None, str]
    members: list[Member]
    total_members: int
    resident_count: int
    residency: str
    family: FamilyReferences
    family_tables: FamilyTables
    layout: FamilyLayout
    transitions: list[Transition]
    selected_module: Module
    field_search: str
    module_exists: bool
    fields: tuple[WireField, ...]


@dataclass(frozen=True)
class TrajectoryValues:
    waves: tuple[int, ...]
    people: tuple[tuple[int, tuple[int, ...]], ...]


@dataclass(frozen=True)
class CohortData:
    filters: Filters
    history: CohortSummary
    follow_wave: int
    selected_state: EmploymentState | None
    conditions: tuple[str, ...]
    records: tuple[CohortObservation, ...]
    record_count: int
    page: int
    pages: int
    trajectory_data: TrajectoryValues
    predicate: PredicateData


@dataclass(frozen=True)
class VariablesData:
    filters: Filters
    search: str
    catalog_wave: str
    selected_module: str
    records: tuple[str, ...]
    total: int
    page: int
    pages: int


@dataclass(frozen=True)
class SavedCohortsData:
    filters: Filters


type PageData = OverviewData | PersonData | StoryData | HouseholdData | CohortData | VariablesData | SavedCohortsData
