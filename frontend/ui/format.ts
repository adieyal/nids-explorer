// Whole-number display used across the explorer ("Not recorded" for no value).
export const number = (value: number | null | undefined) =>
  value == null
    ? "Not recorded"
    : value.toLocaleString("en-ZA", { maximumFractionDigits: 0 });
