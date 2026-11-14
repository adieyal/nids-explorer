from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from itertools import groupby

from explorer.modules.language import (
    Definition,
    Inferred,
    Path,
    PredicateDocumentError,
    RuleSyntaxError,
    Span,
    definition_from_document,
    definition_readings,
    definition_to_document,
    format_definition,
    parse_definition,
)
from explorer.modules.language import Issue as DefinitionIssue
from explorer.modules.language import ValidationReport as DefinitionReport

from ..domain.automatic import RawVariable, automatic_concept, needs_observations, observation_limit, parse_key
from ..domain.derived import (
    MAX_DEFINITION,
    InvalidField,
    Resolved,
    curated_concept,
    cycle,
    definition_inputs,
    derived_plan,
    from_sources,
    inferred,
    is_user_key,
    user_concept,
    user_key,
    user_title,
    wave_definition,
)
from ..domain.model import Concept, Kind, MissingReason, Source, SourceVariable, State
from ..domain.plan import ConceptValue, ValuePlan, value_plan
from ..domain.validation import Issue, Severity, validate
from ..domain.weights import WEIGHT_CONCEPTS, WeightKind, WeightPlan
from .dtos import (
    ConceptSummary,
    DefinitionCheck,
    Diagnostic,
    NewConcept,
    Status,
    StoredConcept,
    UserConceptSummary,
    ValidationReport,
)
from .errors import ConceptInUse, ConceptInvalid, ConceptNotFound, InvalidConceptRequest, WeightUnavailable
from .ports import ConceptRepository, ConceptValues, RawVariables, UserConceptStore, VariableCatalogue

MISSING_REASONS = frozenset(str(reason) for reason in MissingReason)
UNREADABLE = 'This concept was saved in a format this version cannot read.'
NOT_YOURS = 'Only your own concepts can be changed.'


def get_concept(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str) -> Concept:
    """The curated concept called `key`, else the user concept, else the automatic concept for the column it names."""
    return resolve(concepts, store, raw, key).concept


def resolve(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str, trail: tuple[str, ...] = ()
) -> Resolved:
    """The concept called `key` with its waves (docs/design/phase5.md §5.6 resolution order). `trail` holds the derived
    concepts being resolved that read it, outermost first. Raises `ConceptNotFound`, or `ConceptInvalid` for a derived
    concept whose definition can't be read or doesn't check."""
    for concept in concepts.all():
        if concept.key == key:
            return _curated(concepts, store, raw, concept, trail)
    if is_user_key(key):
        stored = store.get(key)
        if stored is None:
            raise ConceptNotFound(key)
        return _user(concepts, store, raw, stored, trail)
    column = parse_key(key)
    variables = tuple(variable for variable in raw.variables() if (variable.module, variable.column) == column)
    if not variables:
        raise ConceptNotFound(key)
    return from_sources(_automatic(raw, variables))


def list_concepts(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables) -> tuple[Concept, ...]:
    return tuple(_curated(concepts, store, raw, concept, ()).concept for concept in concepts.all())


def bound_waves(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str) -> tuple[int, ...]:
    return tuple(sorted(resolve(concepts, store, raw, key).waves))


def get_plan(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str, wave: int) -> ValuePlan:
    """A derived concept's plan in one of its waves carries a `DerivedPlan` over the plans of everything it reads."""
    resolved = resolve(concepts, store, raw, key)
    concept = resolved.concept
    if concept.definition is None or wave not in resolved.waves:
        return value_plan(concept, wave)
    definition = wave_definition(concept.definition, wave)
    if isinstance(definition, bool):
        always = 'yes' if definition else 'no'
        raise ConceptInvalid(key, (Diagnostic(f'{key} is always {always} in wave {wave}', key, None),))
    inputs = {
        (name, at): get_plan(concepts, store, raw, name, at)
        for name, at, *_ in definition_readings(definition, wave)  # a relative's reading shares the concept's plan
    }
    return derived_plan(concept, wave, definition, inputs)


