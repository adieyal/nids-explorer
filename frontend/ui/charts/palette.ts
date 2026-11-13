// Data colours, mirroring the data tokens in styles/tokens.css (design audit
// §3.1). CSS uses the tokens; this module is for SVG and computed styles. Text
// never wears these colours.
import type { Wave } from "../WaveSwitcher";

// A categorical slot. A concept's states keep their slot by state order, never
// by rank; slot n is --data-n.
export type Slot = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;
export type Swatch = Slot | "missing" | "deceased";

// Fixed order, validated with the dataviz validate_palette.js (light, #fff).
export const CATEGORICAL = [
  "#2a6fb8", // blue
  "#d0592a", // orange
  "#0e8a7a", // teal
  "#a87a00", // ochre
  "#c2507f", // magenta
  "#2f7d1a", // green
  "#5f4bc9", // violet
  "#c93c3b", // red
] as const;

// Missing reasons are never a hue: hatched for "no record", solid for a
// missing code. Deceased is cross-hatched.
export const MISSING = "#9aa4ae";
export const DECEASED = "#5a5f66";

// One hue, light to dark: heatmaps and percentiles. Ink text on the first four
// steps, white on the last two.
export const SEQUENTIAL = [
  "#eef4fa",
  "#c6dbee",
  "#9fc0de",
  "#6f9fcb",
  "#3f78ad",
  "#1f4e79",
] as const;

// Steps of the sequential ramp, so time reads as an order.
export const WAVE_COLOURS: Record<Wave, string> = {
  1: "#5b8fc0",
  2: "#3f78ad",
  3: "#2c659c",
  4: "#1a4572",
};

export const DIVERGING = { low: "#c2541f", mid: "#ecebe7", high: "#2c659c" };

export const slotColour = (slot: Slot) => CATEGORICAL[slot - 1];

// The CSS value for a swatch, for inline styles.
export function swatchVar(swatch: Swatch) {
  return typeof swatch === "number" ? `var(--data-${swatch})` : `var(--${swatch})`;
}

const INK = "#182b27";

function luminance(hex: string) {
  const channel = (offset: number) => {
    const c = parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

function contrast(a: string, b: string) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// A label set inside a filled mark is white or ink, whichever reads better.
export function textOn(fill: string): "#ffffff" | typeof INK {
  return contrast(fill, "#ffffff") >= contrast(fill, INK) ? "#ffffff" : INK;
}
