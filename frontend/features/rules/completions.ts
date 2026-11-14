import type { Completion } from "@codemirror/autocomplete";
import { RELATIVES, type Expectation } from "@/features/language";
import { MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";

// The completions the codec answers itself (docs/design/phase5.md §9.2):
// keywords, relatives, wave variables, functions, missing reasons and wave
// numbers.
// Concepts and states need the API and are added by the editor. `expectedAt`
// does not filter by the word being typed, so every option here must start
// with `prefix`.
export function codecCompletions(expectation: Expectation, prefix: string): Completion[] {
  const options = expectation.options.flatMap((option): Completion[] => {
    switch (option.kind) {
      case "keyword":
        return option.words.map((word) => ({ label: word, type: "keyword" }));
      case "relative":
        return RELATIVES.map((name) => ({ label: name, type: "keyword", detail: "relative", apply: `${name}.` }));
      case "variable":
        return option.names.map((name) => ({ label: name, type: "variable", detail: "wave" }));
      case "function":
        return option.names.map((name) => ({ label: name, type: "function", apply: `${name}(` }));
      case "reason":
        return missingReasonSchema.options.map((reason) => ({
          label: reason,
          type: "enum",
          detail: MISSING_REASON_LABELS[reason],
        }));
      case "wave":
        return [1, 2, 3, 4].map((wave) => ({ label: String(wave), type: "constant", detail: "wave" }));
      default:
        return [];
    }
  });
  return startingWith(options, prefix);
}

export function startingWith(options: Completion[], prefix: string): Completion[] {
  return options.filter((option) => option.label.startsWith(prefix));
}
