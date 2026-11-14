"use client";
import { useSearchParams } from "next/navigation";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { Button, Chip, WAVES, type Wave } from "@/ui";
import { WaveRuler } from "@/ui/charts";
import {
  GROUP_LIMIT,
  MORE_LIMIT,
  searchRequest,
  type SearchGroup,
  type SearchKind,
  type SearchResults,
} from "../api";
import { hrefFor, type Target } from "../links";
import { pagesFor } from "../pages";
import styles from "./CommandPalette.module.css";

// The Cmd-K palette (docs/design/phase7.md §1.4): a modal <dialog> holding a
// combobox over one listbox of grouped results.

export const SEARCH_DELAY_MS = 120;
// Without an answer for this long, the status says "Searching…".
export const SLOW_MS = 300;

type GroupKind = SearchKind | "page";

const HEADINGS: Record<GroupKind, string> = {
  page: "Pages",
  cohort: "Cohorts",
  view: "Views",
  concept: "Concepts",
  variable: "Variables",
  person: "People",
  household: "Households",
};
const VIEW_PAGES = { overview: "Overview", transitions: "Cohorts over time" };

type Option = {
  id: string;
  // The result it opens, or the kind a "Show more" option narrows to.
  open: Target | { more: SearchKind };
  content: ReactNode;
};
type OptionGroup = { kind: GroupKind; options: Option[] };

