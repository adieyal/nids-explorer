"""Derived concepts (docs/adr/0014-derived-concepts.md, docs/design/phase5.md §5): user keys and titles, inference
against the inputs, nesting depth and cycles, and value plans that evaluate a definition over its inputs' plans."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import re
from typing import assert_never

from explorer.modules.language import (
    WAVES,
    Bins,
    ConceptTerms,
    Definition,
    Flag,
    Formula,
    Inferred,
    Issue,
    Recode,
    ValidationReport,
    concepts_read,
    ground,
    infer,
    value_concepts,
)

from .model import Concept, FrozenMap, Provenance, State
from .plan import DerivedPlan, ValuePlan

USER_PREFIX = 'my.'
USER_KEY = re.compile(r'my\.[a-z][a-z0-9_]*')
MAX_KEY = 48
MAX_TITLE = 80
MAX_DEFINITION = 4000
MAX_DEPTH = 4


class InvalidField(ValueError):
    """A user concept's key or title breaks the rules of §5.6."""


@dataclass(frozen=True)
class Resolved:
    """A concept with the waves it is collected in. `depth` counts the derived concepts on the longest path down to
    concepts read from sources: 0 for those, 1 for a derived concept reading only them."""

    concept: Concept
    waves: frozenset[int]
    depth: int


def is_user_key(key: str) -> bool:
    return key.startswith(USER_PREFIX)


def user_key(text: str) -> str:
    """`text` if it is a valid user concept key; raises `InvalidField`. Keys are never trimmed or changed."""
    if len(text) > MAX_KEY or not USER_KEY.fullmatch(text):
        raise InvalidField(
            f'A concept key is "my." and a lowercase letter, then lowercase letters, digits or underscores, '
            f'at most {MAX_KEY} characters in all.'
        )
    return text


def user_title(text: str) -> str:
    """`text` without surrounding spaces; raises `InvalidField` if that is empty or longer than 80 characters."""
    title = text.strip()
    if not 1 <= len(title) <= MAX_TITLE:
        raise InvalidField(f'Use a title between 1 and {MAX_TITLE} characters.')
    return title


def from_sources(concept: Concept) -> Resolved:
    """A curated or automatic concept read from survey sources, or a relation concept read from the household graph
    in every wave."""
    if concept.relation is not None:
        return Resolved(concept, frozenset(WAVES), 0)
    return Resolved(concept, frozenset(wave for binding in concept.bindings for wave in binding.waves), 0)


def definition_inputs(definition: Definition) -> frozenset[str]:
    """Every concept the definition names, in any wave."""
    match definition:
        case Formula(expression):
            return value_concepts(expression)
        case Flag(predicate):
            return concepts_read(predicate)
        case Recode(concept) | Bins(concept):
            return frozenset({concept})
        case _:
            assert_never(definition)


def terms(resolved: Resolved) -> ConceptTerms:
    concept = resolved.concept
    states = frozenset(state.key for state in concept.states)
    return ConceptTerms(concept.key, concept.kind, concept.entity, concept.unit, states, resolved.waves)


def cycle(trail: tuple[str, ...], key: str) -> Issue:
    """The issue for reading `key` while resolving `trail`, which already holds it."""
    path = (*trail[trail.index(key) :], key)
    return Issue(key, f'{key} reads itself: {" → ".join(path)}')


def inferred(
    definition: Definition, inputs: Mapping[str, Resolved], missing_reasons: frozenset[str]
) -> tuple[Inferred | None, int, ValidationReport]:
    """What the definition yields over the inputs that exist, with its depth; `None` with the errors that stop it.
    An input absent from `inputs` is reported as an unknown concept."""
    result, report = infer(definition, {key: terms(entry) for key, entry in inputs.items()}, missing_reasons)
    depth = 1 + max((entry.depth for entry in inputs.values()), default=0)
    if depth > MAX_DEPTH:
        nested = Issue(None, f'derived concepts may read other derived concepts at most {MAX_DEPTH} deep')
        return None, depth, ValidationReport((*report.errors, nested), report.warnings)
    return result, depth, report


def user_concept(
    key: str, title: str, unit: str | None, note: str, definition: Definition, found: Inferred, depth: int
) -> Resolved:
    """A user concept: kind, entity and states as inferred; `unit` overrides the inferred unit unless it is None."""
    concept = Concept(
        key=key,
        title=title,
        entity=found.entity,
        kind=found.kind,
        unit=found.unit if unit is None else unit,
        note=note,
        states=_states(found),
        bindings=(),
        provenance=Provenance.USER,
        definition=definition,
    )
    return Resolved(concept, found.waves, depth)


def curated_concept(concept: Concept, found: Inferred, depth: int) -> tuple[Resolved | None, tuple[Issue, ...]]:
    """A curated derived concept states its kind and entity, which must match the inferred ones; its states are
    inferred and its unit is the one it states."""
    issues = tuple(
        Issue(concept.key, f'{concept.key} states {name} {stated}, but its definition gives {found_value}')
        for name, stated, found_value in (
            ('kind', concept.kind, found.kind),
            ('entity', concept.entity, found.entity),
        )
        if stated is not found_value
    )
    if issues:
        return None, issues
    return Resolved(replace(concept, states=_states(found)), found.waves, depth), ()


def wave_definition(definition: Definition, wave: int) -> Definition | bool:
    """The definition as evaluated in `wave`: a flag's predicate ground for the wave (`True` or `False` when it grounds
    to a constant); other forms unchanged."""
    if isinstance(definition, Flag):
        grounded = ground(definition.predicate, wave)
        return grounded if isinstance(grounded, bool) else Flag(grounded)
    return definition


def derived_plan(
    concept: Concept, wave: int, definition: Definition, inputs: Mapping[tuple[str, int], ValuePlan]
) -> ValuePlan:
    """How a derived concept is read in one of its waves: through `definition` (already for this wave, see
    `wave_definition`) over the plans of every reading it makes. Outside its waves, `value_plan` gives the plan of a
    concept that is not collected."""
    derivation = DerivedPlan(definition, FrozenMap(inputs))
    return ValuePlan(concept.key, wave, concept.entity, concept.kind, (), None, None, derivation=derivation)


def _states(found: Inferred) -> tuple[State, ...]:
    return tuple(State(key, label) for key, label in found.states)