def get_weight_plan(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, kind: WeightKind, wave: int
) -> WeightPlan:
    """The column that gives each person or household their weight of `kind` in `wave`. Raises `WeightUnavailable`
    when the weight concept has no source in `wave`."""
    plan = get_plan(concepts, store, raw, WEIGHT_CONCEPTS[kind], wave)
    if not plan.collected:
        raise WeightUnavailable(kind, wave)
    return WeightPlan(kind, wave, plan, kind is WeightKind.CROSS_SECTIONAL)


def get_values(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    values: ConceptValues,
    key: str,
    wave: int,
    persons: frozenset[int] | None,
) -> tuple[ConceptValue, ...]:
    plan = get_plan(concepts, store, raw, key, wave)
    return values.values(plan, persons) if plan.collected else ()


def search_concepts(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, text: str, limit: int
) -> tuple[ConceptSummary, ...]:
    """Up to `limit` concepts whose key or title, or for an automatic concept any wave's dictionary label, contains
    `text` ignoring case: curated concepts first, in file order, then valid user concepts by key, then automatic ones
    by module and column."""
    wanted = text.casefold()
    found = [
        _summary(_curated(concepts, store, raw, concept, ()))
        for concept in concepts.all()
        if wanted in f'{concept.key}\n{concept.title}'.casefold()
    ]
    for stored in store.all():
        if len(found) >= limit:
            break
        if wanted in f'{stored.key}\n{stored.title}'.casefold():
            try:
                found.append(_summary(_user(concepts, store, raw, stored, ())))
            except ConceptInvalid:
                continue
    for _, entries in groupby(raw.variables(), key=lambda variable: (variable.module, variable.column)):
        if len(found) >= limit:
            break
        variables = tuple(entries)
        if any(wanted in f'{variable.key}\n{variable.label}'.casefold() for variable in variables):
            found.append(_summary(from_sources(_automatic(raw, variables))))
    return tuple(found[:limit])


def get_source_variable(catalogue: VariableCatalogue, wave: int, source: Source) -> SourceVariable | None:
    entries = catalogue.variables({(source.module, source.column)})
    return next((entry for entry in entries if entry.wave == wave), None)


def validate_concepts(
    concepts: ConceptRepository, catalogue: VariableCatalogue, store: UserConceptStore, raw: RawVariables
) -> ValidationReport:
    """Curated concepts against the dictionary; a curated derived concept must also check, read no user concept and
    state the kind and entity its definition gives."""
    defined = concepts.all()
    columns = {
        (source.module, source.column)
        for concept in defined
        for binding in concept.bindings
        for source in binding.sources
    }
    issues = list(validate(defined, catalogue.variables(columns)))
    for concept in defined:
        if is_user_key(concept.key):
            issues.append(Issue(Severity.ERROR, concept.key, None, 'only user concepts have keys starting with "my."'))
        if concept.definition is None:
            continue
        try:
            _curated(concepts, store, raw, concept, ())
        except ConceptInvalid as error:
            issues.extend(Issue(Severity.ERROR, concept.key, None, issue.message) for issue in error.issues)
    return ValidationReport(
        tuple(issue for issue in issues if issue.severity is Severity.ERROR),
        tuple(issue for issue in issues if issue.severity is Severity.WARNING),
    )


def check_definition(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, text: str, key: str | None
) -> DefinitionCheck:
    """What `text` yields as the definition of a user concept; `key` is the concept being edited, which the definition
    may not read, directly or through other concepts."""
    if len(text) > MAX_DEFINITION:
        return _refused(Diagnostic(f'A definition has at most {MAX_DEFINITION} characters.', None, None))
    try:
        parsed = parse_definition(text)
    except RuleSyntaxError as error:
        return _refused(Diagnostic(error.message, None, Span(error.start, error.end)))
    return _check(concepts, store, raw, parsed.definition, parsed.spans, key)


def user_concepts(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables
) -> tuple[UserConceptSummary, ...]:
    """Every user concept in key order; one that can't be read or no longer checks is listed as invalid."""
    return tuple(_user_summary(concepts, store, raw, stored) for stored in store.all())


