"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useId, useState, useTransition, type FormEvent } from "react";
import {
  ConceptPicker,
  type FilterConcept,
  type PickedConcept,
} from "@/features/filters";
import { useNavigate } from "@/features/shell";
import { href, type DomainEntry } from "@/lib/api";
import { Button, Field, SegmentedControl, Sheet, TextInput } from "@/ui";
import {
  createDomain,
  deleteDomain,
  duplicateDomain,
  renameDomain,
  setDomainConcepts,
  type DeleteResult,
  type DomainResult,
} from "../actions";
import styles from "./Domains.module.css";

type Picked = Pick<PickedConcept, "key" | "title">;

// Runs one Server Action at a time and keeps the API's objection to show.
// The actions revalidate the person route, so the page re-renders with the
// change; `onDone` only follows up, such as selecting a new domain.
function useAction() {
  const [pending, start] = useTransition(),
    [error, setError] = useState("");
  function run<R extends DomainResult | DeleteResult>(
    action: () => Promise<R>,
    onDone?: (result: Extract<R, { ok: true }>) => void,
  ) {
    setError("");
    start(async () => {
      const result = await action();
      if (result.ok) onDone?.(result as Extract<R, { ok: true }>);
      else setError(result.error);
    });
  }
  return { pending, error, run };
}

function Problem({ error }: { error: string }) {
  return error ? (
    <p className={styles.problem} role="alert">
      {error}
    </p>
  ) : null;
}

// The person page's "Edit domains" side sheet: the selected domain, then one
// flow for a new domain, empty or copied from the selected one. `titles`
// names the selected domain's concepts by key.
export function DomainEditor({
  selected,
  titles,
  concepts,
}: {
  selected: DomainEntry;
  titles: Record<string, string>;
  concepts: FilterConcept[];
}) {
  const [open, setOpen] = useState(false),
    navigate = useNavigate(),
    pathname = usePathname(),
    search = useSearchParams(),
    // Shows another domain (null: the default) on the timeline, with no row
    // selected. The sheet stays open on the new selection.
    onSelect = (id: string | null) =>
      navigate(
        href(pathname, new URLSearchParams(search), { domain: id, cell: null }) +
          "#timeline",
        { scroll: false },
      );
  return (
    <div className={styles.editor}>
      <Button aria-expanded={open} onClick={() => setOpen(true)}>
        Edit domains
      </Button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Domains">
        <div className={styles.sheet}>
          {/* Keyed so drafts reset when another domain is selected. */}
          <SelectedDomain
            key={selected.id}
            domain={selected}
            titles={titles}
            concepts={concepts}
            onSelect={onSelect}
          />
          <NewDomain
            key={`new-${selected.id}`}
            from={selected}
            titles={titles}
            concepts={concepts}
            onSelect={onSelect}
          />
        </div>
      </Sheet>
    </div>
  );
}

function SelectedDomain({
  domain,
  titles,
  concepts,
  onSelect,
}: {
  domain: DomainEntry;
  titles: Record<string, string>;
  concepts: FilterConcept[];
  onSelect: (id: string | null) => void;
}) {
  const { pending, error, run } = useAction(),
    [name, setName] = useState(domain.name),
    [picking, setPicking] = useState(false),
    [confirming, setConfirming] = useState(false);
  const change = (next: string[]) =>
    run(() => setDomainConcepts(domain.id, next));
  function move(index: number, by: -1 | 1) {
    const next = [...domain.concepts];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    change(next);
  }
  function rename(event: FormEvent) {
    event.preventDefault();
    run(() => renameDomain(domain.id, name));
  }
  return (
    <section className={styles.block} aria-label={`Domain ${domain.name}`}>
      <h3>{domain.builtin ? domain.name : `Your domain “${domain.name}”`}</h3>
      {domain.builtin && (
        <p className={styles.hint}>
          Built-in domains are read-only. Copy one below to customise it.
        </p>
      )}
      {!domain.builtin && (
        <form className={styles.row} onSubmit={rename}>
          <Field label="Name">
            <TextInput
              value={name}
              maxLength={80}
              onChange={(event) => setName(event.target.value)}
            />
          </Field>
          <Button type="submit" disabled={pending || name === domain.name}>
            Rename
          </Button>
        </form>
      )}
      <ol className={styles.concepts} aria-label={`Concepts in ${domain.name}`}>
        {domain.concepts.map((key, index) => (
          <li key={key}>
            <ConceptName conceptKey={key} title={titles[key]} />
            {!domain.builtin && (
              <span className={styles.actions}>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={pending || index === 0}
                  aria-label={`Move ${titles[key] ?? key} up`}
                  onClick={() => move(index, -1)}
                >
                  ↑
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={pending || index === domain.concepts.length - 1}
                  aria-label={`Move ${titles[key] ?? key} down`}
                  onClick={() => move(index, 1)}
                >
                  ↓
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={pending}
                  aria-label={`Remove ${titles[key] ?? key}`}
                  onClick={() =>
                    change(domain.concepts.filter((other) => other !== key))
                  }
                >
                  Remove
                </Button>
              </span>
            )}
          </li>
        ))}
      </ol>
      {!domain.concepts.length && (
        <p className={styles.hint}>This domain has no concepts yet.</p>
      )}
      {!domain.builtin &&
        (picking ? (
          <ConceptPicker
            concepts={concepts}
            onPick={(key) => {
              setPicking(false);
              if (!domain.concepts.includes(key))
                change([...domain.concepts, key]);
            }}
            onCancel={() => setPicking(false)}
          />
        ) : (
          <Button size="sm" disabled={pending} onClick={() => setPicking(true)}>
            Add concept
          </Button>
        ))}
      <Problem error={error} />
      {!domain.builtin &&
        (confirming ? (
          <div className={styles.confirm} role="group" aria-label="Confirm delete">
            <p>Delete “{domain.name}”? This cannot be undone.</p>
            <Button
              size="sm"
              variant="danger"
              pending={pending}
              onClick={() => run(() => deleteDomain(domain.id), () => onSelect(null))}
            >
              Delete domain
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        ) : (
          <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>
            Delete domain…
          </Button>
        ))}
    </section>
  );
}

