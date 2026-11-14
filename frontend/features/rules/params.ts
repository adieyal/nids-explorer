import { formatReadable, parseFilters, RuleSyntaxError } from "@/features/language";
import type { RuleCheck } from "./api";

// The rules page's URL state (docs/design/phase5.md §9.2): `wave`, `cohort`
// and the rule as `f=` compact texts, ANDed.

// The editor's text for the URL's `f=` texts: the readable form of their AND.
// Texts that don't parse are shown as written, each in parentheses, so the
// editor marks the error where it is.
export function ruleText(texts: readonly string[]): string {
  if (!texts.length) return "";
  try {
    const rule = parseFilters(texts)!;
    return formatReadable(rule.children.length === 1 ? rule.children[0] : rule);
  } catch (error) {
    if (!(error instanceof RuleSyntaxError)) throw error;
    return texts.length === 1 ? texts[0] : texts.map((text) => `(${text})`).join(" and ");
  }
}

// The query that holds a checked rule: `search` with `f` replaced by the
// check's compact texts. Null while the rule does not check.
export function checkedQuery(search: URLSearchParams, result: RuleCheck): URLSearchParams | null {
  if (!result.ok || result.filters === null) return null;
  const query = new URLSearchParams(search);
  query.delete("f");
  for (const text of result.filters) query.append("f", text);
  return query;
}
