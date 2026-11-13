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

// The person page's "Edit domains" panel, for the selected domain plus a form
// for a new one. `titles` names the selected domain's concepts by key.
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
    // Shows another domain (null: the default) at the domain tabs.
    onSelect = (id: string | null) =>
      navigate(
        href(pathname, new URLSearchParams(search), { domain: id }) +
          "#domains",
        { scroll: false },
      );
  return (
    <div className={styles.editor}>
      <button
        type="button"
        className="button secondary"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? "Close domain editor" : "Edit domains"}
      </button>
      {open && (
        <section className={styles.panel} aria-label="Edit domains">
          {/* Keyed so drafts reset when another domain is selected. */}
          <SelectedDomain
            key={selected.id}
            domain={selected}
            titles={titles}
            concepts={concepts}
            onSelect={onSelect}
          />
          <NewDomain concepts={concepts} onSelect={onSelect} />
        </section>
      )}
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
    <div className={styles.block}>
      <h3>{domain.builtin ? domain.name : `Your domain “${domain.name}”`}</h3>
      {domain.builtin && (
        <p className={styles.hint}>
          Built-in domains are read-only. Duplicate one to customise it.
        </p>
      )}
      {!domain.builtin && (
        <form className={styles.row} onSubmit={rename}>
          <label>
            Name
            <input
              value={name}
              maxLength={80}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <button disabled={pending || name === domain.name}>Rename</button>
        </form>
      )}
      <ol className={styles.concepts} aria-label={`Concepts in ${domain.name}`}>
        {domain.concepts.map((key, index) => (
          <li key={key}>
            <ConceptName conceptKey={key} title={titles[key]} />
            {!domain.builtin && (
              <span className={styles.actions}>
                <button
                  type="button"
                  className="secondary"
                  disabled={pending || index === 0}
                  aria-label={`Move ${titles[key] ?? key} up`}
                  onClick={() => move(index, -1)}
                >
                  ↑
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={pending || index === domain.concepts.length - 1}
                  aria-label={`Move ${titles[key] ?? key} down`}
                  onClick={() => move(index, 1)}
                >
                  ↓
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={pending}
                  aria-label={`Remove ${titles[key] ?? key}`}
                  onClick={() =>
                    change(domain.concepts.filter((other) => other !== key))
                  }
                >
                  Remove
                </button>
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
          <button
            type="button"
            className="secondary"
            disabled={pending}
            onClick={() => setPicking(true)}
          >
            Add concept
          </button>
        ))}
      <Problem error={error} />
      <Duplicate domain={domain} onSelect={onSelect} />
      {!domain.builtin &&
        (confirming ? (
          <div className={styles.confirm} role="group" aria-label="Confirm delete">
            <p>Delete “{domain.name}”? This cannot be undone.</p>
            <button
              type="button"
              className={styles.danger}
              disabled={pending}
              onClick={() => run(() => deleteDomain(domain.id), () => onSelect(null))}
            >
              Delete domain
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setConfirming(false)}
            >
              Cancel
            </button>
          </div>
        ) : (
          <button
            type="button"
            className={styles.danger}
            onClick={() => setConfirming(true)}
          >
            Delete domain…
          </button>
        ))}
    </div>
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

function Duplicate({
  domain,
  onSelect,
}: {
  domain: DomainEntry;
  onSelect: (id: string) => void;
}) {
  const { pending, error, run } = useAction(),
    [name, setName] = useState<string | null>(null);
  if (name === null)
    return (
      <button
        type="button"
        className="secondary"
        onClick={() => setName(`${domain.name} (copy)`)}
      >
        {domain.builtin ? "Duplicate to customise" : "Duplicate"}
      </button>
    );
  return (
    <form
      className={styles.row}
      onSubmit={(event) => {
        event.preventDefault();
        run(
          () => duplicateDomain(domain.id, name),
          (result) => onSelect(result.domain.id),
        );
      }}
    >
      <label>
        Name of the copy
        <input
          value={name}
          maxLength={80}
          autoFocus
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <button disabled={pending}>Duplicate</button>
      <button type="button" className="secondary" onClick={() => setName(null)}>
        Cancel
      </button>
      <Problem error={error} />
    </form>
  );
}

function NewDomain({
  concepts,
  onSelect,
}: {
  concepts: FilterConcept[];
  onSelect: (id: string) => void;
}) {
  const { pending, error, run } = useAction(),
    [name, setName] = useState(""),
    [picked, setPicked] = useState<Picked[]>([]),
    [picking, setPicking] = useState(false),
    headingId = useId();
  // Not a form: Enter in the concept search must not create the domain.
  return (
    <div className={styles.block} role="group" aria-labelledby={headingId}>
      <h3 id={headingId}>New domain</h3>
      <label>
        Name
        <input
          value={name}
          maxLength={80}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      {picked.length > 0 && (
        <ol className={styles.concepts} aria-label="Concepts in the new domain">
          {picked.map((concept) => (
            <li key={concept.key}>
              <ConceptName conceptKey={concept.key} title={concept.title} />
              <span className={styles.actions}>
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Remove ${concept.title}`}
                  onClick={() =>
                    setPicked(picked.filter((other) => other !== concept))
                  }
                >
                  Remove
                </button>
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
        <button
          type="button"
          className="secondary"
          onClick={() => setPicking(true)}
        >
          Add concept
        </button>
      )}
      <button
        type="button"
        disabled={pending || !name.trim()}
        onClick={() =>
          run(
            () =>
              createDomain(
                name,
                picked.map((concept) => concept.key),
              ),
            (result) => {
              setName("");
              setPicked([]);
              onSelect(result.domain.id);
            },
          )
        }
      >
        Create domain
      </button>
      <Problem error={error} />
    </div>
  );
}
