import { SegmentedControl } from "./SegmentedControl";

export type Wave = 1 | 2 | 3 | 4;
export const WAVES: readonly Wave[] = [1, 2, 3, 4];

// The page-level wave choice: W1–W4 as links, with per-wave counts when given.
// hrefFor runs here (on the server when the caller is a Server Component), and
// the client SegmentedControl receives plain hrefs.
export function WaveSwitcher({
  wave,
  hrefFor,
  counts,
}: {
  wave: Wave;
  hrefFor: (w: Wave) => string;
  counts?: Record<Wave, number>;
}) {
  return (
    <SegmentedControl
      name="wave"
      label="Wave"
      value={wave}
      options={WAVES.map((w) => ({
        value: w,
        label: `W${w}`,
        count: counts?.[w],
        href: hrefFor(w),
      }))}
    />
  );
}
