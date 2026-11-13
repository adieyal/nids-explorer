"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { z } from "zod";
import { href, jsonRequest, suggestionsSchema } from "@/lib/api";
import styles from "./Lookup.module.css";

export function Lookup({ wave }: { wave: number }) {
  const router = useRouter(),
    params = useSearchParams(),
    [kind, setKind] = useState("person"),
    [query, setQuery] = useState(""),
    [suggestions, setSuggestions] = useState<
      ReturnType<typeof suggestionsSchema.parse>
    >([]),
    [active, setActive] = useState(-1),
    [status, setStatus] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setActive(-1);
    if (query.length < 2) {
      setSuggestions([]);
      return;
    }
    const timer = setTimeout(() => {
      void jsonRequest(
        href("/api/lookup/suggestions", new URLSearchParams(), {
          kind,
          q: query,
          wave,
        }),
        { signal: controller.signal },
      )
        .then((value) => {
          setSuggestions(suggestionsSchema.parse(value));
          setStatus("");
        })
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
  }, [query, kind, wave]);
  function open(identifier: string) {
    if (!/^[1-9]\d*$/.test(identifier)) {
      setStatus("Enter a positive person or household ID.");
      return;
    }
    setSuggestions([]);
    setQuery("");
    router.push(
      href(
        kind === "person"
          ? `/people/${identifier}`
          : `/households/${wave}/${identifier}`,
        new URLSearchParams(params),
        { page: null, module: null, field: null, hhid: null },
      ),
    );
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (active >= 0) {
      open(String(suggestions[active]?.identifier ?? query));
      return;
    }
    // A typed ID the user did not pick from the suggestions: the backend resolves it.
    setStatus("");
    try {
      const target = z
        .object({ redirect: z.string().startsWith("/") })
        .parse(
          await jsonRequest(
            href("/api/lookup", new URLSearchParams(params), {
              kind,
              identifier: query,
              wave,
              page: null,
              module: null,
              field: null,
              hhid: null,
            }),
          ),
        );
      setSuggestions([]);
      setQuery("");
      router.push(target.redirect);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Lookup unavailable.");
    }
  }
  return (
    <form className={styles.lookup} onSubmit={submit} role="search">
      <select
        className={styles.kind}
        aria-label="Look up"
        value={kind}
        onChange={(event) => setKind(event.target.value)}
      >
        <option value="person">Person ID</option>
        <option value="household">Household ID</option>
      </select>
      <div className={styles.field}>
        <label className="sr-only" htmlFor="lookup-id">
          Person or household ID
        </label>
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
          onChange={(event) => setQuery(event.target.value)}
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
          placeholder="Find an ID"
          required
          autoComplete="off"
        />
        {suggestions.length > 0 && (
          <ul id="lookup-options" role="listbox" className={styles.options}>
            {suggestions.map((item, index) => (
              <li
                key={item.identifier}
                role="option"
                id={`lookup-${index}`}
                aria-selected={index === active}
              >
                <button
                  type="button"
                  className={styles.option}
                  onClick={() => open(String(item.identifier))}
                >
                  <strong>
                    {kind === "person" ? "Person" : "Household"}{" "}
                    {item.identifier}
                  </strong>
                  <small>{item.detail}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <button className={styles.submit} aria-label="Open record">
        Open
      </button>
      <span id="lookup-hint" className="sr-only">
        Type 2+ digits. Household lookup uses wave {wave}.
      </span>
      <span role="status" className={status ? styles.status : "sr-only"}>
        {status}
      </span>
    </form>
  );
}
