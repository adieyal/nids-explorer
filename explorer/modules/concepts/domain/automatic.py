"""Automatic concepts: one raw survey column read as a concept, in every wave that has it, without harmonisation.

An automatic concept is keyed `<module>.<column>`. Each wave the column exists in is bound to that one column, with
the module as comparison group. Codes whose labels say the answer is missing are missing codes, and so are unlabelled
negative values (the NIDS non-response convention). The concept is a category when the column labels at least one
non-missing code and every other value observed in it is labelled; it is a number otherwise. A category's states are
its source codes written as text, labelled as the most recent wave labels them; waves whose labels differ (other than in
case or spacing) are named in the note.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from .model import Binding, Concept, FrozenMap, Kind, Provenance, Source, State, SurveyModule

NOT_HARMONISED = 'Not harmonised: labels may differ across waves.'
MISSING_WORDS = ('missing', 'refus', "don't know", 'not applicable', 'not asked', 'dead: no data')


@dataclass(frozen=True)
class RawVariable:
    """A column as the survey's variable dictionary describes it in one wave: the question and its code labels."""

    wave: int
    module: SurveyModule
    column: str
    label: str
    codes: FrozenMap[int, str]

    @property
    def key(self) -> str:
        return f'{self.module}.{self.column}'

    @property
    def states(self) -> dict[int, str]:
        """The labelled codes that are answers rather than missing codes."""
        return {code: label for code, label in self.codes.items() if not missing_label(label)}


def missing_label(label: str) -> bool:
    """Whether a code label says the answer is missing (the wording the legacy domain cards recognised)."""
    folded = label.casefold().replace('\N{RIGHT SINGLE QUOTATION MARK}', "'")
    return any(word in folded for word in MISSING_WORDS)


def parse_key(key: str) -> tuple[SurveyModule, str] | None:
    """The module and column an automatic concept key names, or None if it is not an automatic key."""
    module, dot, column = key.partition('.')
    if not dot or not column or module not in set(SurveyModule):
        return None
    return SurveyModule(module), column


def needs_observations(variables: Sequence[RawVariable]) -> bool:
    """Whether the kind depends on the values observed: only a column labelling some answer can be a category."""
    return any(variable.states for variable in variables)


def observation_limit(variable: RawVariable) -> int:
    """How many distinct observed values, largest first, decide the kind. One more than the labels means some value is
    unlabelled, and since the largest come first, an unlabelled non-negative value is among them if the column holds
    one."""
    return len(variable.codes) + 1


def unlabelled_negatives(variable: RawVariable, observed: Collection[float]) -> frozenset[int]:
    """The observed negative whole values the wave does not label: missing codes by the NIDS convention."""
    return frozenset(
        int(value) for value in observed if value < 0 and float(value).is_integer() and int(value) not in variable.codes
    )


def label_key(label: str) -> str:
    """A label as compared across waves: differences in case or spacing alone are not drift."""
    return ' '.join(label.split()).casefold()


def automatic_concept(variables: Sequence[RawVariable], observed: Mapping[int, Collection[float]]) -> Concept:
    """The automatic concept for one column, from its dictionary entries (one per wave, ascending).

    When `needs_observations`, `observed` holds for each wave the column's distinct non-blank values, or at least
    the `observation_limit` largest of them.
    """
    if not variables:
        raise ValueError('an automatic concept needs at least one dictionary entry')
    latest = variables[-1]
    stray = {variable.wave: unlabelled_negatives(variable, observed.get(variable.wave, ())) for variable in variables}
    category = needs_observations(variables) and all(
        all(
            float(value).is_integer() and (int(value) in variable.codes or int(value) in stray[variable.wave])
            for value in observed[variable.wave]
        )
        for variable in variables
    )
    bindings = tuple(_binding(variable, category, stray[variable.wave]) for variable in variables)
    states: tuple[State, ...] = ()
    note = NOT_HARMONISED
    if category:
        # Per code, each distinct label (compared by `label_key`) as the latest wave words it, with its waves.
        labels: dict[int, dict[str, tuple[str, list[int]]]] = {}
        latest_labels: dict[int, str] = {}
        for variable in variables:
            for code, label in variable.states.items():
                waves = labels.setdefault(code, {}).get(label_key(label), (label, []))[1]
                labels[code][label_key(label)] = (label, [*waves, variable.wave])
                latest_labels[code] = label
        states = tuple(State(str(code), latest_labels[code]) for code in sorted(labels))
        drift = [
            f'Code {code}: ' + ', '.join(f'{label!r} ({_waves(waves)})' for label, waves in by_label.values()) + '.'
            for code, by_label in sorted(labels.items())
            if len(by_label) > 1
        ]
        if drift:
            note = ' '.join([note, 'Labels differ by wave.', *drift])
    return Concept(
        key=latest.key,
        title=latest.label,
        entity=latest.module.entity,
        kind=Kind.CATEGORY if category else Kind.NUMBER,
        unit='',
        note=note,
        states=states,
        bindings=bindings,
        provenance=Provenance.AUTOMATIC,
    )


def _binding(variable: RawVariable, category: bool, stray: frozenset[int]) -> Binding:
    """For a category, the unlabelled negative values observed are missing codes too; a number reads them as values."""
    missing = frozenset(code for code, label in variable.codes.items() if missing_label(label))
    if category:
        missing |= stray
    codes = FrozenMap((code, str(code)) for code in variable.states) if category else FrozenMap[int, str]()
    source = Source(variable.module, variable.column, str(variable.module), missing, codes, FrozenMap())
    return Binding((variable.wave,), (source,), None, None)


def _waves(waves: list[int]) -> str:
    return ('wave ' if len(waves) == 1 else 'waves ') + ', '.join(str(wave) for wave in waves)
