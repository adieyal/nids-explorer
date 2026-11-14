"use client";
import { useActionState, useState } from "react";
import { Button, Sheet } from "@/ui";
import { deleteConcept, type ConceptActionState } from "../actions";
import { ActionMessage } from "./ConceptForm";
import styles from "./Concepts.module.css";

const IDLE: ConceptActionState = { status: "idle" };

// Edit and Delete for a user concept (docs/design/phase5.md §9.3). Delete opens
// a confirmation: cohorts that use the concept become invalid. The API refuses
// while other concepts read it (409 concept_in_use), and the sheet shows
// which. A successful delete redirects to /concepts.
export function ConceptActions({
  conceptKey,
  title,
  editHref,
}: {
  conceptKey: string;
  title: string;
  editHref: string;
}) {
  const [open, setOpen] = useState(false),
    [state, dispatch, pending] = useActionState(deleteConcept, IDLE);
  return (
    <>
      <Button href={editHref}>Edit</Button>
      <Button variant="danger" onClick={() => setOpen(true)}>
        Delete
      </Button>
      <Sheet open={open} onClose={() => setOpen(false)} title={`Delete “${title}”?`}>
        <form className={styles.sheetForm} action={dispatch}>
          <input type="hidden" name="key" value={conceptKey} />
          <p>
            <code>{conceptKey}</code> is deleted. Saved cohorts that use it become invalid
            until you repair them. Concepts that read it block the delete.
          </p>
          <ActionMessage state={state} />
          <div>
            <Button type="submit" variant="danger" pending={pending}>
              Delete concept
            </Button>
          </div>
        </form>
      </Sheet>
    </>
  );
}