def create_concept(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    key: str,
    title: str,
    definition_text: str,
    unit: str | None,
    note: str,
) -> Concept:
    """Raises `InvalidConceptRequest` for a bad key, title or definition and `ConceptConflict` for a taken key."""
    checked_key = _field(user_key, key)
    checked_title = _field(user_title, title)
    document = _checked(concepts, store, raw, definition_text, checked_key)
    stored = store.add(NewConcept(checked_key, checked_title, unit, note, document))
    return _user(concepts, store, raw, stored, ()).concept


def update_concept(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    key: str,
    *,
    title: str | None,
    definition_text: str | None,
    unit: str | None,
    clear_unit: bool,
    note: str | None,
) -> Concept:
    """Changes the fields given (None leaves one as it is); `clear_unit` goes back to the inferred unit. The
    resulting definition must check, so an invalid concept is saved only with a definition that fixes it. Keys never
    change."""
    stored = _own(concepts, store, raw, key)
    if definition_text is None:
        try:
            definition_text = format_definition(definition_from_document(stored.definition))
        except PredicateDocumentError:
            raise InvalidConceptRequest(UNREADABLE) from None
    document = _checked(concepts, store, raw, definition_text, key)
    new = NewConcept(
        key,
        stored.title if title is None else _field(user_title, title),
        None if clear_unit else stored.unit if unit is None else unit,
        stored.note if note is None else note,
        document,
    )
    replaced = store.replace(key, new)
    if replaced is None:
        raise ConceptNotFound(key)
    return _user(concepts, store, raw, replaced, ()).concept


def delete_concept(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str) -> None:
    """Raises `ConceptInUse` while another user concept reads it."""
    _own(concepts, store, raw, key)
    dependents = tuple(stored.key for stored in store.all() if stored.key != key and key in _reads(stored))
    if dependents:
        raise ConceptInUse(key, dependents)
    if not store.remove(key):
        raise ConceptNotFound(key)


def _curated(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, concept: Concept, trail: tuple[str, ...]
) -> Resolved:
    if concept.definition is None:
        return from_sources(concept)
    found, depth, report = _infer(concepts, store, raw, concept.definition, (*trail, concept.key), curated=True)
    if found is None:
        raise ConceptInvalid(concept.key, _diagnostics(report.errors, None))
    resolved, issues = curated_concept(concept, found, depth)
    if resolved is None:
        raise ConceptInvalid(concept.key, _diagnostics(issues, None))
    return resolved


def _user(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    stored: StoredConcept,
    trail: tuple[str, ...],
) -> Resolved:
    try:
        definition = definition_from_document(stored.definition)
    except PredicateDocumentError:
        raise ConceptInvalid(stored.key, (Diagnostic(UNREADABLE, None, None),)) from None
    found, depth, report = _infer(concepts, store, raw, definition, (*trail, stored.key), curated=False)
    if found is None:
        spans = parse_definition(format_definition(definition)).spans
        raise ConceptInvalid(stored.key, _diagnostics(report.errors, spans))
    return user_concept(stored.key, stored.title, stored.unit, stored.note, definition, found, depth)


def _infer(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    definition: Definition,
    trail: tuple[str, ...],
    *,
    curated: bool,
) -> tuple[Inferred | None, int, DefinitionReport]:
    """Resolves the definition's inputs, then infers what it yields. `trail` ends with the concept being defined, if
    it has a key. An input that is in the trail (a cycle), invalid, or a user concept read by a curated one stops it;
    an input that doesn't exist is left for inference to report."""
    found: dict[str, Resolved] = {}
    issues: list[DefinitionIssue] = []
    for name in sorted(definition_inputs(definition)):
        if name in trail:
            issues.append(cycle(trail, name))
        elif curated and is_user_key(name):
            issues.append(DefinitionIssue(name, f'a curated concept cannot read the user concept {name}'))
        else:
            try:
                found[name] = resolve(concepts, store, raw, name, trail)
            except ConceptNotFound:
                continue
            except ConceptInvalid as error:
                issues.append(DefinitionIssue(name, str(error)))
    if issues:
        return None, 0, DefinitionReport(tuple(issues), ())
    return inferred(definition, found, MISSING_REASONS)


