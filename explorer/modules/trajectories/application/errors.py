class PersonNotFound(LookupError):
    """The person has no `person_wave` row in any wave."""


class WeightsUnavailable(ValueError):
    """The weights asked for don't describe this trajectory (the reason is the message): the panel weight needs a
    cohort followed from wave 1 and an end wave that has one (docs/design/phase7.md §2.2)."""
