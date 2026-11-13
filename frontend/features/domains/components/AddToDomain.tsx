"use client";
import { useState, useTransition } from "react";
import { z } from "zod";
import { domainEntrySchema, jsonRequest, type DomainEntry } from "@/lib/api";
import { Button, Field, TextInput } from "@/ui";
import { createDomain, setDomainConcepts, type DomainResult } from "../actions";
import styles from "./Domains.module.css";

type Listing =
  | { kind: "closed" | "loading" }
  | { kind: "open"; domains: DomainEntry[] }
  | { kind: "error"; message: string };

// "Add to domain" for one concept: a menu of the user's domains, read when it
// opens, plus "New domain…". Changes go through the domain Server Actions.
export function AddToDomain({
  conceptKey,
  size = "md",
}: {
  conceptKey: string;
  size?: "sm" | "md";
}) {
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
      <Button
        size={size}
        aria-expanded={listing.kind !== "closed"}
        onClick={toggle}
      >
        Add to domain
      </Button>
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
                    <Button
                      size="sm"
                      variant="ghost"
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
                    </Button>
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
                    <Field label="New domain name">
                      <TextInput
                        value={name}
                        maxLength={80}
                        autoFocus
                        onChange={(event) => setName(event.target.value)}
                      />
                    </Field>
                    <Button
                      type="submit"
                      size="sm"
                      variant="primary"
                      disabled={pending || !name.trim()}
                    >
                      Create
                    </Button>
                  </form>
                ) : (
                  <Button size="sm" variant="ghost" onClick={() => setNaming(true)}>
                    New domain…
                  </Button>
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
