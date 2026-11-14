"use client";
import {
  autocompletion,
  completionKeymap,
  type Completion,
  type CompletionContext,
  type CompletionResult,
} from "@codemirror/autocomplete";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { forceLinting, linter, type Diagnostic as LintDiagnostic } from "@codemirror/lint";
import { RangeSetBuilder } from "@codemirror/state";
import {
  Decoration,
  EditorView,
  ViewPlugin,
  keymap,
  type DecorationSet,
  type ViewUpdate,
} from "@codemirror/view";
import { useEffect, useRef, useState } from "react";
import { conceptEntry, searchConcepts } from "@/features/concepts";
import {
  RELATIVES,
  RuleSyntaxError,
  expectedAt,
  parseDefinition,
  parseRule,
  tokenize,
  utf16Offset,
  type Highlight,
} from "@/features/language";
import {
  checkDefinition,
  checkRule,
  type DefinitionCheck,
  type Diagnostic,
  type RuleCheck,
} from "../api";
import { codecCompletions, startingWith } from "../completions";
import styles from "./Rules.module.css";

// How long after the last keystroke that parses the editor checks the text.
export const CHECK_DELAY_MS = 300;

type Mode =
  | { mode: "rule"; onCheck: (result: RuleCheck | null) => void }
  | {
      mode: "definition";
      // The user concept being edited, sent with the check so that cycles
      // through it are found.
      conceptKey?: string;
      onCheck: (result: DefinitionCheck | null) => void;
    };

export type RuleEditorProps = {
  value: string;
  wave: number;
  cohort: string | null;
  onChange: (text: string) => void;
} & Mode;

// The rule editor (docs/design/phase5.md §9.2), a CodeMirror 6 client leaf.
// It highlights with the codec's tokenizer and marks syntax errors as you
// type. CHECK_DELAY_MS after the last change that parses, it asks the API to
// check the text (`POST /rules/check`, or `/concepts/check` in definition
// mode), aborting the request before; the answer goes to `onCheck` and its
// errors and warnings into the editor. `onCheck(null)` means the current text
// has no answer: it is empty, doesn't parse, is being checked, or the check
// failed (the editor shows why).
export function RuleEditor(props: RuleEditorProps) {
  const { value, mode, wave, cohort } = props,
    conceptKey = props.mode === "definition" ? props.conceptKey : undefined,
    host = useRef<HTMLDivElement>(null),
    view = useRef<EditorView | null>(null),
    latest = useRef(props),
    answer = useRef<{ text: string; result: RuleCheck | DefinitionCheck } | null>(null),
    [failure, setFailure] = useState<string | null>(null);
  useEffect(() => {
    latest.current = props;
  });

  useEffect(() => {
    const editor = new EditorView({
      parent: host.current!,
      doc: latest.current.value,
      extensions: [
        history(),
        keymap.of([...completionKeymap, ...defaultKeymap, ...historyKeymap]),
        autocompletion({ override: [(context) => complete(context, latest.current.mode)] }),
        linter((current) => diagnostics(current, latest.current.mode, answer.current), {
          delay: 0,
        }),
        highlighting,
        EditorView.lineWrapping,
        EditorView.contentAttributes.of({
          "aria-label": latest.current.mode === "rule" ? "Rule text" : "Definition text",
          "aria-multiline": "true",
          spellcheck: "false",
        }),
        EditorView.updateListener.of((update: ViewUpdate) => {
          if (update.docChanged) latest.current.onChange(update.state.doc.toString());
        }),
      ],
    });
    view.current = editor;
    return () => {
      editor.destroy();
      view.current = null;
    };
  }, []);

  // A value set from outside (the page, a parent's reset) replaces the text.
  useEffect(() => {
    const editor = view.current;
    if (editor && editor.state.doc.toString() !== value)
      editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: value } });
  }, [value]);

  useEffect(() => {
    setFailure(null);
    latest.current.onCheck(null);
    if (!value.trim() || !parses(value, mode)) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      const request =
        mode === "rule"
          ? checkRule({ text: value, wave, cohort, count: true, sql: false }, controller.signal)
          : checkDefinition(value, conceptKey ?? null, controller.signal);
      request.then(
        (result) => {
          if (controller.signal.aborted) return;
          answer.current = { text: value, result };
          if (view.current) forceLinting(view.current);
          (latest.current.onCheck as (result: RuleCheck | DefinitionCheck) => void)(result);
        },
        (error: unknown) => {
          if (controller.signal.aborted) return;
          setFailure(error instanceof Error ? error.message : String(error));
        },
      );
    }, CHECK_DELAY_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value, mode, wave, cohort, conceptKey]);

  return (
    <div className={styles.field}>
      <div ref={host} className={styles.editor} />
      {failure && (
        <p className={styles.problem} role="alert">
          The rule could not be checked: {failure}
        </p>
      )}
    </div>
  );
}

