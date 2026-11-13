import type { Metadata } from "next";
import { ConceptCatalogue, listConcepts } from "@/features/concepts";
import { scopeQuery } from "@/lib/scope";

export const metadata: Metadata = { title: "Concepts · NIDS explorer" };

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// Concepts are not scoped to a cohort, but their links carry the URL's scope
// back to the pages that are.
export default async function ConceptsPage({ searchParams }: Props) {
  const [concepts, search] = await Promise.all([listConcepts(), searchParams]);
  return <ConceptCatalogue concepts={concepts} scope={scopeQuery(search)} />;
}
