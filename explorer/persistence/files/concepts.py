"""Reads curated concept definitions from TOML into concept values."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import tomllib

from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptDefinitionError,
    Entity,
    FrozenMap,
    Kind,
    Source,
    State,
    SurveyModule,
)
from explorer.modules.language import Definition, Relative, RuleSyntaxError, parse_definition

CONCEPT_KEYS = frozenset(
    {'key', 'title', 'entity', 'kind', 'unit', 'note', 'states', 'binding', 'buckets', 'definition', 'relation'}
)
BINDING_KEYS = frozenset({'waves', 'source', 'min', 'max'})
SOURCE_KEYS = frozenset({'module', 'column', 'group', 'missing', 'codes', 'dropped', 'skip_null'})
STATE_KEYS = frozenset({'key', 'label'})


class TomlConceptRepository:
    """Parses the file once, when constructed."""

    def __init__(self, path: Path) -> None:
        with path.open('rb') as handle:
            try:
                document = tomllib.load(handle)
            except tomllib.TOMLDecodeError as error:
                raise ConceptDefinitionError(f'{path}: {error}') from error
        self._concepts = parse_concepts(document)

    def all(self) -> tuple[Concept, ...]:
        return self._concepts


def parse_concepts(document: Mapping[str, object]) -> tuple[Concept, ...]:
    _check_keys(document, frozenset({'concept'}), 'file')
    return tuple(_concept(entry) for entry in _list(document.get('concept', []), 'concept'))


def _concept(raw: object) -> Concept:
    entry = _table(raw, 'concept')
    _check_keys(entry, CONCEPT_KEYS, 'concept')
    key = _text(entry, 'key', 'concept')
    where = f'concept {key!r}'
    kind = _choice(Kind, entry, 'kind', where)
    if 'relation' in entry:
        return _related(entry, key, kind, where)
    if 'definition' in entry:
        return _derived(entry, key, kind, where)
    if kind is Kind.CATEGORY:
        states = tuple(_state(state, where) for state in _list(_required(entry, 'states', where), f'{where} states'))
    elif 'states' in entry:
        raise ConceptDefinitionError(f'{where}: only category concepts have states')
    else:
        states = ()
    bindings = tuple(
        _binding(binding, kind, f'{where} binding')
        for binding in _list(_required(entry, 'binding', where), f'{where} binding')
    )
    return Concept(
        key=key,
        title=_text(entry, 'title', where),
        entity=_choice(Entity, entry, 'entity', where),
        kind=kind,
        unit=_optional_text(entry, 'unit', where),
        note=_optional_text(entry, 'note', where),
        states=states,
        bindings=bindings,
        buckets=tuple(_edge(edge, f'{where} buckets') for edge in _list(entry.get('buckets', []), f'{where} buckets')),
    )


def _derived(entry: Mapping[str, object], key: str, kind: Kind, where: str) -> Concept:
    """A curated derived concept: a definition instead of bindings; its states are inferred from the definition
    (docs/design/phase5.md §5.6)."""
    for name in ('states', 'binding'):
        if name in entry:
            raise ConceptDefinitionError(f'{where}: a derived concept has no {name!r}; its definition gives them')
    return Concept(
        key=key,
        title=_text(entry, 'title', where),
        entity=_choice(Entity, entry, 'entity', where),
        kind=kind,
        unit=_optional_text(entry, 'unit', where),
        note=_optional_text(entry, 'note', where),
        states=(),
        bindings=(),
        buckets=tuple(_edge(edge, f'{where} buckets') for edge in _list(entry.get('buckets', []), f'{where} buckets')),
        definition=_definition(_text(entry, 'definition', where), where),
    )


def _related(entry: Mapping[str, object], key: str, kind: Kind, where: str) -> Concept:
    """A curated relation concept: a relation instead of bindings, with its states stated (docs/design/phase6.md
    §4.1)."""
    for name in ('definition', 'binding', 'buckets', 'unit'):
        if name in entry:
            raise ConceptDefinitionError(f'{where}: a relation concept has no {name!r}')
    if kind is not Kind.CATEGORY:
        raise ConceptDefinitionError(f'{where}: a relation concept is a category')
    return Concept(
        key=key,
        title=_text(entry, 'title', where),
        entity=_choice(Entity, entry, 'entity', where),
        kind=kind,
        unit='',
        note=_optional_text(entry, 'note', where),
        states=tuple(_state(state, where) for state in _list(_required(entry, 'states', where), f'{where} states')),
        bindings=(),
        relation=_choice(Relative, entry, 'relation', where),
    )


def _definition(text: str, where: str) -> Definition:
    try:
        return parse_definition(text).definition
    except RuleSyntaxError as error:
        raise ConceptDefinitionError(f'{where} definition: {error.message} at {error.start}') from None


def _state(raw: object, where: str) -> State:
    entry = _table(raw, f'{where} state')
    _check_keys(entry, STATE_KEYS, f'{where} state')
    return State(_text(entry, 'key', f'{where} state'), _text(entry, 'label', f'{where} state'))


def _binding(raw: object, kind: Kind, where: str) -> Binding:
    entry = _table(raw, where)
    _check_keys(entry, BINDING_KEYS, where)
    if kind is Kind.CATEGORY and ('min' in entry or 'max' in entry):
        raise ConceptDefinitionError(f'{where}: category concepts have no range')
    waves = tuple(_int(wave, f'{where} waves') for wave in _list(_required(entry, 'waves', where), f'{where} waves'))
    sources = tuple(
        _source(source, kind, f'{where} source')
        for source in _list(_required(entry, 'source', where), f'{where} source')
    )
    if not waves or not sources:
        raise ConceptDefinitionError(f'{where}: waves and sources must not be empty')
    return Binding(
        waves=waves,
        sources=sources,
        minimum=_number(entry, 'min', where),
        maximum=_number(entry, 'max', where),
    )


def _source(raw: object, kind: Kind, where: str) -> Source:
    entry = _table(raw, where)
    _check_keys(entry, SOURCE_KEYS, where)
    if kind is Kind.CATEGORY:
        codes = FrozenMap(
            (_code(code, where), _str(state, f'{where} code {code}'))
            for code, state in _table(_required(entry, 'codes', where), f'{where} codes').items()
        )
    elif 'codes' in entry:
        raise ConceptDefinitionError(f'{where}: only category concepts map codes')
    else:
        codes = FrozenMap()
    missing = frozenset(
        _int(code, f'{where} missing') for code in _list(_required(entry, 'missing', where), f'{where} missing')
    )
    reasons = _table(entry.get('dropped', {}), f'{where} dropped')
    return Source(
        module=_choice(SurveyModule, entry, 'module', where),
        column=_text(entry, 'column', where),
        group=_text(entry, 'group', where),
        missing=missing,
        codes=codes,
        dropped=FrozenMap((_code(code, where), _text(reasons, code, f'{where} dropped')) for code in reasons),
        skip_null=_flag(entry, 'skip_null', where),
    )


def _check_keys(entry: Mapping[str, object], allowed: frozenset[str], where: str) -> None:
    unknown = set(entry) - allowed
    if unknown:
        raise ConceptDefinitionError(f'{where}: unknown keys {sorted(unknown)}')


def _required(entry: Mapping[str, object], name: str, where: str) -> object:
    if name not in entry:
        raise ConceptDefinitionError(f'{where}: {name!r} is required')
    return entry[name]


def _text(entry: Mapping[str, object], name: str, where: str) -> str:
    value = _str(_required(entry, name, where), f'{where} {name}')
    if not value:
        raise ConceptDefinitionError(f'{where}: {name!r} must not be empty')
    return value


def _optional_text(entry: Mapping[str, object], name: str, where: str) -> str:
    return _str(entry[name], f'{where} {name}') if name in entry else ''


def _choice[E: (Kind, Entity, SurveyModule, Relative)](
    kind: type[E], entry: Mapping[str, object], name: str, where: str
) -> E:
    value = _text(entry, name, where)
    try:
        return kind(value)
    except ValueError:
        raise ConceptDefinitionError(
            f'{where}: {name} {value!r} is not one of {[str(item) for item in kind]}'
        ) from None


def _number(entry: Mapping[str, object], name: str, where: str) -> float | None:
    if name not in entry:
        return None
    value = entry[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConceptDefinitionError(f'{where}: {name} must be a number')
    return float(value)


def _flag(entry: Mapping[str, object], name: str, where: str) -> bool:
    if name not in entry:
        return False
    value = entry[name]
    if not isinstance(value, bool):
        raise ConceptDefinitionError(f'{where}: {name} must be true or false')
    return value


def _edge(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConceptDefinitionError(f'{where}: {value!r} is not a number')
    return float(value)


def _code(code: str, where: str) -> int:
    try:
        return int(code)
    except ValueError:
        raise ConceptDefinitionError(f'{where}: code {code!r} is not an integer') from None


def _int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConceptDefinitionError(f'{where}: {value!r} is not an integer')
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ConceptDefinitionError(f'{where}: {value!r} is not a string')
    return value


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise ConceptDefinitionError(f'{where}: expected a list')
    return value


def _table(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ConceptDefinitionError(f'{where}: expected a table')
    return value
