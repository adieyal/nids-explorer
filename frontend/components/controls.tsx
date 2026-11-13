"use client";
// The legacy components' interactive parts: URL-driven links and forms, the
// field search and the cohort form. Re-exported by ./ui.
import Link from "next/link";
import { suggest } from "@/lib/actions";
import type { CSSProperties, FormEvent, MouseEvent, ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "@/features/shell";
import { Button, Field as FormField, Sheet, TextInput } from "@/ui";
import { formatNumber } from "@/ui/format";
import styles from "./ui.module.css";
import {
  filterQuery,
  href,
  mutate,
  type Changes,
  type Field,
  type Filters,
  type Meta,
  type View,
} from "@/lib/api";
export function SearchInput({
  name,
  value,
  scope,
  module,
  wave,
  placeholder,
}: {
  name: "q" | "field";
  value: string;
  scope: "variables" | "fields";
  module: string;
  wave: string;
  placeholder: string;
}) {
  const id = useId(),
    [query, setQuery] = useState(value),
    [suggestions, setSuggestions] = useState<
      { value: string; label: string }[]
    >([]);
  useEffect(() => setQuery(value), [value]);
  useEffect(() => {
    let current = true;
    if (query.length < 2) {
      setSuggestions([]);
      return;
    }
    const params = new URLSearchParams({
      q: query,
      scope,
      module,
      [scope === "fields" ? "wave" : "catalog_wave"]: wave,
    });
    const timer = setTimeout(() => {
      // A Server Action cannot be aborted; a stale answer is ignored.
      suggest(params.toString(), scope).then(
        (found) => {
          if (current) setSuggestions(found);
        },
        () => {
          if (current) setSuggestions([]);
        },
      );
    }, 150);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query, scope, module, wave]);
  return (
    <>
      <input
        name={name}
        defaultValue={value}
        maxLength={160}
        placeholder={placeholder}
        list={id}
        autoComplete="off"
        onInput={(event) => setQuery(event.currentTarget.value)}
      />
      <datalist id={id}>
        {suggestions.map((suggestion, index) => (
          <option key={`${suggestion.value}-${index}`} value={suggestion.value}>
            {suggestion.label}
          </option>
        ))}
      </datalist>
    </>
  );
}
// A link to the current URL with `changes` (or to `path` with the current
// query and `changes`), plus an optional `hash` such as "#domains".
export function QueryLink({
  children,
  changes = {},
  path,
  hash = "",
  className,
  style,
  "aria-current": current,
}: {
  children: ReactNode;
  changes?: Changes;
  path?: string;
  hash?: string;
  className?: string;
  style?: CSSProperties;
  "aria-current"?: "page" | "true";
}) {
  const pathname = usePathname(),
    params = useSearchParams(),
    navigate = useNavigate(),
    target =
      href(path ?? pathname, new URLSearchParams(params), changes) + hash;
  // A plain click navigates in the shell's transition, so the old view stays
  // visible and dimmed while the new one renders.
  function click(event: MouseEvent<HTMLAnchorElement>) {
    if (
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      event.shiftKey
    )
      return;
    event.preventDefault();
    navigate(target);
  }
  return (
    <Link
      className={className}
      style={style}
      href={target}
      aria-current={current}
      onClick={click}
    >
      {children}
    </Link>
  );
}
export function QueryForm({
  children,
  className = "inline-form",
  values = {},
}: {
  children: ReactNode;
  className?: string;
  values?: Changes;
}) {
  const navigate = useNavigate(),
    path = usePathname(),
    params = useSearchParams();
  const form = useRef<HTMLFormElement>(null),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null),
    queryString = params.toString();
  useEffect(() => {
    const current = form.current;
    if (!current) return;
    for (const element of current.elements) {
      if (
        element instanceof HTMLInputElement &&
        element.type !== "hidden" &&
        element !== document.activeElement
      )
        element.value = String(
          params.get(element.name) ??
            values[element.name] ??
            element.defaultValue,
        );
      if (element instanceof HTMLSelectElement) {
        const value = params.get(element.name) ?? values[element.name];
        if (value !== undefined && value !== null)
          element.value = String(value);
      }
    }
  }, [queryString, params, values]);
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (timer.current) clearTimeout(timer.current);
    const query = new URLSearchParams(params);
    query.delete("page");
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (typeof value === "string") {
        if (value) query.set(key, value);
        else query.delete(key);
      }
    }
    navigate(href(path, query), { scroll: false });
  }
  return (
    <form
      ref={form}
      className={className}
      onSubmit={submit}
      onChange={(event) => {
        if (event.target instanceof HTMLSelectElement)
          event.currentTarget.requestSubmit();
      }}
      onInput={(event) => {
        if (!(event.target instanceof HTMLInputElement)) return;
        if (timer.current) clearTimeout(timer.current);
        const current = event.currentTarget;
        timer.current = setTimeout(() => current.requestSubmit(), 320);
      }}
    >
      {children}
    </form>
  );
}
export function SourceFields({
  fields,
  exists,
  search,
  selected,
  modules,
  meta,
  rosterHhid,
  memberships,
  wave,
}: {
  fields: Field[];
  exists: boolean;
  search: string;
  selected: string;
  modules: Meta["person_modules"];
  meta: Meta;
  wave: number;
  rosterHhid?: number | null;
  memberships?: View<"person">["data"]["memberships"];
}) {
  const [hideEmpty, setHideEmpty] = useState(true);
  // A field the user searched for is shown even when it has no value.
  const hiding = hideEmpty && !search.trim();
  const isEmpty = (field: Field) => field.raw === "Not recorded";
  const visible = hiding ? fields.filter((field) => !isEmpty(field)) : fields;
  const hidden = fields.length - visible.length;
  return (
    <section className="source-section">
      <h2>Inspect source fields</h2>
      <QueryForm
        values={{
          module: selected,
          field: search,
          roster_hhid: rosterHhid ?? null,
        }}
      >
        <label>
          Module
          <select name="module" defaultValue={selected}>
            {modules.map((module) => (
              <option key={module} value={module}>
                {meta.modules[module]}
              </option>
            ))}
          </select>
        </label>
        {selected === "household_membership" && memberships?.length ? (
          <label>
            Roster household
            <select name="roster_hhid" defaultValue={rosterHhid ?? ""}>
              {memberships.map(([, hhid, residency]) => (
                <option key={hhid} value={hhid}>
                  {hhid} · {residency}
                </option>
              ))}
            </select>
          </label>
        ) : (
          rosterHhid != null && (
            <input type="hidden" name="roster_hhid" value={rosterHhid} />
          )
        )}
        <label>
          Find a field
          <SearchInput
            name="field"
            value={search}
            scope="fields"
            module={selected}
            wave={String(wave)}
            placeholder="Income, school, mother…"
          />
        </label>
      </QueryForm>
      {!exists ? (
        <p className="empty">No record in this source module for this wave.</p>
      ) : (
        <div className="table-wrap">
          <label className="check">
            <input
              type="checkbox"
              checked={hideEmpty}
              onChange={(event) => setHideEmpty(event.target.checked)}
            />
            Hide fields with no recorded value
          </label>
          {hiding && hidden > 0 && (
            <p className="muted">
              {hidden.toLocaleString("en-ZA")} of{" "}
              {fields.length.toLocaleString("en-ZA")} fields with no recorded
              value hidden.
            </p>
          )}
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Recorded value</th>
                <th>Raw</th>
                <th>Definition</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((field) => (
                <tr key={field.variable.name}>
                  <td>
                    <code>{field.variable.source_name}</code>
                  </td>
                  <td>{field.value}</td>
                  <td>
                    <code>{field.raw}</code>
                  </td>
                  <td>
                    {field.variable.label}
                    <details>
                      <summary>Codes and source</summary>
                      <p className="path">{field.variable.source}</p>
                      <dl className="codes">
                        {Object.entries(field.variable.codes).map(
                          ([code, label]) => (
                            <div key={code}>
                              <dt>{code}</dt>
                              <dd>{label}</dd>
                            </div>
                          ),
                        )}
                      </dl>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!fields.length && <p>No fields match this search.</p>}
          {fields.length > 0 && !visible.length && (
            <p>Every field in this module has no recorded value.</p>
          )}
        </div>
      )}
    </section>
  );
}
// `params` carries the selection's `f=` filters, sent with the legacy filters.
// Saving sets the new cohort's cookie and returns its page, which renders
// again with the shell, so the shell lists the new cohort.
// Saves the selection's person IDs and baseline definition under a name, then
// reloads with the new cohort active.
function useSaveCohort(filters: Filters, params: URLSearchParams) {
  const navigate = useNavigate();
  const [error, setError] = useState(""),
    [saving, setSaving] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const form = new FormData(event.currentTarget);
      for (const [key, value] of filterQuery(filters)) form.set(key, value);
      for (const text of params.getAll("f")) form.append("f", text);
      const target = await mutate("/saved-cohorts", form);
      navigate(target, { refresh: true });
    } catch (error) {
      setError(
        error instanceof Error ? error.message : "Could not save cohort.",
      );
    } finally {
      setSaving(false);
    }
  }
  return { submit, error, saving };
}
const SAVE_NOTE =
  "Saves the actual person IDs and baseline definition. Later filters do not change membership.";