function ConceptName({
  conceptKey,
  title,
}: {
  conceptKey: string;
  title: string | undefined;
}) {
  return (
    <span className={styles.name}>
      {title ?? <code>{conceptKey}</code>}
      {title !== undefined && title !== conceptKey && (
        <code className={styles.key}>{conceptKey}</code>
      )}
    </span>
  );
}

type Start = "empty" | "copy";

// One flow for a new domain: start empty and pick concepts, or start from a
// copy of `from` (the selected domain). Creating it selects its tab.
function NewDomain({
  from,
  titles,
  concepts,
  onSelect,
}: {
  from: DomainEntry;
  titles: Record<string, string>;
  concepts: FilterConcept[];
  onSelect: (id: string) => void;
}) {
  const { pending, error, run } = useAction(),
    [start, setStart] = useState<Start>(from.builtin ? "copy" : "empty"),
    [name, setName] = useState(from.builtin ? `${from.name} (copy)` : ""),
    [picked, setPicked] = useState<Picked[]>([]),
    [picking, setPicking] = useState(false),
    headingId = useId();
  function choose(next: Start) {
    setStart(next);
    setName(next === "copy" ? `${from.name} (copy)` : "");
  }
  function create() {
    if (start === "copy")
      run(
        () => duplicateDomain(from.id, name),
        (result) => onSelect(result.domain.id),
      );
    else
      run(
        () => createDomain(name, picked.map((concept) => concept.key)),
        (result) => onSelect(result.domain.id),
      );
  }
  // Not a form: Enter in the concept search must not create the domain.
  return (
    <section className={styles.block} aria-labelledby={headingId}>
      <h3 id={headingId}>New domain</h3>
      <SegmentedControl
        name="start"
        label="Start from"
        value={start}
        onChange={choose}
        options={[
          { value: "empty", label: "Empty" },
          { value: "copy", label: `Copy of ${from.name}` },
        ]}
      />
      <Field label="Name">
        <TextInput
          value={name}
          maxLength={80}
          onChange={(event) => setName(event.target.value)}
        />
      </Field>
      {start === "copy" ? (
        <p className={styles.hint}>
          Copies the {from.concepts.length} concepts of {from.name}
          {from.concepts.length
            ? `: ${from.concepts.map((key) => titles[key] ?? key).join(", ")}`
            : ""}
          . Edit them once the copy is made.
        </p>
      ) : (
        <>
          {picked.length > 0 && (
            <ol className={styles.concepts} aria-label="Concepts in the new domain">
              {picked.map((concept) => (
                <li key={concept.key}>
                  <ConceptName conceptKey={concept.key} title={concept.title} />
                  <span className={styles.actions}>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Remove ${concept.title}`}
                      onClick={() =>
                        setPicked(picked.filter((other) => other !== concept))
                      }
                    >
                      Remove
                    </Button>
                  </span>
                </li>
              ))}
            </ol>
          )}
          {picking ? (
            <ConceptPicker
              concepts={concepts}
              onPick={(key, concept) => {
                setPicking(false);
                if (!picked.some((other) => other.key === key))
                  setPicked([...picked, { key, title: concept.title }]);
              }}
              onCancel={() => setPicking(false)}
            />
          ) : (
            <Button size="sm" onClick={() => setPicking(true)}>
              Add concept
            </Button>
          )}
        </>
      )}
      <Button
        variant="primary"
        pending={pending}
        disabled={!name.trim()}
        onClick={create}
      >
        {start === "copy" ? "Create the copy" : "Create domain"}
      </Button>
      <Problem error={error} />
    </section>
  );
}
