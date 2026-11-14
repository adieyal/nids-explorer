// One number format for the whole explorer: thousands grouped with a no-break
// space (U+00A0) and a decimal point, never a decimal comma. "52 764", "32.8%",
// "R3 948". Built on the "en" locale with the comma group separator swapped,
// so the output does not depend on the runtime's en-ZA data.
const GROUP = " ";

function grouped(value: number, minDigits: number, maxDigits: number) {
  return new Intl.NumberFormat("en", {
    minimumFractionDigits: minDigits,
    maximumFractionDigits: maxDigits,
  })
    .format(value)
    .replaceAll(",", GROUP);
}

// A whole number: formatNumber(52764) === "52 764".
export function formatNumber(n: number) {
  return grouped(n, 0, 0);
}

// A value that may have a fraction, up to `maxDigits` decimals:
// formatDecimal(1500.25) === "1 500.25".
export function formatDecimal(n: number, maxDigits = 6) {
  return grouped(n, 0, maxDigits);
}

// A concept's unit when its values are calendar years: they are names, not
// quantities, so they print without a group separator ("1967", not "1 967").
const YEAR = "year";

// A concept's number: formatDecimal, except a calendar year, which is never
// grouped. `unit` is the concept's `unit`.
export function formatConceptNumber(n: number, unit: string | undefined, maxDigits = 1) {
  return unit === YEAR ? String(n) : formatDecimal(n, maxDigits);
}

// A distribution bucket's label from the backend ("R2,000–<5,000") with the
// explorer's thousands separator, a no-break space: "R2 000–<5 000". A year
// concept's label loses the comma and gets no separator: "1,960–1,969" is
// "1960–1969".
export function formatBucketLabel(label: string, unit: string | undefined) {
  return label.replace(/(\d),(?=\d{3}\b)/g, `$1${unit === YEAR ? "" : GROUP}`);
}

// A share in 0..1 as a percentage: formatPercent(0.328) === "32.8%".
export function formatPercent(share: number, digits = 1) {
  return grouped(share * 100, digits, digits) + "%";
}

// Rand, whole by default: formatMoney(3947.53) === "R3 948".
export function formatMoney(n: number, { cents = false }: { cents?: boolean } = {}) {
  const digits = cents ? 2 : 0,
    text = "R" + grouped(Math.abs(n), digits, digits);
  return n < 0 ? "-" + text : text;
}

// A numeric range as filters read it: "13–19", "13 to < 20", "≥ 60", "< 18".
// A null bound is open. Fractions keep up to six digits.
export function formatRange(
  a: number | null,
  b: number | null,
  { exclusiveUpper = false }: { exclusiveUpper?: boolean } = {},
) {
  const value = (n: number) => grouped(n, 0, 6);
  if (a !== null && b !== null)
    return exclusiveUpper
      ? `${value(a)} to < ${value(b)}`
      : `${value(a)}–${value(b)}`;
  if (a !== null) return `≥ ${value(a)}`;
  if (b !== null) return `${exclusiveUpper ? "<" : "≤"} ${value(b)}`;
  throw new Error("formatRange needs at least one bound");
}

// Whole-number display used across the explorer ("Not recorded" for no value).
export const number = (value: number | null | undefined) =>
  value == null ? "Not recorded" : formatNumber(value);

// A weighted estimate to three significant figures: formatEstimate(50771827)
// === "≈50 800 000". The "≈" says it is an estimate, never a count.
export function formatEstimate(n: number) {
  return "≈" + grouped(Number(n.toPrecision(3)), 0, 0);
}

// A weighted figure over fewer unweighted units than this is marked "low n".
export const LOW_N = 30;
