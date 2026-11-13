"""Builds adapters and module facades from configuration."""

from __future__ import annotations

from pathlib import Path

import duckdb

from explorer.modules.concepts import ConceptsFacade
from explorer.persistence.duckdb.concepts.variable_catalogue import DuckDbVariableCatalogue
from explorer.persistence.files.concepts import TomlConceptRepository

DATABASE = Path(__file__).resolve().parents[1] / 'data/derived/nids.duckdb'
CONCEPTS_FILE = Path(__file__).with_name('concepts.toml')


def build_concepts(database: Path = DATABASE, concepts_file: Path = CONCEPTS_FILE) -> ConceptsFacade:
    return ConceptsFacade.from_ports(
        concepts=TomlConceptRepository(concepts_file),
        catalogue=DuckDbVariableCatalogue(duckdb.connect(str(database), read_only=True)),
    )
