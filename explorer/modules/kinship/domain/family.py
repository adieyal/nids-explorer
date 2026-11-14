"""Household family graphs from same-wave PID links and explicit roster roles (moved from legacy `family.py`).

The graph keeps every recorded claim as evidence and states its doubts as notes: self-links, conflicting parent IDs,
differing marital statuses, partner claims that disagree with the head's role, and households without a unique head.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

ROSTER = 'household_membership'
DERIVED = 'individual_derived'
MAXIMUM_AGE = 130

# The codebooks `build_family_graph` reads, as (module, field).
LABELLED_FIELDS: tuple[tuple[str, str], ...] = (
    (ROSTER, 'r_gen'),
    (ROSTER, 'r_pres'),
    (ROSTER, 'r_relhead'),
    (ROSTER, 'r_marstt'),
    (ROSTER, 'r_mar'),
    (ROSTER, 'r_mthpid'),
    (ROSTER, 'r_fthpid'),
    (ROSTER, 'r_parhpid'),
    (DERIVED, 'best_marstt'),
    (DERIVED, 'best_mthpid'),
    (DERIVED, 'best_fthpid'),
)

type Labels = Mapping[tuple[str, str], Mapping[int, str]]


class LinkKind(StrEnum):
    MOTHER = 'mother'
    FATHER = 'father'
    MARRIED = 'married'
    COHABITING = 'cohabiting'
    PARTNER = 'partner'
    HEAD = 'head'


class Marriage(StrEnum):
    MARRIED = 'married'
    COHABITING = 'cohabiting'
    OTHER = 'other'
    UNKNOWN = 'unknown'


@dataclass(frozen=True)
class RosterRow:
    """One household_membership row of the household, with the person's person_wave fields for the same wave."""

    pid: int
    r_pres: int | None
    r_relhead: int | None
    r_gen: int | None
    best_age_yrs: int | None
    r_mthpid: int | None
    r_fthpid: int | None
    r_parhpid: int | None
    r_marstt: int | None
    r_mar: int | None
    best_mthpid: int | None
    best_fthpid: int | None
    best_marstt: int | None


@dataclass(frozen=True)
class Relationship:
    """What a recorded value says about a relative: a person (`indexed` when they have a person page) or a label."""

    pid: int | None
    label: str
    indexed: bool = False


@dataclass(frozen=True)
class FamilyNode:
    pid: int
    age: int | None
    gender: str
    residency: str
    head_role: str
    marital_status: str
    in_roster: bool
    in_selection: bool
    indexed: bool


@dataclass(frozen=True)
class Evidence:
    """One recorded value behind a link (legacy `Reading`; the wire keeps these field names)."""

    person: int
    field: str
    raw: str
    relationship: Relationship


@dataclass(frozen=True)
class FamilyLink:
    source: int
    target: int
    kind: LinkKind
    label: str
    evidence: tuple[Evidence, ...]
    generations: int | None = 1