const plural = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`;

function ruler(waves: readonly number[]) {
  return (
    <WaveRuler
      present={Object.fromEntries(WAVES.map((w) => [w, waves.includes(w)])) as Record<Wave, boolean>}
    />
  );
}

// One line of detail under a name.
const detail = (...parts: (string | null)[]) => parts.filter(Boolean).join(" · ");

function row(primary: string, secondary: string, waves?: readonly number[]): ReactNode {
  return (
    <>
      <span className={styles.text}>
        <strong>{primary}</strong>
        {secondary && <small>{secondary}</small>}
      </span>
      {waves && ruler(waves)}
    </>
  );
}

function content(target: Target): ReactNode {
  switch (target.kind) {
    case "page":
      return row(target.item.label, "");
    case "cohort":
      return row(target.item.name, `${target.item.kind} · W${target.item.wave}`);
    case "view":
      return row(target.item.name, VIEW_PAGES[target.item.page]);
    case "concept":
      return row(target.item.title, target.item.kind, target.item.waves);
    case "variable":
      return (
        <>
          <span className={styles.text}>
            <strong className={styles.code}>{target.item.column}</strong>
            <small>{target.item.label}</small>
          </span>
          {ruler(target.item.waves)}
        </>
      );
    case "person": {
      const { pid, gender, born, waves } = target.item;
      return row(
        `Person ${pid}`,
        detail(
          gender ? gender.charAt(0).toUpperCase() + gender.slice(1).replaceAll("_", " ") : null,
          born === null ? null : `born ${born}`,
          plural(waves.length, "wave"),
        ),
      );
    }
    case "household": {
      const { wave, hhid, residents } = target.item;
      return row(
        `Household ${hhid}`,
        detail(`Wave ${wave}`, residents === null ? null : plural(residents, "resident")),
      );
    }
  }
}

function targetKey(target: Target): string {
  switch (target.kind) {
    case "page":
      return target.item.path;
    case "cohort":
    case "view":
      return target.item.id;
    case "concept":
      return target.item.key;
    case "variable":
      return `${target.item.module}.${target.item.column}`;
    case "person":
      return String(target.item.pid);
    case "household":
      return `${target.item.wave}-${target.item.hhid}`;
  }
}

// The group's items as targets (the discriminated union does not distribute
// over `items` by itself).
function targets(group: SearchGroup): Target[] {
  return group.items.map((item) => ({ kind: group.kind, item }) as Target);
}

// The listbox's groups: the static pages, then each answered group in the
// backend's order. A group with `more` ends in a "Show more" option, unless
// the palette already narrowed to that kind.
function groupsOf(
  query: string,
  kind: SearchKind | null,
  results: SearchResults | null,
): OptionGroup[] {
  const out: OptionGroup[] = [];
  const pages = kind === null ? pagesFor(query) : [];
  if (pages.length)
    out.push({
      kind: "page",
      options: pages.map((item) => ({
        id: `opt-page-${item.path}`,
        open: { kind: "page", item },
        content: content({ kind: "page", item }),
      })),
    });
  for (const group of results?.groups ?? []) {
    // The previous answer may still be listing other kinds.
    if (kind !== null && group.kind !== kind) continue;
    const options: Option[] = targets(group).map((target) => ({
      id: `opt-${group.kind}-${targetKey(target)}`,
      open: target,
      content: content(target),
    }));
    if (group.more && kind === null)
      options.push({
        id: `opt-more-${group.kind}`,
        open: { more: group.kind },
        content: (
          <span className={styles.more}>
            Show more {HEADINGS[group.kind].toLowerCase()}
          </span>
        ),
      });
    if (options.length) out.push({ kind: group.kind, options });
  }
  return out;
}

// The dialog stays mounted; the combobox inside it exists only while open, so
// each opening starts empty. Focus goes back to the element that had it before.
export function CommandPalette({
  open,
  onClose,
  navigate,
}: {
  open: boolean;
  onClose: () => void;
  navigate: (target: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null),
    // Set while this component closes the dialog, so its `close` event is not
    // taken for the browser's own.
    closing = useRef(false);
  useEffect(() => {
    const element = dialog.current;
    if (!open || !element) return;
    const opener = document.activeElement as HTMLElement | null;
    element.showModal();
    return () => {
      closing.current = element.open;
      element.close();
      if (opener?.isConnected) opener.focus();
    };
  }, [open]);
  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      aria-label="Search"
      // Closed from outside our state (the browser's own close request).
      onClose={() => {
        if (closing.current) closing.current = false;
        else if (!dialog.current?.open) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          onClose();
        }
      }}
    >
      {open && <Palette onClose={onClose} navigate={navigate} />}
    </dialog>
  );
}

function Palette({
  onClose,
  navigate,
}: {
  onClose: () => void;
  navigate: (target: string) => void;
}) {
  const search = useSearchParams(),
    listId = useId(),
    [query, setQuery] = useState(""),
    [kind, setKind] = useState<SearchKind | null>(null),
    [active, setActive] = useState(0),
    // The newest answer, tagged with the request it answers.
    [answer, setAnswer] = useState<{
      key: string;
      results: SearchResults | null;
      error: string | null;
    } | null>(null),
    [slowKey, setSlowKey] = useState<string | null>(null),
    text = query.trim(),
    key = `${kind ?? ""}\n${text}`,
    pending = answer?.key !== key;

  // The request follows the text and the kind filter: debounced, and aborted
  // by the next one.
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchRequest(
        text,
        kind ? [kind] : null,
        kind ? MORE_LIMIT : GROUP_LIMIT,
        controller.signal,
      ).then(
        (results) => {
          if (!controller.signal.aborted) setAnswer({ key, results, error: null });
        },
        (error: unknown) => {
          if (!controller.signal.aborted)
            setAnswer({
              key,
              results: null,
              error: error instanceof Error ? error.message : String(error),
            });
        },
      );
    }, SEARCH_DELAY_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [key, text, kind]);

  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => setSlowKey(key), SLOW_MS);
    return () => clearTimeout(timer);
  }, [pending, key]);

  // Until this request answers, the previous answer stays on screen.
  const groups = useMemo(
    () => groupsOf(text, kind, answer?.results ?? null),
    [text, kind, answer],
  );
  const options = groups.flatMap((group) => group.options),
    signature = options.map((option) => option.id).join("|"),
    [seen, setSeen] = useState(signature);
  // The first option is active after each result update.
  if (seen !== signature) {
    setSeen(signature);
    setActive(0);
  }
  const current = options[active] as Option | undefined;
  useEffect(() => {
    if (current) document.getElementById(`${listId}${current.id}`)?.scrollIntoView({ block: "nearest" });
  }, [current, listId]);

  function choose(option: Option, newTab: boolean) {
    if ("more" in option.open) {
      setKind(option.open.more);
      return;
    }
    const target = hrefFor(option.open, new URLSearchParams(search));
    if (newTab) {
      window.open(target, "_blank", "noopener");
      return;
    }
    onClose();
    navigate(target);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp": {
        event.preventDefault();
        const step = event.key === "ArrowDown" ? 1 : -1;
        if (options.length) setActive((index) => (index + step + options.length) % options.length);
        break;
      }
      case "Enter":
        event.preventDefault();
        if (current) choose(current, event.ctrlKey || event.metaKey);
        break;
      case "Backspace":
        if (!query && kind) {
          event.preventDefault();
          setKind(null);
        }
        break;
    }
  }

  const count = options.filter((option) => !("more" in option.open)).length,
    failure = answer?.key === key ? answer.error : null,
    searching = pending && slowKey === key,
    status = failure
      ? `Search unavailable: ${failure}`
      : pending
        ? searching
          ? "Searching…"
          : ""
        : count === 0
          ? text
            ? `No matches for “${text}”`
            : "Type to search."
          : plural(count, "result");

  return (
    <div className={styles.palette}>
      <div className={styles.bar}>
        <svg className={styles.glass} viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
          <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        {kind && <Chip label={HEADINGS[kind]} tone="accent" />}
        <input
          className={styles.input}
          role="combobox"
          aria-label={kind ? `Search ${HEADINGS[kind].toLowerCase()}` : "Search"}
          aria-expanded={options.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={current ? `${listId}${current.id}` : undefined}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={onKeyDown}
          maxLength={100}
          placeholder="Search people, households, cohorts, concepts, variables…"
          autoComplete="off"
          spellCheck={false}
        />
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
      <div id={listId} role="listbox" aria-label="Results" className={styles.list} hidden={!options.length}>
        {groups.map(({ kind: groupKind, options: items }) => (
          <div
            key={groupKind}
            role="group"
            aria-labelledby={`${listId}-${groupKind}`}
            className={styles.group}
          >
            <div id={`${listId}-${groupKind}`} className={styles.heading}>
              {HEADINGS[groupKind]}
            </div>
            {items.map((option) => (
              <div
                key={option.id}
                id={`${listId}${option.id}`}
                role="option"
                aria-selected={option === current}
                className={styles.option}
                onMouseMove={() => setActive(options.indexOf(option))}
                onClick={(event) => choose(option, event.ctrlKey || event.metaKey)}
              >
                {option.content}
              </div>
            ))}
          </div>
        ))}
      </div>
      <p
        role="status"
        className={failure || searching || (!pending && count === 0) ? styles.status : "sr-only"}
      >
        {status}
      </p>
    </div>
  );
}
