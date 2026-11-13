class ConceptNotFound(LookupError):
    """No concept has the requested key."""


class ConceptDefinitionError(ValueError):
    """A concept definition file is malformed and cannot be read into concepts."""