function parses(text: string, mode: "rule" | "definition"): boolean {
  try {
    if (mode === "rule") parseRule(text);
    else parseDefinition(text);
    return true;
  } catch (error) {
    if (error instanceof RuleSyntaxError) return false;
    throw error;
  }
}

// The syntax error of the text, else the API's errors and warnings when they
// answer this text. API offsets are code points.
function diagnostics(
  view: EditorView,
  mode: "rule" | "definition",
  answer: { text: string; result: RuleCheck | DefinitionCheck } | null,
): LintDiagnostic[] {
  const text = view.state.doc.toString();
  if (!text.trim()) return [];
  try {
    if (mode === "rule") parseRule(text);
    else parseDefinition(text);
  } catch (error) {
    if (!(error instanceof RuleSyntaxError)) throw error;
    return [{ from: error.start, to: error.end, severity: "error", message: error.reason }];
  }
  if (answer?.text !== text) return [];
  const placed = (items: Diagnostic[], severity: "error" | "warning") =>
    items.flatMap((item): LintDiagnostic[] =>
      item.start === null || item.end === null
        ? []
        : [
            {
              from: utf16Offset(text, item.start),
              to: utf16Offset(text, item.end),
              severity,
              message: item.message,
            },
          ],
    );
  return [...placed(answer.result.errors, "error"), ...placed(answer.result.warnings, "warning")];
}

// A `mother.`, `father.` or `partner.` prefix on the word being typed.
const RELATIVE_PREFIX = new RegExp(`^(?:${RELATIVES.join("|")})\\.`);

// Completions from `expectedAt`: concepts from the concept search, states
// from the concept's definition (fetched once per key for the page), the
// rest from the codec. After a relative's prefix only concepts are offered,
// searched without it. Unasked, the list opens only while a word is typed or
// right after `@`, `{`, `,` or `(`.
async function complete(
  context: CompletionContext,
  mode: "rule" | "definition",
): Promise<CompletionResult | null> {
  const text = context.state.doc.toString(),
    expectation = expectedAt(text, context.pos, mode),
    typed = text.slice(expectation.replace.start, context.pos),
    relative = RELATIVE_PREFIX.exec(typed)?.[0] ?? "",
    from = expectation.replace.start + relative.length,
    prefix = typed.slice(relative.length);
  if (!context.explicit && !typed && !/[@{,(]\s*$/.test(text.slice(0, context.pos))) return null;
  const options: Completion[] = [];
  for (const option of expectation.options) {
    if (option.kind === "concept" && prefix) {
      const controller = new AbortController();
      context.addEventListener("abort", () => controller.abort(), { onDocChange: true });
      const found = await searchConcepts(prefix, 20, controller.signal);
      options.push(
        ...found.map((concept) => ({ label: concept.key, detail: concept.title, type: "variable" })),
      );
    } else if (option.kind === "state") {
      // The state belongs to the concept, whoever's value is read.
      const entry = await conceptEntry(option.concept.replace(RELATIVE_PREFIX, ""));
      options.push(
        ...startingWith(
          entry.states.map((state) => ({ label: state.key, detail: state.label, type: "enum" })),
          prefix,
        ),
      );
    }
  }
  if (!relative) options.push(...codecCompletions(expectation, prefix));
  return options.length ? { from, options, filter: false } : null;
}

const MARKS: Partial<Record<Highlight["kind"], Decoration>> = {
  keyword: Decoration.mark({ class: styles.keyword }),
  number: Decoration.mark({ class: styles.number }),
  string: Decoration.mark({ class: styles.string }),
  atom: Decoration.mark({ class: styles.atom }),
  symbol: Decoration.mark({ class: styles.symbol }),
  bad: Decoration.mark({ class: styles.bad }),
};

function marks(view: EditorView): DecorationSet {
  const builder = new RangeSetBuilder<Decoration>();
  for (const token of tokenize(view.state.doc.toString())) {
    const mark = MARKS[token.kind];
    if (mark) builder.add(token.start, token.end, mark);
  }
  return builder.finish();
}

const highlighting = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet;
    constructor(view: EditorView) {
      this.decorations = marks(view);
    }
    update(update: ViewUpdate) {
      if (update.docChanged) this.decorations = marks(update.view);
    }
  },
  { decorations: (plugin) => plugin.decorations },
);
