# 0002 Plan in the domain, execute in the adapter

Date: 2026-11-13 · Status: accepted

## Context

The backend follows clean-architecture layering adapted from a clean-architecture guide (see `docs/ARCHITECTURE.md`): business rules belong in the domain, and adapters make no decisions. But concept values, distributions, filters and rules run over 100k+ person-wave rows and must execute as DuckDB SQL. Writing that SQL by hand per feature would move the rules (which source wins, what counts as missing, how codes map) into adapters.

## Decision

- The domain produces **declarative plans**: a value plan per concept and wave (ordered sources, code map, missing codes, range), and a validated predicate AST for rules.
- DuckDB adapters **translate plans to SQL mechanically**. They may not choose sources, classify missing values or reinterpret codes.
- Ports return **aggregates** (value counts, row counts, per-person states). The domain computes statistics such as midpoint-tie percentiles and transition matrices.

## Consequences

- Rules are unit-tested in pure Python; adapter tests check SQL results against plan semantics on known records.
- The plan and AST types become stable contracts that later phases (filters, temporal and relational rules) extend rather than replace.
- Some statistics need two steps (count in SQL, compute in Python); acceptable at this data size.
