"""A person's mother, father and partner in a wave, and whether they live with the person (docs/design/phase6.md §4.1).

`coresidence` is the reference semantics for the relation concepts `mother_coresidence`, `father_coresidence` and
`partner_coresidence`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class Relative(StrEnum):
    """Defined here until phase 6's P6-4 moves it into `language`, which kinship will then re-export."""

    MOTHER = 'mother'
    FATHER = 'father'
    PARTNER = 'partner'


class Coresidence(StrEnum):
    CO_RESIDENT = 'co_resident'
    IN_OTHER_HOUSEHOLD = 'in_other_household'
    ABSENT = 'absent'
    DECEASED = 'deceased'
    NO_PARTNER = 'no_partner'


type CoresidenceMissing = Literal['no_record', 'missing_code']

ABSENT_CODE = 77
PARTNER_ABSENT_CODES = frozenset({66, 77})
DECEASED_CODE = 44
NO_PARTNER_CODE = 0


@dataclass(frozen=True)
class RelativeLink:
    relative: Relative
    pid: int | None  # linked person, if any
    roster_code: int | None  # r_mthpid / r_fthpid / r_parhpid on the resident row when it is a code, not an ID
    hhid: int | None  # the relative's resident household in the wave
    deceased: bool  # the relative's outcome in the wave is a death outcome
    source: str  # 'individual_derived.best_mthpid', 'household_membership.r_parhpid', …


def coresidence(person_hhid: int | None, link: RelativeLink | None) -> Coresidence | CoresidenceMissing:
    """§4.1's table. `person_hhid` None: the person isn't resident ('no_record'); `link` None: nothing recorded."""
    if person_hhid is None:
        return 'no_record'
    if link is None:
        return 'missing_code'
    if link.pid is not None:
        if link.hhid == person_hhid:
            return Coresidence.CO_RESIDENT
        if link.hhid is not None:
            return Coresidence.IN_OTHER_HOUSEHOLD
        return Coresidence.DECEASED if link.deceased else Coresidence.ABSENT
    partner = link.relative is Relative.PARTNER
    if link.roster_code in (PARTNER_ABSENT_CODES if partner else {ABSENT_CODE}):
        return Coresidence.ABSENT
    if link.roster_code == DECEASED_CODE:
        return Coresidence.DECEASED
    if partner and link.roster_code == NO_PARTNER_CODE:
        return Coresidence.NO_PARTNER
    return 'missing_code'
