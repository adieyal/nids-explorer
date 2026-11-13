class DomainNotFound(LookupError):
    """No domain has the requested id."""


class DomainConflict(Exception):
    """The change clashes with existing domains: the name is taken or reserved, or the domain is built in."""


class InvalidDomain(ValueError):
    """The domain definition is malformed: a bad name, an unknown or repeated concept, or nothing to change."""
