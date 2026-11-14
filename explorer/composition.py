"""Builds adapters and module facades from configuration, and checks curated definitions at startup."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
import logging
from pathlib import Path

import duckdb

from explorer.data import DATABASE, Filters
from explorer.modules.cohorts import CohortsFacade
from explorer.modules.concepts import ConceptDefinitionError, ConceptsFacade
from explorer.modules.distributions import DistributionsFacade
from explorer.modules.domains import DomainsFacade
from explorer.modules.households import HouseholdsFacade
from explorer.modules.kinship import KinshipFacade
from explorer.modules.quality import QualityFacade
from explorer.modules.rules import RulesFacade
from explorer.modules.trajectories import TrajectoriesFacade
from explorer.modules.views import ViewsFacade
from explorer.persistence.duckdb.concepts.materialised import MaterialisedRelations
from explorer.persistence.duckdb.concepts.raw_variables import DuckDbRawVariables
from explorer.persistence.duckdb.concepts.values import DuckDbConceptValues
from explorer.persistence.duckdb.concepts.variable_catalogue import DuckDbVariableCatalogue
from explorer.persistence.duckdb.distributions.counts import DuckDbValueCounts
from explorer.persistence.duckdb.households.links import DuckDbHouseholdLinks
from explorer.persistence.duckdb.kinship.relatives import DuckDbRelatives
from explorer.persistence.duckdb.kinship.roster import DuckDbRoster
from explorer.persistence.duckdb.rules.matching import DuckDbPeopleMatcher
from explorer.persistence.duckdb.trajectories.reader import DuckDbTrajectoryReader
from explorer.persistence.files.concepts import TomlConceptRepository
from explorer.persistence.graphviz.renderer import GraphvizRenderer
from explorer.persistence.sqlite.cohort_schema import migrate
from explorer.persistence.sqlite.cohorts import SqliteCohortStore
from explorer.persistence.sqlite.domains import SqliteDomainStore
from explorer.persistence.sqlite.user_concepts import SqliteUserConceptStore
from explorer.persistence.sqlite.views import SqliteViewStore

CONCEPTS_FILE = Path(__file__).with_name('concepts.toml')
STORE_PATH = Path(__file__).resolve().parents[1] / 'data/cohorts.sqlite'  # the sqlite user store
logger = logging.getLogger(__name__)


def connect(database: Path = DATABASE) -> duckdb.DuckDBPyConnection:
    """The read-only survey connection that every DuckDB adapter shares; whoever opens it closes it."""
    return duckdb.connect(str(database), read_only=True)


def build_concepts(
    connection: duckdb.DuckDBPyConnection, store_path: Path, concepts_file: Path = CONCEPTS_FILE
) -> ConceptsFacade:
    """User concepts are kept in the sqlite user store at `store_path`."""
    return ConceptsFacade.from_ports(
        concepts=TomlConceptRepository(concepts_file),
        catalogue=DuckDbVariableCatalogue(connection),
        values=DuckDbConceptValues(connection),
        raw=DuckDbRawVariables(connection),
        user_concepts=SqliteUserConceptStore(store_path),
    )


def build_relations(connection: duckdb.DuckDBPyConnection) -> MaterialisedRelations:
    """The cache of whole-wave derived and relation concepts that distributions and trajectories share."""
    return MaterialisedRelations(connection)


def warm_relations(relations: MaterialisedRelations, concepts: ConceptsFacade, keys: Sequence[str]) -> None:
    """Computes the whole-wave relations of the derived and relation concepts among `keys`, in every wave."""
    relations.warm(concepts.plan(key, wave) for key in keys for wave in concepts.bound_waves(key))


def build_distributions(
    connection: duckdb.DuckDBPyConnection, concepts: ConceptsFacade, relations: MaterialisedRelations | None = None
) -> DistributionsFacade:
    return DistributionsFacade.from_ports(counts=DuckDbValueCounts(connection, relations), concepts=concepts)


def build_cohorts(rules: RulesFacade, store_path: Path) -> CohortsFacade:
    """Cohorts are kept in the sqlite user store at `store_path`, whose cohort tables are migrated first; a failed
    migration raises `StoreMigrationError` and the app must not start."""
    migrate(store_path, _legacy_filters, rules)
    return CohortsFacade.from_ports(store=SqliteCohortStore(store_path), rules=rules)


def migrate_store(store_path: Path = STORE_PATH, database: Path = DATABASE) -> None:
    """Migrates the user store as `create_app` does, then closes everything it opened; a server that starts several app
    processes runs this once first, so that each process finds nothing left to migrate."""
    with closing(connect(database)) as connection:
        build_cohorts(build_rules(connection, build_concepts(connection, store_path)), store_path)


def _legacy_filters(fields: Mapping[str, str]) -> tuple[int, tuple[str, ...]]:
    """Legacy filter parameters as their wave and canonical `f=` texts, for the migration (persistence may not import
    legacy code)."""
    filters = Filters.parse(fields)
    return filters.wave, filters.predicate_filters()


def build_domains(concepts: ConceptsFacade, distributions: DistributionsFacade, store_path: Path) -> DomainsFacade:
    """User domains are kept in the sqlite user store at `store_path`."""
    return DomainsFacade.from_ports(concepts=concepts, distributions=distributions, store=SqliteDomainStore(store_path))


def build_households(connection: duckdb.DuckDBPyConnection) -> HouseholdsFacade:
    return HouseholdsFacade.from_ports(links=DuckDbHouseholdLinks(connection))


def build_kinship(connection: duckdb.DuckDBPyConnection) -> KinshipFacade:
    return KinshipFacade.from_ports(
        roster=DuckDbRoster(connection), relatives=DuckDbRelatives(connection), renderer=GraphvizRenderer()
    )


def build_quality(concepts: ConceptsFacade) -> QualityFacade:
    return QualityFacade.from_ports(readings=concepts)


def build_rules(connection: duckdb.DuckDBPyConnection, concepts: ConceptsFacade) -> RulesFacade:
    return RulesFacade.from_ports(concepts=concepts, people=DuckDbPeopleMatcher(connection))


def build_trajectories(
    connection: duckdb.DuckDBPyConnection,
    concepts: ConceptsFacade,
    distributions: DistributionsFacade,
    relations: MaterialisedRelations | None = None,
) -> TrajectoriesFacade:
    return TrajectoriesFacade.from_ports(
        reader=DuckDbTrajectoryReader(connection, relations), concepts=concepts, compare=distributions
    )


def build_views(concepts: ConceptsFacade, store_path: Path) -> ViewsFacade:
    """Saved views are kept in the sqlite user store at `store_path`."""
    return ViewsFacade.from_ports(store=SqliteViewStore(store_path), concepts=concepts)


def check_concepts(concepts: ConceptsFacade) -> None:
    """Refuses to start with invalid curated concepts; logs warnings."""
    report = concepts.validate()
    for issue in report.warnings:
        logger.warning('concept %s, wave %s: %s', issue.concept, issue.wave, issue.message)
    if report.errors:
        details = '; '.join(f'{issue.concept} (wave {issue.wave}): {issue.message}' for issue in report.errors)
        raise ConceptDefinitionError(f'Curated concepts are invalid: {details}')
