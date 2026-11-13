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
    Kind,
    Source,
    State,
)

CONCEPT_KEYS = frozenset({'key', 'title', 'entity', 'kind', 'unit', 'note', 'states', 'binding'})
BINDING_KEYS = frozenset({'waves', 'sources', 'missing', 'codes', 'dropped', 'min', 'max'})
SOURCE_KEYS = frozenset({'module', 'column', 'group'})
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
    )


def _state(raw: object, where: str) -> State:
    entry = _table(raw, f'{where} state')
    _check_keys(entry, STATE_KEYS, f'{where} state')
    return State(_text(entry, 'key', f'{where} state'), _text(entry, 'label', f'{where} state'))


def _binding(raw: object, kind: Kind, where: str) -> Binding:
    entry = _table(raw, where)
    _check_keys(entry, BINDING_KEYS, where)
    if kind is Kind.CATEGORY:
        if 'min' in entry or 'max' in entry:
            raise ConceptDefinitionError(f'{where}: category concepts have no range')
        codes = {
            _code(code, where): _str(state, f'{where} code {code}')
            for code, state in _table(_required(entry, 'codes', where), f'{where} codes').items()
        }
    elif 'codes' in entry:
        raise ConceptDefinitionError(f'{where}: only category concepts map codes')
    else:
        codes = {}
    waves = tuple(_int(wave, f'{where} waves') for wave in _list(_required(entry, 'waves', where), f'{where} waves'))
    sources = tuple(_source(source, where) for source in _list(_required(entry, 'sources', where), f'{where} sources'))
    if not waves or not sources:
        raise ConceptDefinitionError(f'{where}: waves and sources must not be empty')
    missing = frozenset(
        _int(code, f'{where} missing') for code in _list(_required(entry, 'missing', where), f'{where} missing')
    )
    reasons = _table(entry.get('dropped', {}), f'{where} dropped')
    dropped = {_code(code, where): _text(reasons, code, f'{where} dropped') for code in reasons}
    return Binding(
        waves=waves,
        sources=sources,
        missing=missing,
        codes=codes,
        dropped=dropped,
        minimum=_number(entry, 'min', where),
        maximum=_number(entry, 'max', where),
    )


def _source(raw: object, where: str) -> Source:
    entry = _table(raw, f'{where} source')
    _check_keys(entry, SOURCE_KEYS, f'{where} source')
    return Source(*(_text(entry, name, f'{where} source') for name in ('module', 'column', 'group')))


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


def _choice[E: (Kind, Entity)](kind: type[E], entry: Mapping[str, object], name: str, where: str) -> E:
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