@dataclass(frozen=True)
class FamilyGraph:
    nodes: tuple[FamilyNode, ...]
    links: tuple[FamilyLink, ...]
    readings: tuple[Evidence, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class FamilyMember:
    node: FamilyNode
    mother: tuple[Evidence, ...]
    father: tuple[Evidence, ...]
    partner: Evidence
    marriage: Marriage
    marital_reading: Evidence
    head_code: int | None


def display(value: int | None, codes: Mapping[int, str] | None = None) -> str:
    if value is None:
        return 'Not recorded'
    return codes.get(value, str(value)) if codes else str(value)


def usable_integer(value: int | None, maximum: int) -> int | None:
    return None if value is None or value < 0 or value > maximum else value


def relationship(value: int | None, codes: Mapping[int, str], indexed: frozenset[int]) -> Relationship:
    """A labelled code, else a positive value as a person, else 'Not recorded' or an unlabelled code."""
    if value is not None and value in codes:
        return Relationship(None, codes[value])
    if value is not None and value > 0:
        return Relationship(value, f'Person {value}', value in indexed)
    return Relationship(None, 'Not recorded' if value is None else f'Unlabelled code {value}')


def linked_pids(rows: Sequence[RosterRow]) -> frozenset[int]:
    """Every positive value of the relative-ID fields: the people whose person pages a graph of `rows` may link."""
    values = (
        value for row in rows for value in (row.r_mthpid, row.r_fthpid, row.r_parhpid, row.best_mthpid, row.best_fthpid)
    )
    return frozenset(value for value in values if value is not None and value > 0)


def build_family_graph(
    wave: int, rows: Sequence[RosterRow], labels: Labels, indexed: frozenset[int], residents_only: bool = True
) -> FamilyGraph:
    """The family graph of one household-wave from its roster `rows` in pid order. `labels` holds every codebook in
    `LABELLED_FIELDS`; `indexed` the linked people with a person page. With `residents_only` non-residents stay in
    the graph but outside the selection."""

    def reading(pid: int, module: str, field: str, value: int | None) -> Evidence:
        return Evidence(
            pid, module + '.' + field, display(value), relationship(value, labels[(module, field)], indexed)
        )

    records: dict[int, FamilyMember] = {}
    for row in rows:
        pid = row.pid
        # Wave 4 replaced r_marstt with r_mar; the derived status is a fallback.
        marital_field = 'r_mar' if wave == 4 else 'r_marstt'
        marital_raw = row.r_mar if wave == 4 else row.r_marstt
        marital_code = marital_raw
        if marital_code is not None and marital_code > 0:
            marital_source = ROSTER + '.' + marital_field
            marital_label = display(marital_raw, labels[(ROSTER, marital_field)])
            if marital_code == 1:
                marriage = Marriage.MARRIED
            elif marital_code == 2:
                marriage = Marriage.COHABITING
            else:
                marriage = Marriage.UNKNOWN if wave == 4 else Marriage.OTHER
        else:
            marital_source = DERIVED + '.best_marstt'
            marital_raw = row.best_marstt
            marital_code = row.best_marstt
            marital_label = display(row.best_marstt, labels[(DERIVED, 'best_marstt')])
            if marital_code == 1:
                marriage = Marriage.MARRIED
            elif marital_code == 2:
                marriage = Marriage.COHABITING
            else:
                marriage = Marriage.OTHER if marital_code in (3, 4, 5) else Marriage.UNKNOWN
        node = FamilyNode(
            pid,
            usable_integer(row.best_age_yrs, MAXIMUM_AGE),
            display(row.r_gen, labels[(ROSTER, 'r_gen')]),
            'Resident' if row.r_pres == 1 else 'Roster: ' + display(row.r_pres, labels[(ROSTER, 'r_pres')]),
            display(row.r_relhead, labels[(ROSTER, 'r_relhead')]),
            marital_label,
            True,
            row.r_pres == 1 or not residents_only,
            True,
        )
        records[pid] = FamilyMember(
            node,
            (reading(pid, DERIVED, 'best_mthpid', row.best_mthpid), reading(pid, ROSTER, 'r_mthpid', row.r_mthpid)),
            (reading(pid, DERIVED, 'best_fthpid', row.best_fthpid), reading(pid, ROSTER, 'r_fthpid', row.r_fthpid)),
            reading(pid, ROSTER, 'r_parhpid', row.r_parhpid),
            marriage,
            Evidence(pid, marital_source, display(marital_raw), Relationship(None, marital_label)),
            row.r_relhead,
        )

    nodes = {pid: member.node for pid, member in records.items() if member.node.in_selection}
    readings: list[Evidence] = []
    notes: list[str] = []
    links: dict[tuple[int, int, LinkKind], list[Evidence]] = {}
    partners: dict[tuple[int, int], list[Evidence]] = {}

    def include(pid: int, indexed: bool = True) -> None:
        if pid not in nodes:
            nodes[pid] = (
                records[pid].node
                if pid in records
                else FamilyNode(
                    pid,
                    None,
                    'Not recorded',
                    'Outside this household roster',
                    'Linked relative',
                    'Not recorded',
                    False,
                    False,
                    indexed,
                )
            )

    for member in records.values():
        if not member.node.in_selection:
            continue
        pid = member.node.pid
        for kind, claims in ((LinkKind.MOTHER, member.mother), (LinkKind.FATHER, member.father)):
            readings.extend(claims)
            targets = {claim.relationship.pid for claim in claims if claim.relationship.pid is not None}
            if len(targets) > 1:
                notes.append(
                    f'Person {pid} has different {kind.value} IDs in the roster and derived file; '
                    'both recorded links are shown.'
                )
            for claim in claims:
                parent = claim.relationship.pid
                if parent is None:
                    continue
                if parent == pid:
                    notes.append(f'Person {pid} is recorded as their own {kind.value}; this self-link is omitted.')
                    continue
                include(parent, claim.relationship.indexed)
                links.setdefault((parent, pid, kind), []).append(claim)
        claim = member.partner
        readings.append(claim)
        partner = claim.relationship.pid
        if partner is not None:
            if partner == pid:
                notes.append(f'Person {pid} is recorded as their own partner; this self-link is omitted.')
            else:
                include(partner, claim.relationship.indexed)
                pair = (min(pid, partner), max(pid, partner))
                partners.setdefault(pair, []).append(claim)

    edges = [
        FamilyLink(parent, child, kind, kind.value.title(), tuple(evidence))
        for (parent, child, kind), evidence in links.items()
    ]
    for (first, second), evidence in partners.items():
        statuses = {records[pid].marriage for pid in (first, second) if pid in records} - {Marriage.UNKNOWN}
        if statuses == {Marriage.MARRIED}:
            kind, label = LinkKind.MARRIED, 'Married'
        elif statuses == {Marriage.COHABITING}:
            kind, label = LinkKind.COHABITING, 'Living together'
        else:
            kind, label = LinkKind.PARTNER, 'Spouse / partner'
            if len(statuses) > 1:
                notes.append(
                    f'People {first} and {second} have differing marital statuses; their partner link is shown '
                    'without classifying it as marriage.'
                )
        # Retain status evidence alongside the PID claim, not just a derived label.
        status_evidence = list(evidence)
        for pid in (first, second):
            if pid in records:
                status_evidence.append(records[pid].marital_reading)
        edges.append(FamilyLink(first, second, kind, label, tuple(status_evidence), 0))

    # Roster roles help connect otherwise isolated relatives (e.g. grandchildren
    # whose parents' IDs are absent). They are always dotted, explicitly labelled.
    heads = [member for member in records.values() if member.head_code == 1]
    if len(heads) == 1:
        head = heads[0].node.pid
        adjacency: dict[int, set[int]] = {pid: set() for pid in nodes}
        for edge in edges:
            adjacency.setdefault(edge.source, set()).add(edge.target)
            adjacency.setdefault(edge.target, set()).add(edge.source)

        def connected_to_head() -> set[int]:
            found = {head}
            pending = [head]
            while pending:
                for neighbor in adjacency.get(pending.pop(), set()) - found:
                    found.add(neighbor)
                    pending.append(neighbor)
            return found

        for member in records.values():
            pid = member.node.pid
            head_code = member.head_code
            if not member.node.in_selection or head_code is None or head_code <= 0:
                continue
            if head_code not in range(3, 31):
                continue
            if head_code in (3, 30):
                if any(
                    edge.kind in (LinkKind.MARRIED, LinkKind.COHABITING, LinkKind.PARTNER)
                    and {edge.source, edge.target} == {head, pid}
                    for edge in edges
                ):
                    continue
                if any(
                    records[person].partner.relationship.pid not in (None, other)
                    for person, other in ((pid, head), (head, pid))
                ):
                    notes.append(
                        f'Person {pid} is reported as a spouse/partner of head {head}, while partner-ID fields point '
                        'to other people; the dotted head relationship is retained separately.'
                    )
            elif pid in connected_to_head():
                continue
            include(head)
            source, target = head, pid
            generations: int | None = 2 if head_code in (13, 14) else (3 if head_code in (21, 22) else 1)
            if head_code in (8, 9, 10, 11, 14, 15, 18, 21):
                source, target = pid, head
            if head_code in (3, 12, 17, 20, 30):
                generations = 0
            if head_code in (23, 24, 25, 26):
                generations = None
            label = member.node.head_role + ' of head'
            role = Evidence(pid, ROSTER + '.r_relhead', str(head_code), Relationship(head, label))
            readings.append(role)
            edges.append(FamilyLink(source, target, LinkKind.HEAD, label, (role,), generations))
            adjacency.setdefault(head, set()).add(pid)
            adjacency.setdefault(pid, set()).add(head)
    elif nodes:
        notes.append(
            'No unique resident head is recorded; relationships to the head are not attached to an assumed person.'
        )
    return FamilyGraph(
        tuple(nodes[pid] for pid in sorted(nodes)), tuple(edges), tuple(readings), tuple(dict.fromkeys(notes))
    )
