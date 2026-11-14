from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PersonEntry:
    """`gender` is the person's latest recorded `best_gen` code; the use case maps it through the gender concept's
    codes. `born` is the latest `best_dob_y` within 1880–2016, else None. `waves` are the waves with a record."""

    pid: int
    gender: int | None
    born: int | None
    waves: tuple[int, ...]


@dataclass(frozen=True)
class HouseholdEntry:
    wave: int
    hhid: int
    residents: int | None


@dataclass(frozen=True)
class ColumnEntry:
    """One `(module, column)` of the variable dictionary, with its latest wave's label."""

    module: str
    column: str
    label: str
    waves: tuple[int, ...]