export function SaveCohort({
  filters,
  params,
}: {
  filters: Filters;
  params: URLSearchParams;
}) {
  const { submit, error, saving } = useSaveCohort(filters, params);
  return (
    <details className="save-cohort">
      <summary>Save this selection as a named cohort</summary>
      <form className="inline-form" onSubmit={submit}>
        <label>
          Cohort name
          <input name="name" required maxLength={80} />
        </label>
        <button disabled={saving}>{saving ? "Saving…" : "Save cohort"}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <p className="muted">{SAVE_NOTE}</p>
    </details>
  );
}
// "Save cohort" as a page action: the name form opens in a side sheet.
export function SaveCohortButton({
  filters,
  params,
  people,
}: {
  filters: Filters;
  params: URLSearchParams;
  people: number;
}) {
  const { submit, error, saving } = useSaveCohort(filters, params),
    [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>Save cohort</Button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Save cohort">
        <form className={styles.saveForm} onSubmit={submit}>
          <p>
            Saves the {formatNumber(people)} people selected in wave{" "}
            {filters.wave}, by person ID. Later filters do not change who is
            in it.
          </p>
          <FormField label="Cohort name">
            <TextInput name="name" required maxLength={80} />
          </FormField>
          {error && <p role="alert">{error}</p>}
          <div>
            <Button type="submit" variant="primary" pending={saving}>
              Save cohort
            </Button>
          </div>
        </form>
      </Sheet>
    </>
  );
}