def _check(
    concepts: ConceptRepository,
    store: UserConceptStore,
    raw: RawVariables,
    definition: Definition,
    spans: Mapping[Path, Span],
    key: str | None,
) -> DefinitionCheck:
    trail = () if key is None else (key,)
    found, _, report = _infer(concepts, store, raw, definition, trail, curated=False)
    readable = format_definition(definition)
    errors, warnings = _diagnostics(report.errors, spans), _diagnostics(report.warnings, spans)
    if found is None:
        return DefinitionCheck(definition, readable, errors, warnings, None, None, None, (), None)
    states = tuple(State(state, label) for state, label in found.states) if found.kind is Kind.CATEGORY else None
    waves = tuple(sorted(found.waves))
    return DefinitionCheck(definition, readable, (), warnings, found.kind, found.unit, found.entity, waves, states)


def _refused(error: Diagnostic) -> DefinitionCheck:
    return DefinitionCheck(None, None, (error,), (), None, None, None, (), None)


def _checked(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, text: str, key: str) -> str:
    """The definition document for `text`; raises `InvalidConceptRequest` with the errors if it doesn't check."""
    check = check_definition(concepts, store, raw, text, key)
    if check.errors or check.definition is None:
        raise InvalidConceptRequest('The definition has errors.', check.errors)
    return definition_to_document(check.definition)


def _own(concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, key: str) -> StoredConcept:
    """The stored user concept called `key`. Raises `ConceptNotFound` if no concept has the key, and
    `InvalidConceptRequest` if it is a curated or automatic concept."""
    if not is_user_key(key):
        try:
            resolve(concepts, store, raw, key)
        except ConceptInvalid:
            pass  # it exists, so it is someone else's
        raise InvalidConceptRequest(NOT_YOURS)
    stored = store.get(key)
    if stored is None:
        raise ConceptNotFound(key)
    return stored


def _user_summary(
    concepts: ConceptRepository, store: UserConceptStore, raw: RawVariables, stored: StoredConcept
) -> UserConceptSummary:
    try:
        readable: str | None = format_definition(definition_from_document(stored.definition))
    except PredicateDocumentError:
        readable = None
    try:
        resolved = _user(concepts, store, raw, stored, ())
    except ConceptInvalid as error:
        return UserConceptSummary(
            stored.key, stored.title, None, stored.unit, None, (), Status.INVALID, error.issues, stored.updated,
            readable, stored.note,
        )  # fmt: skip
    concept = resolved.concept
    waves = tuple(sorted(resolved.waves))
    return UserConceptSummary(
        concept.key, concept.title, concept.kind, concept.unit, concept.entity, waves, Status.OK, (), stored.updated,
        readable, stored.note,
    )  # fmt: skip


def _reads(stored: StoredConcept) -> frozenset[str]:
    try:
        return definition_inputs(definition_from_document(stored.definition))
    except PredicateDocumentError:
        return frozenset()


def _field(rule: Callable[[str], str], text: str) -> str:
    try:
        return rule(text)
    except InvalidField as error:
        raise InvalidConceptRequest(str(error)) from None


def _diagnostics(issues: Iterable[DefinitionIssue], spans: Mapping[Path, Span] | None) -> tuple[Diagnostic, ...]:
    return tuple(
        Diagnostic(issue.message, issue.concept, None if spans is None or issue.path is None else spans.get(issue.path))
        for issue in issues
    )


def _automatic(raw: RawVariables, variables: tuple[RawVariable, ...]) -> Concept:
    observed = (
        {
            variable.wave: raw.observed(variable.module, variable.column, variable.wave, observation_limit(variable))
            for variable in variables
        }
        if needs_observations(variables)
        else {}
    )
    return automatic_concept(variables, observed)


def _summary(resolved: Resolved) -> ConceptSummary:
    concept = resolved.concept
    waves = tuple(sorted(resolved.waves))
    return ConceptSummary(concept.key, concept.title, concept.entity, concept.kind, concept.provenance, waves)
