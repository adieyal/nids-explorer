"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { href } from "@/lib/api";
import { readScope, withScope, type WeightKind } from "@/lib/scope";
import { Button, SegmentedControl } from "@/ui";

const UNWEIGHTED = "unweighted";
type Choice = WeightKind | typeof UNWEIGHTED;

// Unweighted | Weighted (cross-sectional) [| Panel], as links that set
// `weights=` on the current URL and keep everything else, so a chart added in
// the browser survives. `panel` offers panel weights: "enabled" when the page
// follows a cohort from wave 1, "disabled" (with its reason) otherwise;
// without it the choice isn't offered.
export function WeightToggle({ panel }: { panel?: "enabled" | "disabled" }) {
  const pathname = usePathname(),
    search = useSearchParams(),
    scope = readScope(search),
    to = (weights: WeightKind | null) =>
      href(pathname, withScope(search, { ...scope, weights }));
  const options: { value: Choice; label: string; href: string }[] = [
    { value: UNWEIGHTED, label: "Unweighted", href: to(null) },
    { value: "cs", label: "Weighted", href: to("cs") },
    ...(panel === "enabled"
      ? [{ value: "panel" as const, label: "Panel", href: to("panel") }]
      : []),
  ];
  return (
    <>
      <SegmentedControl
        name="weights"
        label="Survey weights"
        value={scope.weights ?? UNWEIGHTED}
        options={options}
      />
      {panel === "disabled" && (
        <Button
          size="sm"
          variant="ghost"
          disabled
          title="Panel weights need a cohort followed from wave 1"
        >
          Panel
        </Button>
      )}
    </>
  );
}
