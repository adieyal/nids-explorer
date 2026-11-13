"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { z } from "zod";
import { href, jsonRequest, RequestError, suggestionsSchema } from "@/lib/api";
import styles from "./Lookup.module.css";

type Kind = "person" | "household";
type Suggestion = { kind: Kind; identifier: number; detail: string };

const KINDS: readonly Kind[] = ["person", "household"];
const redirectSchema = z.object({ redirect: z.string().startsWith("/") });
// Query keys the record pages don't share with the current page.
const dropped = { page: null, module: null, field: null, hhid: null };

// One ID field for people and households: person and household IDs overlap
// in range, so suggestions for both are shown, each labelled with its kind.
export function Lookup({ wave }: { wave: number }) {
  const router = useRouter(),
    params = useSearchParams(),
    [query, setQuery] = useState(""),
    [suggestions, setSuggestions] = useState<Suggestion[]>([]),
    [active, setActive] = useState(-1),
    [status, setStatus] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setActive(-1);
    if (query.length < 2) {
      setSuggestions([]);
      return;
    }
    const fetchKind = (kind: Kind) =>
      jsonRequest(
        href("/api/lookup/suggestions", new URLSearchParams(), {
          kind,
          q: query,
          wave,
        }),
        { signal: controller.signal },
      ).then((value) =>
        suggestionsSchema
          .parse(value)
          .slice(0, 5)
          .map((item) => ({ ...item, kind })),
      );
    const timer = setTimeout(() => {
      void Promise.all(KINDS.map(fetchKind))
        .then((lists) => setSuggestions(lists.flat()))
        .catch((error) => {
          if (!controller.signal.aborted) {
            setSuggestions([]);
            setStatus(
              error instanceof Error ? error.message : "Lookup unavailable.",
            );
          }
        });
    }, 160);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, wave]);
  function go(target: string) {
    setSuggestions([]);
    setQuery("");
    router.push(target);
  }
  function open({ kind, identifier }: Suggestion) {
    go(
      href(
        kind === "person"
          ? `/people/${identifier}`
          : `/households/${wave}/${identifier}`,
        new URLSearchParams(params),
        dropped,
      ),
    );
  }
  // The backend's redirect for `identifier` as `kind`, or null when there is
  // no such record.
  async function resolve(kind: Kind, identifier: string) {
    try {
      return redirectSchema.parse(
        await jsonRequest(
          href("/api/lookup", new URLSearchParams(params), {
            kind,
            identifier,
            wave,
            ...dropped,
          }),
        ),
      ).redirect;
    } catch (error) {
      if (error instanceof RequestError && error.status === 404)
        return null;
      throw error;
    }
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const picked = suggestions[active];
    if (picked) return open(picked);
    const text = query.trim();
    if (!/^[1-9]\d*$/.test(text)) {
      setStatus("Enter a person or household ID using digits only.");
      return;
    }
    // A typed ID the user did not pick. Person and household IDs can be the
    // same number, so both are resolved; when both exist the user chooses.
    setStatus("");
    try {
      const [person, household] = await Promise.all([
        resolve("person", text),
        resolve("household", text),
      ]);
      if (person && household) {
        const identifier = Number(text);
        setSuggestions([
          { kind: "person", identifier, detail: "Open this person" },
          { kind: "household", identifier, detail: `Open this household in wave ${wave}` },
        ]);
        setStatus(`${text} is both a person and a household ID. Choose one.`);
      } else if (person || household)
        // Opened like a picked suggestion, so the link keeps the URL's scope
        // and selection; the backend's redirect drops both.
        open({ kind: person ? "person" : "household", identifier: Number(text), detail: "" });
      else
        setStatus(
          `No person ${text}, and no household ${text} in wave ${wave}.`,
        );
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Lookup unavailable.");
    }
  }
  return (
    <form className={styles.lookup} onSubmit={submit} role="search">
      <div className={styles.field}>
        <label className="sr-only" htmlFor="lookup-id">
          Find a person or household ID
        </label>
        <svg
          className={styles.glass}
          viewBox="0 0 20 20"
          width="16"
          height="16"
          aria-hidden="true"
        >
          <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <input
          id="lookup-id"
          className={styles.input}
          role="combobox"
          aria-controls="lookup-options"
          aria-expanded={suggestions.length > 0}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `lookup-${active}` : undefined}
          aria-describedby="lookup-hint"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setStatus("");
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setActive((index) => Math.min(index + 1, suggestions.length - 1));
            }
            if (event.key === "ArrowUp") {
              event.preventDefault();
              setActive((index) => Math.max(index - 1, 0));
            }
            if (event.key === "Escape") setSuggestions([]);
          }}
          inputMode="numeric"
          maxLength={16}
          pattern="[0-9]+"
          placeholder="Find a person or household ID"
          required
          autoComplete="off"
        />
        <kbd className={styles.shortcut} aria-hidden="true">
          Ctrl K
        </kbd>
        {suggestions.length > 0 && (
          <ul id="lookup-options" role="listbox" className={styles.options}>
            {suggestions.map((item, index) => (
              <li
                key={`${item.kind}-${item.identifier}`}
                role="option"
                id={`lookup-${index}`}
                aria-selected={index === active}
              >
                <button
                  type="button"
                  className={styles.option}
                  onClick={() => open(item)}
                >
                  <strong>
                    {item.kind === "person" ? "Person" : "Household"}{" "}
                    {item.identifier}
                  </strong>
                  <small>{item.detail}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <span id="lookup-hint" className="sr-only">
        Type 2+ digits. Household lookup uses wave {wave}.
      </span>
      {/* Shown as a box unless the suggestions list is open beneath it. */}
      <span
        role="status"
        className={status && !suggestions.length ? styles.status : "sr-only"}
      >
        {status}
      </span>
    </form>
  );
}
