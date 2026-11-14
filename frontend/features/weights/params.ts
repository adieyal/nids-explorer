import { readScope, type WeightKind } from "@/lib/scope";

// The survey weighting of a URL (docs/design/phase7.md §2.6): `weights=cs` or
// `weights=panel`; null is unweighted. It is part of the URL scope, so
// `withScope` carries it on every internal link.
export function readWeights(
  search: URLSearchParams | Record<string, string | string[] | undefined>,
): WeightKind | null {
  return readScope(search).weights;
}
