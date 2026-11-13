"use client";
import { useState, useTransition } from "react";
import { z } from "zod";
import { domainEntrySchema, jsonRequest, type DomainEntry } from "@/lib/api";
import { createDomain, setDomainConcepts, type DomainResult } from "../actions";
import styles from "./Domains.module.css";

type Listing =
  | { kind: "closed" | "loading" }
  | { kind: "open"; domains: DomainEntry[] }
  | { kind: "error"; message: string };

// "Add to domain" for one concept: a menu of the user's domains, read when it
// opens, plus "New domain…". Changes go through the domain Server Actions.
export function AddToDomain({ conceptKey }: { conceptKey: string }) {
  const [listing, setListing] = useState<Listing>({ kind: "closed" }),
    [naming, setNaming] = useState(false),
    [name, setName] = useState(""),
    [error, setError] = useState(""),
    [added, setAdded] = useState(""),
    [pending, start] = useTransition();

  function toggle() {
    setError("");
    setNaming(false);
    if (listing.kind !== "closed") return setListing({ kind: "closed" });
    setListing({ kind: "loading" });
    jsonRequest("/api/domains")
      .then((body) =>
        setListing({
          kind: "open",
          domains: z
            .array(domainEntrySchema)
            .parse(body)
            .filter((domain) => !domain.builtin),
        }),
      )
      .catch((reason: unknown) =>
        setListing({
          kind: "error",
          message:
            reason instanceof Error ? reason.message : "Could not list domains.",
        }),
      );
  }
  function apply(action: () => Promise<DomainResult>) {
    setError("");
    start(async () => {
      const result = await action();
      if (!result.ok) return setError(result.error);
      setAdded(`Added to “${result.domain.name}”.`);
      setListing({ kind: "closed" });
      setNaming(false);
      setName("");
    });
  }

  return (
    <div className={styles.menuHost}>
      <button
        type="button"
        className="secondary"
        aria-expanded={listing.kind !== "closed"}
        onClick={toggle}
      >
        Add to domain
      </button>
      {added && (
        <span className={styles.hint} role="status">
          {added}
        </span>
      )}
      {listing.kind !== "closed" && (
        <div className={styles.menu}>
          {listing.kind === "loading" && <p role="status">Loading domains…</p>}
          {listing.kind === "error" && (
            <p className={styles.problem} role="alert">
              {listing.message}
            </p>
          )}
          {listing.kind === "open" && (
            <ul aria-label="Your domains">
              {listing.domains.map((domain) => {
                const has = domain.concepts.includes(conceptKey);
                return (
                  <li key={domain.id}>
                    <button
                      type="button"
                      className="secondary"
                      disabled={pending || has}
                      onClick={() =>
                        apply(() =>
                          setDomainConcepts(domain.id, [
                            ...domain.concepts,
                            conceptKey,
                          ]),
                        )
                      }
                    >
                      {domain.name}
                      {has && <small> · already added</small>}
                    </button>
                  </li>
                );
              })}
              {!listing.domains.length && (
                <li className={styles.hint}>You have no domains yet.</li>
              )}
              <li>
                {naming ? (
                  <form
                    className={styles.row}
                    onSubmit={(event) => {
                      event.preventDefault();
                      apply(() => createDomain(name, [conceptKey]));
                    }}
                  >
                    <label>
                      New domain name
                      <input
                        value={name}
                        maxLength={80}
                        autoFocus
                        onChange={(event) => setName(event.target.value)}
                      />
                    </label>
                    <button disabled={pending || !name.trim()}>Create</button>
                  </form>
                ) : (
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setNaming(true)}
                  >
                    New domain…
                  </button>
                )}
              </li>
            </ul>
          )}
          {error && (
            <p className={styles.problem} role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
