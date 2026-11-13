"""Built-in person domains: named, ordered lists of curated concept keys."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Domain(StrEnum):
    EDUCATION = 'education'
    FAMILY = 'family'
    WORK = 'work'
    FINANCES = 'finances'
    HEALTH = 'health'
    HOUSING = 'housing'


@dataclass(frozen=True)
class DomainDefinition:
    key: Domain
    title: str
    description: str
    concepts: tuple[str, ...]


BUILT_IN_DOMAINS: tuple[DomainDefinition, ...] = (
    DomainDefinition(
        Domain.EDUCATION,
        'Education',
        'Qualifications and completed study.',
        ('highest_education', 'completed_tertiary'),
    ),
    DomainDefinition(
        Domain.FAMILY,
        'Family and household',
        'Relationships and the household around this person.',
        ('household_residents', 'marital_status'),
    ),
    DomainDefinition(
        Domain.WORK,
        'Work',
        'Employment, working time and earnings.',
        ('employment_status', 'weekly_work_hours', 'monthly_take_home_pay'),
    ),
    DomainDefinition(
        Domain.FINANCES,
        'Finances',
        'Household resources and the individual balance sheet.',
        ('household_income', 'household_spending', 'net_worth'),
    ),
    DomainDefinition(
        Domain.HEALTH,
        'Health and wellbeing',
        'Reported health, a recorded measurement and life satisfaction.',
        ('perceived_health', 'systolic_blood_pressure', 'life_satisfaction'),
    ),
    DomainDefinition(
        Domain.HOUSING,
        'Housing and services',
        'Space, electricity and the household water supply.',
        ('household_rooms', 'electricity_access', 'main_water_source'),
    ),
)


def built_in(domain: Domain) -> DomainDefinition:
    return next(definition for definition in BUILT_IN_DOMAINS if definition.key is domain)
