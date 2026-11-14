import Link from "next/link";
import { href, type Weighting } from "@/lib/api";
import { withScope, readScope } from "@/lib/scope";
import { Button, Chip, ErrorState } from "@/ui";
import { weightingChip, weightingNote } from "../label";

// How a weighted figure was made: the chip, the coverage line and a link to
// the weight's concept page, where its source columns can be inspected.
// `className` styles the line; the caller's module owns the look.
export function WeightingNote({
  weighting,
  className,
}: {
  weighting: Weighting;
  className?: string;
}) {
  return (
    <p className={className}>
      <Chip label={weightingChip(weighting)} />{" "}
      {weightingNote(weighting)}{" "}
      <Link href={`/concepts/${encodeURIComponent(weighting.concept)}`}>About this weight</Link>
    </p>
  );
}

// A page the API answered with `weights_unavailable` (panel weights on a
// single-wave view, or on a cohort not followed from wave 1): the API's
// reason and two ways out. It never switches the weighting itself.
export function WeightsProblem({
  message,
  path,
  search,
}: {
  message: string;
  path: string;
  search: URLSearchParams;
}) {
  const scope = readScope(search),
    to = (weights: "cs" | null) => href(path, withScope(search, { ...scope, weights }));
  return (
    <div>
      <ErrorState title="These weights can't be used here" message={message} />
      <p>
        <Button href={to("cs")} size="sm">
          Use cross-sectional weights
        </Button>{" "}
        <Button href={to(null)} size="sm" variant="ghost">
          Show unweighted
        </Button>
      </p>
    </div>
  );
}
