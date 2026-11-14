import { useState, type FormEvent, type ReactNode } from "react";
import type { FilterConcept } from "../labels";
import { textsFromExpression, type Literal } from "../compound";
import { FilterSyntaxError, type Filter as Condition } from "@/features/language";
import { RuleEditor } from "@/features/rules";
import { ConceptPicker } from "./ConceptPicker";
import styles from "./Filters.module.css";

// An open chip (docs/design/phase4.md §1.6). An OR of literals lists each
// alternative with its own "not" toggle; selecting one opens its condition
// editor (`editor`, shown under literal `open`; `open` past the end is a new
// alternative), and "or…" picks the concept of a new one. Every chip can be
// edited as text; a chip of any other shape (`literals` null) only so, with
// the field open.
export function ChipEditor({
  text,
  wave,
  cohort,
  literals,
  error,
  label,
  concepts,
  open,
  editor,
  onOpen,
  onAlternative,
  onLiterals,
  onTexts,
  onDone,
}: {
  text: string;
  wave: number;
  cohort: string | null;
  literals: Literal[] | null;
  error: string | undefined;
  label: (condition: Condition) => string;
  concepts: FilterConcept[];
  open: number | null;
  editor: ReactNode;
  onOpen: (literal: number | null) => void;
  onAlternative: (concept: string) => void;
  onLiterals: (literals: Literal[]) => void;
  onTexts: (texts: string[]) => void;
  onDone: () => void;
}) {
  const [picking, setPicking] = useState(false);
  return (
    <div className={styles.editor}>
      {literals && (
        <ul className={styles.literals} aria-label="Alternatives">
          {literals.map((item, index) => (
            <li key={index} className={styles.literal}>
              {index > 0 && <span className={styles.or}>or</span>}
              <div className={styles.literalRow}>
                <button
                  type="button"
                  className={styles.literalLabel}
                  aria-expanded={open === index}
                  onClick={() => onOpen(open === index ? null : index)}
                >
                  {label(item.condition)}
                </button>
                <label className={styles.inline}>
                  <input
                    type="checkbox"
                    checked={item.negated}
                    onChange={(event) =>
                      onLiterals(
                        literals.map((other, position) =>
                          position === index
                            ? { ...other, negated: event.target.checked }
                            : other,
                        ),
                      )
                    }
                  />
                  Not
                </label>
                {literals.length > 1 && (
                  <button
                    type="button"
                    className={styles.removeLiteral}
                    aria-label={`Remove alternative: ${label(item.condition)}`}
                    onClick={() =>
                      onLiterals(literals.filter((_, position) => position !== index))
                    }
                  >
                    ×
                  </button>
                )}
              </div>
              {open === index && editor}
            </li>
          ))}
          {open === literals.length && (
            <li className={styles.literal}>
              <span className={styles.or}>or</span>
              {editor}
            </li>
          )}
        </ul>
      )}
      {literals &&
        (picking ? (
          <ConceptPicker
            concepts={concepts}
            onPick={(key) => {
              setPicking(false);
              onAlternative(key);
            }}
            onCancel={() => setPicking(false)}
          />
        ) : (
          <button
            type="button"
            className={styles.add}
            onClick={() => {
              onOpen(null);
              setPicking(true);
            }}
          >
            or…
          </button>
        ))}
      {/* Remounted with the chip's text, so the field shows what the URL holds. */}
      <TextEditor
        key={text}
        text={text}
        wave={wave}
        cohort={cohort}
        error={error}
        open={!literals}
        onTexts={onTexts}
      />
      <button type="button" className={styles.done} onClick={onDone}>
        Done
      </button>
    </div>
  );
}

// The chip's decoded `f=` text in the rule editor (docs/design/phase5.md
// §9.2), which marks syntax errors as you type and checks the rule in `wave`.
// Applying parses it with the URL codec: an error is shown with its fragment
// and nothing changes; otherwise the chip becomes the expression's canonical
// chips. `error` is why the URL's own text does not parse.
function TextEditor({
  text,
  wave,
  cohort,
  error,
  open,
  onTexts,
}: {
  text: string;
  wave: number;
  cohort: string | null;
  error: string | undefined;
  open: boolean;
  onTexts: (texts: string[]) => void;
}) {
  const [draft, setDraft] = useState(text),
    [problem, setProblem] = useState<{ reason: string; fragment: string } | null>(
      null,
    );
  function apply(event: FormEvent) {
    event.preventDefault();
    try {
      const texts = textsFromExpression(draft.trim());
      setProblem(null);
      onTexts(texts);
    } catch (caught) {
      if (!(caught instanceof FilterSyntaxError)) throw caught;
      setProblem({ reason: caught.reason, fragment: caught.fragment });
    }
  }
  return (
    <details className={styles.asText} open={open}>
      <summary>Edit as text</summary>
      <form onSubmit={apply} className={styles.textForm}>
        <RuleEditor
          value={draft}
          mode="rule"
          wave={wave}
          cohort={cohort}
          onChange={setDraft}
          onCheck={() => undefined}
        />
        <p className={styles.hint}>
          <code>or</code> or <code>|</code>, <code>and</code> or <code>;</code>,{" "}
          <code>not</code> or <code>!</code>, <code>( )</code> groups.
        </p>
        {problem ? (
          <p className={styles.problem} role="alert">
            {problem.reason}: <code>{problem.fragment}</code>
          </p>
        ) : (
          error && <p className={styles.problem}>{error}</p>
        )}
        <button type="submit" className={styles.done}>
          Apply
        </button>
      </form>
    </details>
  );
}
