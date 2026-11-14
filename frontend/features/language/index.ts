// The rule language codec (docs/design/phase5.md §9.1): types, the parser in
// both styles, the formatters, autocomplete context and offset conversion.
// The `f=` names of phase 4 (parseExpression, parseFilters, formatExpression,
// formatFilters, parseFilter, formatFilter) keep their contracts.
export { expectedAt } from "./completion";
export { RELATIVES, formatFilter, formatNumber, parseFilter } from "./compact";
export {
  formatCompact,
  formatDefinition,
  formatExpression,
  formatFilters,
  formatReadable,
} from "./formatting";
export {
  parseDefinition,
  parseExpression,
  parseFilters,
  parseRule,
  tokenize,
  type Highlight,
  type ParsedDefinition,
  type ParsedRule,
  type Spans,
} from "./parser";
export {
  FilterSyntaxError,
  RuleSyntaxError,
  codePointOffset,
  utf16Offset,
} from "./spans";
export type * from "./types";
