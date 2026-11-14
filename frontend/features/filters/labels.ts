import type { Concept } from "@/features/concepts";
import { MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";
import { formatDecimal } from "@/ui/format";
import { predicateLabel } from "./compound";
import type { Filter, Predicate } from "@/features/language";

// What the filter controls need from a catalogue concept.
export type FilterConcept = Pick<
  Concept,
  "key" | "title" | "entity" | "kind" | "states"
>;

// Keeps only what the filter controls use, so the client receives a small list.
export function filterConcepts(concepts: Concept[]): FilterConcept[] {
  return concepts.map(toFilterConcept);
}

// A concept fetched by key (curated or automatic), as the filter controls see it.
export function toFilterConcept({
  key,
  title,
  entity,
  kind,
  states,
}: FilterConcept): FilterConcept {
  return { key, title, entity, kind, states };
}

export function formatValue(value: number, concept: FilterConcept | undefined) {
  return (concept?.kind === "money" ? "R" : "") + formatDecimal(value);
}

export function reasonLabel(reason: string) {
  const known = missingReasonSchema.safeParse(reason);
  return known.success ? MISSING_REASON_LABELS[known.data] : reason;
}

// A filter as a chip reads, e.g. "Age 13–19" or "Marital status missing".
// A concept or state the catalogue does not know is shown by its key; the
// backend reports it as an issue.
export function filterLabel(
  filter: Filter,
  concept: FilterConcept | undefined,
): string {
  const title = concept?.title ?? filter.concept,
    value = (n: number) => formatValue(n, concept);
  let text: string;
  switch (filter.kind) {
    case "in": {
      const labels = filter.states.map(
        (state) =>
          concept?.states.find((known) => known.key === state)?.label ?? state,
      );
      text = `${title}: ${labels.join(", ")}`;
      break;
    }
    case "range": {
      const { minimum, maximum, upperInclusive } = filter,
        upper = upperInclusive ? "≤" : "<";
      if (minimum !== null && maximum !== null)
        text = upperInclusive
          ? `${title} ${value(minimum)}–${value(maximum)}`
          : `${title} ${value(minimum)} to < ${value(maximum)}`;
      else if (minimum !== null) text = `${title} ≥ ${value(minimum)}`;
      else if (maximum !== null) text = `${title} ${upper} ${value(maximum)}`;
      // The syntax needs a bound, so this only arises from a hand-built filter.
      else text = `${title}: any value`;
      break;
    }
    case "missing":
      text = filter.reasons.length
        ? `${title} missing (${filter.reasons.map(reasonLabel).join(", ")})`
        : `${title} missing`;
      break;
  }
  return filter.at === "view" ? text : `${text} · wave ${filter.at}`;
}

// A chip's whole expression as it reads, e.g. "not Marital status: Married
// (people with no record are excluded) or Age < 18": "not", "or", "and" and
// parentheses in words around each condition's label.
export function expressionLabel(
  predicate: Predicate,
  lookup: (key: string) => FilterConcept | undefined,
): string {
  return predicateLabel(predicate, (condition) =>
    filterLabel(condition, lookup(condition.concept)),
  );
}
