"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useActionState, useEffect, useState, type ReactNode } from "react";
import { DEFAULT_CHARTS } from "@/features/charts";
import { useNavigate } from "@/features/shell";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { Button, Field, Select, Sheet, TextInput } from "@/ui";
import { createView, updateView } from "../actions";
import {
  VIEW,
  applyView,
  modified,
  type Param,
  type SavedView,
  type ViewActionState,
} from "../api";
import styles from "./Views.module.css";

type Action = (state: ViewActionState, form: FormData) => Promise<ViewActionState>;
const IDLE: ViewActionState = { status: "idle" };

// A button that opens a sheet holding a form for `action`, with `hidden`
// fields; it closes when the action is done (saving redirects instead).
export function ViewSheet({
  label,
  title,
  action,
  hidden,
  submit,
  variant = "secondary",
  children,
}: {
  label: string;
  title: string;
  action: Action;
  hidden: Record<string, string>;
  submit: string;
  variant?: "secondary" | "ghost" | "danger";
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false),
    [state, dispatch, pending] = useActionState(action, IDLE);
  useEffect(() => {
    if (state.status === "done") setOpen(false);
  }, [state]);
  return (
    <>
      <Button size="sm" variant={variant} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <Sheet open={open} onClose={() => setOpen(false)} title={title}>
        <form className={styles.sheetForm} action={dispatch}>
          {Object.entries(hidden).map(([name, value]) => (
            <input key={name} type="hidden" name={name} value={value} />
          ))}
          {children}
          {state.status === "failed" && (
            <div className={styles.failed} role="alert">
              <p>{state.message}</p>
              {state.issues.length ? (
                <ul>
                  {state.issues.map((issue, index) => (
                    <li key={index}>
                      {issue.concept ? `${issue.concept}: ` : ""}
                      {issue.message}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          )}
          <div>
            <Button
              type="submit"
              variant={variant === "danger" ? "danger" : "primary"}
              pending={pending}
            >
              {submit}
            </Button>
          </div>
        </form>
      </Sheet>
    </>
  );
}

export function ViewNameField({ defaultValue = "" }: { defaultValue?: string }) {
  return (
    <Field label="Name" hint="Names are unique.">
      <TextInput name="name" required maxLength={80} defaultValue={defaultValue} />
    </Field>
  );
}

// The overview's saved views: the applied one ("View: <name>", "modified"
// when the URL's wave or charts differ), a select applying another to the
// current cohort and filters, and saving the URL's wave and charts as a view.
// `wave` is the wave the overview shows. Charts are edited in the URL without
// a server render, so the keys are read from the URL here.
export function ViewMenu({ views, wave }: { views: SavedView[]; wave: number }) {
  const search = useSearchParams(),
    navigate = useNavigate(),
    label = search.get(VIEW),
    applied = views.find((view) => view.id === label) ?? null,
    charts = search.getAll("c"),
    params: Param[] = [
      ["wave", String(wave)],
      ...(charts.length ? charts : DEFAULT_CHARTS).map((text): Param => ["c", text]),
    ],
    keys = JSON.stringify(params);
  return (
    <div className={styles.menu}>
      {applied ? (
        <span className={styles.applied}>
          View: <strong>{applied.name}</strong>
          {modified(applied, search) && <span className={styles.modified}>modified</span>}
        </span>
      ) : label ? (
        <span className={styles.applied}>The view in this link no longer exists.</span>
      ) : null}
      {views.length > 0 && (
        <Select
          aria-label="Apply a saved view"
          className={styles.select}
          value={applied?.id ?? ""}
          onChange={(event) => {
            const view = views.find((v) => v.id === event.target.value);
            if (view) navigate(href("/", applyView(view, search)));
          }}
        >
          <option value="" disabled>
            Apply a view…
          </option>
          {views.map((view) => (
            <option key={view.id} value={view.id}>
              {view.name}
            </option>
          ))}
        </Select>
      )}
      {applied && modified(applied, search) && (
        <ViewSheet
          label="Update view"
          title={`Update “${applied.name}”`}
          action={updateView}
          hidden={{ id: applied.id, params: keys }}
          submit="Update"
          variant="ghost"
        >
          <p className={styles.note}>
            Replace the view’s wave and charts with the ones shown now.
          </p>
        </ViewSheet>
      )}
      <ViewSheet
        label="Save view"
        title="Save this view"
        action={createView}
        hidden={{ params: keys, search: search.toString() }}
        submit="Save"
        variant="ghost"
      >
        <p className={styles.note}>
          A view keeps the wave and the charts. It applies to any cohort and
          filters, so neither is saved with it.
        </p>
        <ViewNameField />
      </ViewSheet>
      <Link className={styles.manage} href={href("/views", scopeQuery(search))}>
        Saved views
      </Link>
    </div>
  );
}
