"use client";
import { useState } from "react";
import type { WaveCoverage } from "../api";
import { conceptCoverageFor, conceptEntry, type ConceptEntry } from "../client";
import { ConceptCoverage } from "./ConceptCoverage";
import styles from "./ConceptCoverage.module.css";

type Loaded =
  | { kind: "idle" | "loading" }
  | { kind: "ready"; concept: ConceptEntry; coverage: WaveCoverage[] }
  | { kind: "error"; message: string };

// A concept's per-wave distribution behind a disclosure, fetched the first
// time it opens.
export function ConceptDistribution({ conceptKey }: { conceptKey: string }) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: "idle" });
  function load() {
    if (loaded.kind !== "idle" && loaded.kind !== "error") return;
    setLoaded({ kind: "loading" });
    Promise.all([conceptEntry(conceptKey), conceptCoverageFor(conceptKey)])
      .then(([concept, coverage]) =>
        setLoaded({ kind: "ready", concept, coverage }),
      )
      .catch((error: unknown) =>
        setLoaded({
          kind: "error",
          message:
            error instanceof Error
              ? error.message
              : "Could not load the distribution.",
        }),
      );
  }
  return (
    <details
      onToggle={(event) => {
        if (event.currentTarget.open) load();
      }}
    >
      <summary>Distribution by wave</summary>
      {loaded.kind === "loading" && <p role="status">Loading distribution…</p>}
      {loaded.kind === "error" && (
        <p role="alert" className={styles.problem}>
          {loaded.message}
        </p>
      )}
      {loaded.kind === "ready" && (
        <ConceptCoverage concept={loaded.concept} coverage={loaded.coverage} />
      )}
    </details>
  );
}
